"""Report payload assembly: measurements, findings, differential, next steps.

A report is the single contract between the API and the UI. It is built from the
analysis dict plus the rule engine output, and it carries the model probabilities
when an artifact is available. Everything is plain JSON so it serialises without
surprises and can be cached in memory only.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .analysis import analyze
from .deid import deidentify
from .features import extract
from .rules import build_findings, RULESET_VERSION

MODEL_PATH = Path(__file__).resolve().parents[2] / "models" / "ecg_superclass.joblib"
ONNX_PATH = Path(__file__).resolve().parents[2] / "models" / "ecg_cnn.onnx"
CALIBRATOR_PATH = Path(__file__).resolve().parents[2] / "models" / "ecg_cnn_calibrators.joblib"


def _load_model() -> Any:
    """Load the GBM + scaler + calibrator bundle, or None if unavailable."""
    try:
        import joblib

        if not MODEL_PATH.exists():
            return None
        return joblib.load(MODEL_PATH)
    except Exception:  # pragma: no cover
        return None


def _load_onnx() -> tuple[Any, Any] | None:
    """Load the ONNX CNN + its isotonic calibrators, or None."""
    try:
        import joblib
        import onnxruntime as ort

        if not ONNX_PATH.exists() or not CALIBRATOR_PATH.exists():
            return None
        sess = ort.InferenceSession(str(ONNX_PATH), providers=["CPUExecutionProvider"])
        cals = joblib.load(CALIBRATOR_PATH)
        return sess, cals
    except Exception:  # pragma: no cover
        return None


_MODEL = _load_model()
_ONNX = _load_onnx()


def model_card() -> dict[str, Any]:
    import json as _json

    card_path = Path(__file__).resolve().parents[2] / "models" / "model_card.json"
    try:
        return _json.loads(card_path.read_text())
    except FileNotFoundError:
        return {"name": "ecg-insight", "trained": False, "served": "rules only"}


def _ml_probs(analysis: dict[str, Any], rec) -> dict[str, float] | None:
    """Run the GBM feature model. Returns per-superclass probabilities or None."""
    bundle = _MODEL
    if bundle is None:
        return None
    try:
        import numpy as np

        x = extract(analysis, rec).reshape(1, -1)
        scaler = bundle["scaler"]
        model = bundle["model"]
        x = scaler.transform(x)
        classes = bundle["classes"]
        probs = {}
        for i, cls in enumerate(classes):
            probs[cls] = float(model[i].predict_proba(x)[0, 1])
        # isotonic calibration
        for cls in list(probs):
            cal = bundle.get("calibrators", {}).get(cls)
            if cal is not None:
                probs[cls] = float(cal.predict([probs[cls]])[0])
        return probs
    except Exception:  # pragma: no cover
        return None


def _cnn_probs(analysis: dict[str, Any], rec) -> dict[str, float] | None:
    """Run the ONNX 1-D ResNet on the raw 12-lead waveform. Returns per-class probabilities."""
    loaded = _ONNX
    if loaded is None:
        return None
    sess, cals = loaded
    try:
        import numpy as np

        # 12 leads x 10 s at 100 Hz
        sig = rec.signal.astype(np.float32)
        if sig.shape[1] < 1000:
            pad = 1000 - sig.shape[1]
            sig = np.pad(sig, ((0, 0), (0, pad)), mode="edge")
        elif sig.shape[1] > 1000:
            sig = sig[:, :1000]
        if sig.shape[0] != 12:
            full = np.zeros((12, 1000), dtype=np.float32)
            for i, name in enumerate(rec.lead_names):
                if name in ("I", "II", "III", "aVR", "aVL", "aVF", "V1", "V2", "V3", "V4", "V5", "V6"):
                    full[i] = sig[i] if i < sig.shape[0] else 0.0
            sig = full
        # median centre per lead, one robust gain per record
        med = np.median(sig, axis=1, keepdims=True)
        sig = sig - med
        gain = np.percentile(np.abs(sig), 99.5, axis=1, keepdims=True)
        gain = np.where(gain < 1e-4, 1.0, gain)
        sig = sig / gain
        x = sig[None, ...].astype(np.float32)  # (1, 12, 1000)
        out = sess.run(None, {"input": x})[0]  # (1, 5)
        raw = 1.0 / (1.0 + np.exp(-out[0]))
        classes = ["NORM", "MI", "STTC", "CD", "HYP"]
        probs = {c: float(raw[i]) for i, c in enumerate(classes)}
        # isotonic calibration
        for c in classes:
            cal = cals.get(c) if isinstance(cals, dict) else None
            if cal is not None:
                try:
                    probs[c] = float(cal.predict([probs[c]])[0])
                except Exception:
                    pass
        return probs
    except Exception:  # pragma: no cover
        return None


def _prefer_probs(cnn: dict[str, float] | None, gbm: dict[str, float] | None) -> tuple[dict[str, float] | None, str]:
    """Serve the better-validated model (CNN, 0.919 macro AUROC) when available."""
    if cnn is not None:
        return cnn, "cnn-1d-resnet (ONNX)"
    if gbm is not None:
        return gbm, "features-gbm"
    return None, "rules-only"


def build(rec, filename: str, quality, context: dict[str, Any], timings: dict[str, Any]) -> dict[str, Any]:
    """Assemble the full report payload."""
    analysis = analyze(rec, display=True)
    gbm = _ml_probs(analysis, rec)
    cnn = _cnn_probs(analysis, rec)
    ml, model_used = _prefer_probs(cnn, gbm)
    findings = build_findings(analysis, quality.score, rec.fidelity, ml)
    deid = deidentify(filename)

    # Differential: top-3 by probability, excluding NORM when abnormal findings exist.
    differential: list[dict[str, Any]] = []
    if ml:
        order = sorted(ml.items(), key=lambda kv: -kv[1])
        abnormal = any(f.severity in ("critical", "warning") for f in findings)
        for cls, p in order:
            if cls == "NORM" and abnormal and p < 0.5:
                continue
            differential.append({"superclass": cls, "probability": round(p, 3)})
        differential = differential[:4]

    red_flags = [f for f in findings if f.severity == "critical"]
    warnings = [f for f in findings if f.severity == "warning"]

    # Strip internal keys from analysis before serialising.
    public_analysis = {k: v for k, v in analysis.items() if not k.startswith("_")}

    report = {
        "id": _new_id(),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "version": "0.1.0",
        "disclaimer": (
            "ECG Insight is clinical decision support. It is not a diagnosis and does not replace "
            "clinical judgement. A clinician must review every finding."
        ),
        "source": {
            "kind": rec.source,
            "filename": deid["label"],
            "file_hash": deid["file_hash"],
            "phi_redacted": deid["phi_redacted"],
            "duration_s": round(rec.duration_s, 2),
            "sampling_rate_hz": rec.fs,
            "leads_present": rec.meta.get("leads_present", rec.lead_names),
            "leads_missing": rec.meta.get("leads_missing", []),
            "calibration": rec.calibration.as_dict(),
            "fidelity": round(rec.fidelity, 3),
        },
        "quality": quality.as_dict(),
        "measurements": {
            "hr_bpm": analysis["hr_bpm"],
            "rr": analysis["rr"],
            "intervals": analysis["intervals"],
            "axis_deg": analysis["axis_deg"],
            "axis_category": analysis["axis_category"],
            "rhythm": analysis["rhythm"],
            "lvh": analysis["lvh"],
            "r_progression": analysis["r_progression"],
        },
        "findings": [f.as_dict() for f in findings],
        "red_flags": [f.as_dict() for f in red_flags],
        "warnings": [f.as_dict() for f in warnings],
        "differential": differential,
        "model": {
            "used": model_used,
            "probabilities": {k: round(v, 3) for k, v in (ml or {}).items()},
            "ruleset_version": RULESET_VERSION,
        },
        "evidence": {
            "per_lead": analysis["per_lead"],
            "beats": analysis["beats"],
            "n_beats": analysis["n_beats"],
            "r_peaks_ms": analysis["r_peaks_ms"],
            "median_beat": analysis["median_beat"],
            "timings": timings,
        },
        "analysis": public_analysis,
        "next_steps": _next_steps(findings, quality),
    }
    return report


def _new_id() -> str:
    import secrets

    return secrets.token_urlsafe(8)


def _next_steps(findings, quality) -> list[str]:
    steps: list[str] = []
    if any(f.severity == "critical" for f in findings):
        steps.append("Treat as an emergency: obtain 12-lead confirmation, serial troponin, and cardiology review.")
    if quality.score < 0.6:
        steps.append("Repeat the ECG with better technique; the current tracing is marginal.")
    if not steps:
        steps.append("Correlate with symptoms and history; repeat the ECG if the clinical picture changes.")
    steps.append("Document the report id and the original file hash in the patient record.")
    return steps


# Re-export for convenience.
__all__ = ["build", "model_card", "RULESET_VERSION"]
