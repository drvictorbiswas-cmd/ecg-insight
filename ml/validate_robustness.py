"""Robustness study on the PTB-XL test fold.

The model never sees a perfect recording in the ward. This script takes the same
test fold used for the headline AUROC, corrupts the *waveform* the way real
acquisition does, and re-runs the deployed path end to end
(`analyze` → `extract` → calibrated GBM), so the numbers describe the product and
not a separate notebook model.

Conditions:
  clean              reference
  powerline_50hz     50 Hz mains interference, 0.10 mV
  baseline_wander    0.33 Hz respiration drift, 0.30 mV
  emg_noise          broadband muscle noise, SNR ≈ 10 dB
  gain_low           all amplitudes × 0.7 (a miscalibrated gain setting)
  gain_high          all amplitudes × 1.3
  downsample_50hz    anti-aliased to 50 Hz and back (cheap telemetry ECG)
  clipped            amplifier saturation at ±1.5 mV with 10-bit quantisation

Usage: python ml/validate_robustness.py [n_records]
"""

from __future__ import annotations

import ast
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.pipeline.analysis import analyze  # noqa: E402
from app.pipeline.features import extract  # noqa: E402
from app.pipeline.ingest import normalise_lead  # noqa: E402
from app.pipeline.report import ml_probabilities, model_card  # noqa: E402
from app.types import ECGRecord  # noqa: E402

CLASSES = ["NORM", "MI", "STTC", "CD", "HYP"]


def load_test_fold(n: int, seed: int = 3):
    root = next(Path("/tmp/ptbxl").glob("ptb-xl*"))
    df = pd.read_csv(root / "ptbxl_database.csv", index_col="ecg_id")
    df["scp_codes"] = df["scp_codes"].apply(ast.literal_eval)
    scp = pd.read_csv(root / "scp_statements.csv", index_col=0)
    scp = scp[scp["diagnostic"] == 1]
    test = df[df["strat_fold"] == 10]
    # Sample so every superclass has enough positives to make the AUROC meaningful.
    picked: list[int] = []
    for cls in CLASSES:
        pool = [i for i, row in test.iterrows()
                if any(lik >= 50 and code in scp.index and scp.loc[code, "diagnostic_class"] == cls
                       for code, lik in row["scp_codes"].items())]
        rng = np.random.default_rng(seed + len(cls))
        want = min(len(pool), max(30, n // len(CLASSES)))
        picked.extend(rng.choice(pool, size=want, replace=False).tolist())
    picked = sorted(set(int(p) for p in picked))
    rows = []
    for rec_id in picked:
        row = df.loc[rec_id]
        labels = {
            scp.loc[code, "diagnostic_class"]
            for code, lik in row["scp_codes"].items()
            if lik >= 50 and code in scp.index and isinstance(scp.loc[code, "diagnostic_class"], str)
        }
        rows.append((rec_id, str(root / row.filename_lr), labels))
    return rows


def corrupt(x: np.ndarray, fs: float, kind: str, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    y = np.array(x, dtype=np.float64, copy=True)
    t = np.arange(y.shape[1]) / fs
    if kind == "clean":
        return y
    if kind == "powerline_50hz":
        for i in range(y.shape[0]):
            y[i] += 0.10 * np.sin(2 * np.pi * 50 * t + rng.uniform(0, 2 * np.pi))
        return y
    if kind == "baseline_wander":
        for i in range(y.shape[0]):
            y[i] += 0.30 * np.sin(2 * np.pi * 0.33 * t + rng.uniform(0, 2 * np.pi))
        return y
    if kind == "emg_noise":
        clean_power = float(np.mean(np.var(y, axis=1)))
        sigma = np.sqrt(clean_power / 10.0)
        return y + rng.normal(0, sigma, y.shape)
    if kind == "gain_low":
        return y * 0.7
    if kind == "gain_high":
        return y * 1.3
    if kind == "downsample_50hz":
        from scipy.signal import resample_poly

        decimated = resample_poly(y, 1, 2, axis=1)          # 100 Hz → 50 Hz
        restored = resample_poly(decimated, 2, 1, axis=1)   # back to the model's grid
        if restored.shape[1] < y.shape[1]:
            restored = np.pad(restored, ((0, 0), (0, y.shape[1] - restored.shape[1])), mode="edge")
        return restored[:, : y.shape[1]]
    if kind == "clipped":
        clipped = np.clip(y, -1.5, 1.5)
        step = 3.0 / 1024.0
        return np.round(clipped / step) * step
    raise ValueError(kind)


def auroc(y: np.ndarray, p: np.ndarray) -> float:
    from sklearn.metrics import roc_auc_score

    return float(roc_auc_score(y, p)) if y.min() != y.max() else float("nan")


def main() -> None:
    import wfdb

    n = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    kinds = ["clean", "powerline_50hz", "baseline_wander", "emg_noise",
             "gain_low", "gain_high", "downsample_50hz", "clipped"]
    rows = load_test_fold(n)
    print(f"records={len(rows)} conditions={len(kinds)} model={model_card().get('name')}", flush=True)

    scores: dict[str, list[list[float]]] = {k: [] for k in kinds}
    truth: list[list[int]] = []
    failures = {k: 0 for k in kinds}
    t0 = time.time()

    for i, (rec_id, base, labels) in enumerate(rows):
        r = wfdb.rdrecord(base)
        sig = np.asarray(r.p_signal, dtype=np.float32).T
        names = [normalise_lead(x) or x for x in r.sig_name]
        truth.append([1 if c in labels else 0 for c in CLASSES])
        for kind in kinds:
            try:
                x = corrupt(sig, float(r.fs), kind, seed=rec_id)
                rec = ECGRecord(signal=x, fs=float(r.fs), lead_names=names, source="wfdb").to_full_12()
                a = analyze(rec, display=False)
                v = extract(a, rec)
                probs = ml_probabilities(v) or {}
                scores[kind].append([float(probs.get(c, np.nan)) for c in CLASSES])
            except Exception:  # pragma: no cover - data dependent
                scores[kind].append([np.nan] * len(CLASSES))
                failures[kind] += 1
        if (i + 1) % 50 == 0:
            print(f"  {i + 1}/{len(rows)} ({time.time() - t0:.0f}s)", flush=True)

    y = np.array(truth)
    result: dict = {
        "model": model_card().get("name"),
        "n_records": len(rows),
        "fold": 10,
        "seconds": round(time.time() - t0, 1),
        "conditions": {},
    }
    base_auc: dict[str, float] = {}
    for kind in kinds:
        p = np.array(scores[kind], dtype=float)
        per_class = {}
        for j, c in enumerate(CLASSES):
            mask = ~np.isnan(p[:, j])
            if mask.sum() < 20 or y[mask, j].min() == y[mask, j].max():
                continue
            per_class[c] = round(auroc(y[mask, j], p[mask, j]), 4)
        macro = round(float(np.mean(list(per_class.values()))), 4) if per_class else None
        if kind == "clean":
            base_auc = per_class
        result["conditions"][kind] = {
            "macro_auroc": macro,
            "per_class": per_class,
            "delta_vs_clean": {c: round(per_class[c] - base_auc[c], 4)
                               for c in per_class if c in base_auc},
            "failures": failures[kind],
        }

    out = ROOT / "ml" / "results"
    out.mkdir(parents=True, exist_ok=True)
    (out / "robustness.json").write_text(json.dumps(result, indent=2))

    lines = ["| Condition | Macro AUROC | " + " | ".join(CLASSES) + " |",
             "|---|---|" + "---|" * len(CLASSES)]
    for kind in kinds:
        c = result["conditions"][kind]
        cells = [f"{c['per_class'].get(k, float('nan')):.3f}" for k in CLASSES]
        lines.append(f"| {kind} | {c['macro_auroc']} | " + " | ".join(cells) + " |")
    (out / "robustness_table.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    main()
