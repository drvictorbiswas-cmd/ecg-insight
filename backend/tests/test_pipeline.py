"""Fast path tests for the analysis core. Stdlib unittest only, no extra deps.

Run: .venv/bin/python -m unittest discover -s backend/tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.pipeline.analysis import analyze  # noqa: E402
from app.pipeline.deid import deidentify  # noqa: E402
from app.pipeline.image_ecg import digitize_photograph  # noqa: E402
from app.pipeline.quality import assess  # noqa: E402
from app.pipeline.report import build  # noqa: E402
from app.types import STANDARD_LEADS, ECGRecord  # noqa: E402


def sinus_ecg(bpm: float = 72.0, minutes: float = 0.17, noise: float = 0.01, seed: int = 0) -> ECGRecord:
    """A synthetic sinus rhythm: P, QRS and T in every lead, plausible amplitudes."""
    rng = np.random.default_rng(seed)
    fs = 500.0
    n = int(fs * 60 * minutes)
    t = np.arange(n) / fs
    period = 60.0 / bpm
    sig = np.zeros((12, n), dtype=np.float64)
    amps = {
        "I": 0.7, "II": 1.2, "III": 0.4, "aVR": -0.9, "aVL": 0.2, "aVF": 0.8,
        "V1": 0.5, "V2": 1.1, "V3": 1.5, "V4": 1.7, "V5": 1.4, "V6": 1.1,
    }
    for i, lead in enumerate(STANDARD_LEADS):
        a = amps[lead]
        for k in range(int(minutes * 60 / period) + 1):
            t0 = k * period
            sig[i] += 0.12 * np.exp(-0.5 * ((t - t0 - 0.16) / 0.025) ** 2)
            sig[i] += -0.18 * a * np.exp(-0.5 * ((t - t0 - 0.30) / 0.008) ** 2)
            sig[i] += 1.0 * a * np.exp(-0.5 * ((t - t0 - 0.315) / 0.009) ** 2)
            sig[i] += 0.28 * a * np.exp(-0.5 * ((t - t0 - 0.58) / 0.06) ** 2)
        sig[i] += rng.normal(0, noise, n)
    return ECGRecord(signal=sig.astype(np.float32), fs=fs, lead_names=list(STANDARD_LEADS), source="wfdb")


class AnalysisTests(unittest.TestCase):
    def test_rate_and_intervals(self) -> None:
        rec = sinus_ecg(bpm=72)
        a = analyze(rec)
        self.assertAlmostEqual(a["hr_bpm"], 72, delta=6)
        self.assertTrue(60 <= a["intervals"]["qrs_ms"] <= 130, a["intervals"])
        self.assertTrue(300 <= a["intervals"]["qt_ms"] <= 480, a["intervals"])
        self.assertTrue(120 <= a["intervals"]["pr_ms"] <= 220, a["intervals"])
        self.assertGreaterEqual(a["n_beats"], 8)

    def test_axis_is_normal_for_a_normal_ecg(self) -> None:
        a = analyze(sinus_ecg())
        self.assertGreaterEqual(a["axis_deg"], -30)
        self.assertLessEqual(a["axis_deg"], 100)

    def test_rate_scales_with_rate(self) -> None:
        fast = analyze(sinus_ecg(bpm=120))
        slow = analyze(sinus_ecg(bpm=45))
        self.assertGreater(fast["hr_bpm"], slow["hr_bpm"] + 50)


class ReportTests(unittest.TestCase):
    def test_payload_contract(self) -> None:
        rec = sinus_ecg()
        payload = build(rec, "patient_john_doe_2026-01-02_ecg.pdf", assess(rec))
        for key in ("status", "source", "quality", "measurements", "findings", "red_flag",
                    "differential", "next_steps", "waveform", "evidence", "disclaimer", "id"):
            self.assertIn(key, payload)
        self.assertEqual(payload["status"], "ok")
        self.assertIn("decision support", payload["disclaimer"]["en"].lower())
        self.assertEqual(len(payload["waveform"]["leads"]), 12)
        self.assertGreater(len(payload["waveform"]["leads"]["II"]), 100)

    def test_probabilities_are_calibrated_ranges(self) -> None:
        payload = build(sinus_ecg(), "ecg.png", None)
        probs = payload["evidence"]["model_probabilities"]
        if probs:  # model file may be absent in a fresh checkout
            self.assertEqual(set(probs), {"NORM", "MI", "STTC", "CD", "HYP"})
            for value in probs.values():
                self.assertGreaterEqual(value, 0.0)
                self.assertLessEqual(value, 1.0)

    def test_deidentification_removes_names_and_dates(self) -> None:
        out = deidentify("Patient_Ramesh_Kumar_MRN_88213456_2026-11-24.pdf")
        blob = " ".join(str(v) for v in out.values())
        self.assertNotIn("Ramesh", blob)
        self.assertNotIn("2026-11-24", blob)
        self.assertNotIn("88213456", blob)


class ImageDigitisationTests(unittest.TestCase):
    """Regression guard for the band detector: a clean print must read as 12 leads."""

    @staticmethod
    def _paper() -> np.ndarray:
        import cv2

        mm, w, h = 8, 2000, 1480
        img = np.full((h, w, 3), 252, np.uint8)
        for x in range(0, w, mm):
            img[:, x] = (214, 226, 240)
        for y in range(0, h, mm):
            img[y, :] = (214, 226, 240)
        for x in range(0, w, 5 * mm):
            img[:, x] = (196, 202, 226)
        for y in range(0, h, 5 * mm):
            img[y, :] = (196, 202, 226)
        ink = (44, 40, 38)
        t = np.linspace(0, 10, 2500)
        wave = 0.9 * np.sin(2 * np.pi * 1.2 * t) + 0.25 * np.sin(2 * np.pi * 9 * t)
        rows = [["I", "aVR", "V1", "V4"], ["II", "aVL", "V2", "V5"], ["III", "aVF", "V3", "V6"]]
        cell_w, row_h, top = int(62.5 * mm), int(40 * mm), int(12 * mm)
        for r, row in enumerate(rows):
            y0 = top + r * row_h
            for c, _lead in enumerate(row):
                x0 = int(8 * mm) + c * cell_w
                pts = []
                for i in range(0, cell_w, 2):
                    v = wave[int((c * cell_w + i) / (4 * cell_w) * (len(wave) - 1))]
                    pts.append((x0 + i, y0 + row_h // 2 - int(np.clip(v, -2.5, 2.5) * 10 * mm)))
                for a, b in zip(pts[:-1], pts[1:]):
                    cv2.line(img, a, b, ink, 2, cv2.LINE_AA)
        ry = top + 3 * row_h
        pts = []
        for i in range(0, 4 * cell_w, 2):
            v = wave[int(i / (4 * cell_w) * (len(wave) - 1))]
            pts.append((int(8 * mm) + i, ry + 15 * mm - int(np.clip(v, -2.5, 2.5) * 10 * mm)))
        for a, b in zip(pts[:-1], pts[1:]):
            cv2.line(img, a, b, ink, 2, cv2.LINE_AA)
        return img

    def test_clean_print_yields_twelve_leads_and_a_pitch(self) -> None:
        rec = digitize_photograph(self._paper(), "print.png")
        self.assertGreaterEqual(len(rec.lead_names), 12)
        self.assertEqual(set(STANDARD_LEADS) - set(rec.lead_names), set())
        self.assertIsNotNone(rec.calibration.px_per_mm)
        self.assertAlmostEqual(rec.calibration.px_per_mm, 6.0, delta=1.5)
        self.assertGreater(rec.meta["grid_evidence"], 0.5)
        self.assertGreater(len(rec.meta["lead_boxes"]), 0)


if __name__ == "__main__":
    unittest.main()
