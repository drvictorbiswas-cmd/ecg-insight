"""Shared data types for the ECG Insight pipeline.

Everything downstream of ingest speaks in an :class:`ECGRecord`: a lead-major
float array in **millivolts** at a known sampling rate. That single contract is
what lets a phone photo, a PDF and a WFDB file share one analyser.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

STANDARD_LEADS: tuple[str, ...] = (
    "I", "II", "III", "aVR", "aVL", "aVF",
    "V1", "V2", "V3", "V4", "V5", "V6",
)

#: Canonical 3x4 paper layout, column-major (the order printed on most 12-lead paper).
LAYOUT_3X4: tuple[tuple[str, ...], ...] = (
    ("I", "aVR", "V1", "V4"),
    ("II", "aVL", "V2", "V5"),
    ("III", "aVF", "V3", "V6"),
)


@dataclass
class Calibration:
    """How the trace maps to physical units on paper."""

    mm_per_mv: float = 10.0
    mm_per_s: float = 25.0
    px_per_mm: float | None = None
    source: str = "assumed"  # "grid" | "grid+calibration-pulse" | "assumed" | "file-header"
    calibration_pulse_mv: float | None = None
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "mm_per_mv": round(self.mm_per_mv, 2),
            "mm_per_s": round(self.mm_per_s, 2),
            "px_per_mm": round(self.px_per_mm, 3) if self.px_per_mm else None,
            "source": self.source,
            "calibration_pulse_mv": self.calibration_pulse_mv,
            "notes": self.notes,
        }


@dataclass
class ECGRecord:
    signal: np.ndarray                # (n_leads, n_samples) in mV
    fs: float                         # Hz
    lead_names: list[str]
    source: str                       # "wfdb" | "edf" | "csv" | "xml" | "image" | "pdf"
    calibration: Calibration = field(default_factory=Calibration)
    meta: dict[str, Any] = field(default_factory=dict)
    #: 0..1 fidelity of the trace (1.0 for native digital records, lower for digitised images)
    fidelity: float = 1.0

    @property
    def n_leads(self) -> int:
        return int(self.signal.shape[0])

    @property
    def duration_s(self) -> float:
        return float(self.signal.shape[1]) / self.fs

    def lead(self, name: str) -> np.ndarray | None:
        if name in self.lead_names:
            return self.signal[self.lead_names.index(name)]
        return None

    def resample(self, fs: float) -> "ECGRecord":
        """Polyphase/FFT resample to ``fs`` — used to put every source on one grid."""
        if abs(fs - self.fs) < 1e-6:
            return self
        from scipy.signal import resample_poly

        from math import gcd

        src = int(round(self.fs))
        dst = int(round(fs))
        g = gcd(src, dst)
        out = resample_poly(self.signal, dst // g, src // g, axis=1)
        return ECGRecord(
            signal=out.astype(np.float32),
            fs=float(fs),
            lead_names=list(self.lead_names),
            source=self.source,
            calibration=self.calibration,
            meta={**self.meta, "resampled_from_fs": self.fs},
            fidelity=self.fidelity,
        )

    def to_full_12(self) -> "ECGRecord":
        """Pad/trim to the canonical 12-lead order, filling missing leads with NaN."""
        out = np.full((12, self.signal.shape[1]), np.nan, dtype=np.float32)
        present = []
        for i, name in enumerate(STANDARD_LEADS):
            src = self.lead(name)
            if src is not None:
                out[i] = src
                present.append(name)
        return ECGRecord(
            signal=out,
            fs=self.fs,
            lead_names=list(STANDARD_LEADS),
            source=self.source,
            calibration=self.calibration,
            meta={**self.meta, "leads_present": present, "leads_missing": [l for l in STANDARD_LEADS if l not in present]},
            fidelity=self.fidelity,
        )
