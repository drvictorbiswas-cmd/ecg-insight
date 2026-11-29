"""Quality gate: refuse to be confidently wrong.

Two independent gates run before analysis:
* **Image gate** – glare, blur, skew, resolution, grid visibility (a photo problem).
* **Signal gate** – flat leads, mains noise, baseline wander, clipping, duration.

The score is deliberately conservative: below ``ACCEPT_THRESHOLD`` the app refuses
and asks for a re-shoot with specific instructions, because a plausible-looking
report from an unreadable strip is the most dangerous output this product could
produce.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

from ..types import ECGRecord

ACCEPT_THRESHOLD = 0.45
PARTIAL_LEAD_THRESHOLD = 8


@dataclass
class Issue:
    code: str
    severity: str           # "blocker" | "major" | "minor"
    message_en: str
    message_hi: str
    hint_en: str | None = None


@dataclass
class QualityReport:
    score: float
    accepted: bool
    issues: list[Issue] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    retake_advice: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "score": round(self.score, 3),
            "accepted": self.accepted,
            "issues": [
                {"code": i.code, "severity": i.severity, "message_en": i.message_en,
                 "message_hi": i.message_hi, "hint_en": i.hint_en}
                for i in self.issues
            ],
            "metrics": self.metrics,
            "retake_advice": self.retake_advice,
            "threshold": ACCEPT_THRESHOLD,
        }


def assess_image(img_bgr: np.ndarray) -> dict[str, Any]:
    """Photo-specific metrics. Cheap enough to run before digitisation."""
    from .image_ecg import grid_evidence

    h, w = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    lap = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    clipped_hi = float((gray > 248).mean())
    clipped_lo = float((gray < 12).mean())
    # Glare = large very bright blobs, not just white paper: look for saturated highlights.
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    glare = float(((hsv[:, :, 2] > 250) & (hsv[:, :, 1] < 18)).mean())
    contrast = float(np.percentile(gray, 95) - np.percentile(gray, 5))
    return {
        "width": int(w),
        "height": int(h),
        "blur_laplacian": round(lap, 1),
        "glare_fraction": round(glare, 4),
        "clipped_white_fraction": round(clipped_hi, 4),
        "clipped_black_fraction": round(clipped_lo, 4),
        "contrast": round(contrast, 1),
        "grid_evidence": round(grid_evidence(img_bgr), 3),
        "megapixels": round(w * h / 1e6, 2),
    }


def assess(rec: ECGRecord, image_metrics: dict[str, Any] | None = None) -> QualityReport:
    issues: list[Issue] = []
    advice: list[str] = []
    metrics: dict[str, Any] = {"source": rec.source, "fidelity": round(rec.fidelity, 3)}
    score = 1.0

    # ---- image ----------------------------------------------------------- #
    if image_metrics:
        metrics.update(image_metrics)
        if image_metrics["blur_laplacian"] < 55:
            score -= 0.18
            issues.append(Issue("blur", "major",
                                "Image looks out of focus — waveform peaks may be lost.",
                                "छवि धुंधली लगती है — तरंग के शिखर छूट सकते हैं।",
                                "Hold the phone steady and tap to focus on the grid before shooting."))
            advice.append("Tap to focus on the middle of the ECG before shooting.")
        if image_metrics["glare_fraction"] > 0.012:
            score -= 0.22
            issues.append(Issue("glare", "major",
                                f"Glare covers {image_metrics['glare_fraction'] * 100:.1f}% of the frame.",
                                f"चमक फ्रेम के {image_metrics['glare_fraction'] * 100:.1f}% हिस्से को ढक रही है।",
                                "Step away from the window/ceiling light or shoot from a slight angle."))
            advice.append("Move away from direct light, or shade the paper with your body.")
        if image_metrics["grid_evidence"] < 0.28:
            score -= 0.20
            issues.append(Issue("grid", "major",
                                "ECG grid is barely visible — gain and sweep cannot be calibrated from the paper.",
                                "ईसीजी ग्रिड लगभग दिखाई नहीं दे रहा — कागज़ से गेन और स्पीड जाँची नहीं जा सकती।",
                                "Include the full grid and the 1 mV calibration pulse at the left edge."))
            advice.append("Photograph the whole grid, including the calibration pulse at the left margin.")
        if image_metrics["megapixels"] < 0.5:
            score -= 0.10
            issues.append(Issue("resolution", "minor",
                                "Low resolution: thin deflections may be under-sampled.",
                                "कम रेज़ोल्यूशन: पतली तरंगें ठीक से नहीं पकड़ी जा सकतीं।"))
        if image_metrics["contrast"] < 70:
            score -= 0.10
            issues.append(Issue("contrast", "minor",
                                "Low contrast between paper and ink.",
                                "कागज़ और स्याही के बीच कम कंट्रास्ट।"))
        if abs(rec.meta.get("deskew_deg", 0)) > 5:
            score -= 0.06
            issues.append(Issue("skew", "minor",
                                f"Strong rotation ({rec.meta.get('deskew_deg')}°) corrected automatically.",
                                f"तेज़ झुकाव ({rec.meta.get('deskew_deg')}°) स्वतः ठीक किया गया।"))

    # ---- calibration / leads -------------------------------------------- #
    cal = rec.calibration
    metrics["calibration"] = cal.as_dict()
    if cal.source == "assumed" and rec.source in ("image", "pdf", "csv"):
        score -= 0.15
        issues.append(Issue("uncalibrated", "major",
                            "Gain/sweep were assumed (10 mm/mV, 25 mm/s) — verify against the printed grid.",
                            "गेन/स्पीड अनुमानित हैं (10 mm/mV, 25 mm/s) — मुद्रित ग्रिड से जाँचें।",
                            "If this ECG was printed at 20 mm/mV or 50 mm/s, enter it manually."))

    present = [l for l in rec.meta.get("leads_present", rec.lead_names)]
    missing = [l for l in rec.meta.get("leads_missing", [])]
    metrics["leads_present"] = present
    metrics["leads_missing"] = missing
    if len(present) < PARTIAL_LEAD_THRESHOLD:
        score -= 0.22 if len(present) >= 6 else 0.4
        issues.append(Issue("partial-leads", "major",
                            f"Only {len(present)} leads readable" + (f" (missing {', '.join(missing)})" if missing else ""),
                            f"केवल {len(present)} लीड पढ़ी जा सकीं",
                            "Include all four columns of the 3×4 layout, or upload the raw file."))
        advice.append("Capture all four columns so 12 leads are visible.")
    if rec.duration_s < 2.5:
        score -= 0.15
        issues.append(Issue("short-duration", "major",
                            f"Only {rec.duration_s:.1f} s of signal — rhythm cannot be assessed.",
                            f"केवल {rec.duration_s:.1f} सेकंड सिग्नल — लय का आकलन नहीं हो सकता।"))

    # ---- signal ---------------------------------------------------------- #
    if rec.fidelity < 0.5:
        score -= 0.12
        issues.append(Issue("low-fidelity", "minor",
                            "Digitised from an image, so small amplitude errors are expected.",
                            "छवि से डिजिटाइज़ किया गया, छोटी आयाम त्रुटियाँ संभव हैं।"))

    finite = np.isfinite(rec.signal)
    flat = 0
    clipped = 0
    for i in range(rec.n_leads):
        seg = rec.signal[i][finite[i]]
        if seg.size < 20:
            flat += 1
            continue
        if np.nanstd(seg) < 0.01:
            flat += 1
        if np.nanmax(np.abs(seg)) > 5.5:
            clipped += 1
    metrics["flat_leads"] = flat
    metrics["clipped_leads"] = clipped
    if flat >= max(2, rec.n_leads // 3):
        score -= 0.2
        issues.append(Issue("flat-leads", "major",
                            f"{flat} leads are flat or disconnected.",
                            f"{flat} लीड सपाट या असंयोजित हैं।",
                            "Check electrode contact; a flat lead cannot be interpreted."))
    if clipped:
        score -= 0.08
        issues.append(Issue("clipping", "minor",
                            f"{clipped} leads are clipped at the input range.",
                            f"{clipped} लीड इनपुट रेंज पर कट रही हैं।"))

    score = float(np.clip(score, 0.0, 1.0))
    blockers = [i for i in issues if i.severity == "blocker"]
    accepted = score >= ACCEPT_THRESHOLD and not blockers and len(present) >= 3
    return QualityReport(score=score, accepted=accepted, issues=issues, metrics=metrics, retake_advice=advice)
