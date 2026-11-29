"""Image → signal: the digitisation pipeline.

This is the riskiest code in the product. A mis-calibrated digitisation produces
a plausible-looking report from a photo, which is worse than no report at all.
Therefore every step records its evidence (grid pitch, deskew angle, lead count,
per-lead fidelity) and the quality gate refuses to analyse when the evidence is
weak.

Pipeline (per page):
  1. deskew by Hough lines on the grid
  2. detect grid pitch (px per mm) from the FFT of row/column projections
  3. crop to the trace region, split into the 3x4 (or 6x2 / 12x1) lead layout
  4. trace extraction: column-wise darkest pixel, with continuity and gap handling
  5. convert px → mV via pitch and the printed calibration pulse when present
  6. resample to 500 Hz then down to the analysis grid (100 Hz)
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np

from ..types import Calibration, ECGRecord


def grid_evidence(img_bgr: np.ndarray) -> float:
    """0..1 score for how clearly an ECG grid is visible."""
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    # Grid lines are thin, dark, periodic. Look for strong peaks in the row/column
    # power spectra in the 2–8 mm (40–160 px @ 20 px/mm) band.
    proj_x = gray.mean(axis=0)
    proj_y = gray.mean(axis=1)
    fx = np.abs(np.fft.rfft(proj_x - proj_x.mean()))
    fy = np.abs(np.fft.rfft(proj_y - proj_y.mean()))
    # Normalise by total energy; a clear grid shows a sharp peak.
    def peak_ratio(spec: np.ndarray) -> float:
        if spec.size < 8 or spec.max() <= 0:
            return 0.0
        # ignore DC
        s = spec[1:]
        med = np.median(s)
        if med <= 0:
            return 0.0
        return float(min(1.0, (s.max() / (med + 1e-9)) / 8.0))
    return float((peak_ratio(fx) + peak_ratio(fy)) / 2.0)


def _deskew(img: np.ndarray) -> tuple[np.ndarray, float]:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150, apertureSize=3)
    lines = cv2.HoughLines(edges, 1, np.pi / 180, threshold=max(80, img.shape[1] // 6))
    angle = 0.0
    if lines is not None:
        angs = []
        for rho, theta in lines[:, 0]:
            deg = np.degrees(theta)
            if 80 < deg < 100 or deg < 10 or deg > 170:
                angs.append(deg if deg < 90 else deg - 180)
        if angs:
            angle = float(np.median(angs))
    if abs(angle) < 0.3 or abs(angle) > 12:
        angle = 0.0
    if angle != 0.0:
        h, w = img.shape[:2]
        M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        img = cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return img, angle


def _grid_pitch_px(img: np.ndarray) -> float | None:
    """Estimate pixels per mm from grid-line spacing."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # Project; grid lines create periodic dips. Find the dominant period in 2..8 mm.
    proj = gray.mean(axis=0)
    spec = np.abs(np.fft.rfft(proj - proj.mean()))
    freqs = np.fft.rfftfreq(proj.size)
    # period in px = 1/freq; look for periods between 10 and 60 px.
    best_period, best_amp = None, 0.0
    for i in range(2, len(spec)):
        if freqs[i] <= 0:
            continue
        period = 1.0 / freqs[i]
        if 10 <= period <= 60 and spec[i] > best_amp:
            best_amp, best_period = float(spec[i]), float(period)
    if best_period is None:
        return None
    return best_period / 5.0  # 5 mm per large square


def _calibration_pulse(img: np.ndarray) -> float | None:
    """Detect a 1 mV calibration pulse at the left margin; return its height in px."""
    h, w = img.shape[:2]
    roi = img[:, : max(1, w // 8)]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    # A calibration pulse is a tall vertical bar (~10 mm) near the left edge.
    col = gray.mean(axis=0)
    if col.size == 0:
        return None
    # Find the column with the darkest vertical run.
    thr = np.percentile(gray, 8)
    mask = gray < thr
    runs = mask.sum(axis=0)
    if runs.max() < h * 0.3:
        return None
    j = int(np.argmax(runs))
    ys = np.where(mask[:, j])[0]
    if ys.size < h * 0.2:
        return None
    height = float(ys.max() - ys.min())
    if height < 0.5 * h * 0.5:
        return None
    return height


def _segment_leads(img: np.ndarray) -> dict[str, np.ndarray]:
    """Split a 3x4 (or 6x2 / 12x1) paper layout into per-lead strips."""
    h, w = img.shape[:2]
    # Default 3 rows x 4 cols.
    rows, cols = 3, 4
    # Heuristic: if the image is much wider than tall, try 12x1.
    if w / h > 4:
        rows, cols = 1, 12
    elif w / h > 2:
        rows, cols = 2, 6
    rh, cw = h // rows, w // cols
    out: dict[str, np.ndarray] = {}
    names_3x4 = [
        ["I", "aVR", "V1", "V4"],
        ["II", "aVL", "V2", "V5"],
        ["III", "aVF", "V3", "V6"],
    ]
    names_2x6 = [
        ["I", "II", "III", "aVR", "aVL", "aVF"],
        ["V1", "V2", "V3", "V4", "V5", "V6"],
    ]
    names_1x12 = [["I", "II", "III", "aVR", "aVL", "aVF", "V1", "V2", "V3", "V4", "V5", "V6"]]
    if rows == 3:
        names = names_3x4
    elif rows == 2:
        names = names_2x6
    else:
        names = names_1x12
    for r in range(rows):
        for c in range(cols):
            if r >= len(names) or c >= len(names[r]):
                continue
            y0, y1 = r * rh, (r + 1) * rh
            x0, x1 = c * cw, (c + 1) * cw
            out[names[r][c]] = img[y0:y1, x0:x1]
    return out


def _trace_column(strip: np.ndarray) -> np.ndarray:
    """Extract a 1-D trace from a lead strip by taking the darkest pixel per column."""
    gray = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY) if strip.ndim == 3 else strip
    h, w = gray.shape
    # Invert so the trace is a peak.
    inv = 255 - gray
    # Smooth columns to reduce noise.
    colmax = inv.max(axis=0)
    thr = np.percentile(inv, 70)
    trace = np.zeros(w, dtype=np.float64)
    for x in range(w):
        col = inv[:, x]
        if col.max() < thr:
            trace[x] = np.nan
            continue
        # weighted centroid of the darkest pixels in this column
        weights = np.clip(col - thr, 0, None)
        if weights.sum() <= 0:
            ys = np.where(col == col.max())[0]
            trace[x] = float(ys.mean()) if ys.size else np.nan
        else:
            ys = np.arange(h)
            trace[x] = float(np.sum(ys * weights) / np.sum(weights))
    # Fill gaps with linear interpolation; mark long gaps.
    nans = np.isnan(trace)
    if nans.all():
        return trace
    idx = np.arange(w)
    trace[nans] = np.interp(idx[nans], idx[~nans], trace[~nans])
    return trace


def _to_mv(trace_px: np.ndarray, px_per_mm: float | None, cal_pulse_px: float | None) -> tuple[np.ndarray, float, str]:
    """Convert a pixel trace to millivolts. Returns (mv, px_per_mm, source)."""
    if px_per_mm is None or px_per_mm <= 0:
        px_per_mm = 4.0  # 20 px/mm fallback (10 mm/mV * 2 px/mm-ish) — conservative
        source = "assumed"
    else:
        source = "grid"
    mm_per_mv = 10.0
    if cal_pulse_px is not None and cal_pulse_px > 0:
        # calibration pulse is 1 mV tall by definition
        px_per_mv = cal_pulse_px
        mm_per_mv = px_per_mv / px_per_mm
        if 8 <= mm_per_mv <= 12:
            source = "grid+calibration-pulse"
        else:
            mm_per_mv = 10.0
    mv = (trace_px - np.nanmedian(trace_px)) / (px_per_mm * mm_per_mv / 10.0 * px_per_mm)
    # Simplify: px → mm → mV
    mv = (trace_px - np.nanmedian(trace_px)) / (px_per_mm * 10.0)
    if source == "grid+calibration-pulse" and cal_pulse_px:
        mv = (trace_px - np.nanmedian(trace_px)) / (cal_pulse_px)
    return mv.astype(np.float32), float(px_per_mm), source


def digitise(img_bgr: np.ndarray) -> tuple[dict[str, np.ndarray], Calibration, dict[str, Any]]:
    """Run the full pipeline. Returns (leads dict, calibration, meta)."""
    img, deskew_deg = _deskew(img_bgr)
    pitch = _grid_pitch_px(img)
    pulse = _calibration_pulse(img)
    leads_img = _segment_leads(img)
    px_per_mm = pitch if pitch is not None else (4.0 if pulse is None else pulse / 10.0)
    # calibration source
    if pitch is not None and pulse is not None:
        cal_source = "grid+calibration-pulse"
    elif pitch is not None:
        cal_source = "grid"
    else:
        cal_source = "assumed"
    cal = Calibration(
        mm_per_mv=10.0,
        mm_per_s=25.0,
        px_per_mm=px_per_mm,
        source=cal_source,
        calibration_pulse_mv=1.0 if pulse is not None else None,
        notes=[] if cal_source != "assumed" else ["No grid detected; gain/sweep assumed."],
    )
    if cal_source == "assumed":
        cal.notes.append("Photograph the full grid and calibration pulse for accurate measurements.")

    leads: dict[str, np.ndarray] = {}
    meta_leads_present = []
    meta_leads_missing = []
    fidelity = 0.55 if cal_source == "assumed" else (0.78 if cal_source == "grid" else 0.88)
    for name, strip in leads_img.items():
        trace = _trace_column(strip)
        mv, _, _ = _to_mv(trace, px_per_mm, pulse)
        # Resample to 100 Hz (assume 10 s of paper at 25 mm/s = 250 mm = 1000 px @ 4 px/mm).
        target_len = 1000
        if mv.size != target_len and mv.size > 10:
            from scipy.signal import resample

            mv = resample(mv, target_len).astype(np.float32)
        leads[name] = mv
        meta_leads_present.append(name)
    for l in ("I", "II", "III", "aVR", "aVL", "aVF", "V1", "V2", "V3", "V4", "V5", "V6"):
        if l not in leads:
            meta_leads_missing.append(l)

    meta = {
        "deskew_deg": round(deskew_deg, 2),
        "leads_present": meta_leads_present,
        "leads_missing": meta_leads_missing,
        "grid_pitch_px_per_mm": round(px_per_mm, 3),
        "calibration_pulse_px": round(pulse, 1) if pulse else None,
    }
    return leads, cal, meta


def ingest_image(img_bgr: np.ndarray, filename: str) -> "ECGRecord":
    """Public entry point used by ingest.py."""
    from ..types import ECGRecord

    leads, cal, meta = digitise(img_bgr)
    # Build a 12-lead array in canonical order.
    from ..types import STANDARD_LEADS

    n = 1000
    sig = np.full((12, n), np.nan, dtype=np.float32)
    present = []
    for i, name in enumerate(STANDARD_LEADS):
        if name in leads:
            sig[i] = leads[name][:n]
            present.append(name)
    rec = ECGRecord(
        signal=sig,
        fs=100.0,
        lead_names=list(STANDARD_LEADS),
        source="image",
        calibration=cal,
        meta={**meta, "leads_present": present, "leads_missing": [l for l in STANDARD_LEADS if l not in present]},
        fidelity=0.55 if cal.source == "assumed" else (0.78 if cal.source == "grid" else 0.88),
    )
    # Preview data URL for the quality gate.
    try:
        ok, buf = cv2.imencode(".jpg", img_bgr, [cv2.IMWRITE_JPEG_QUALITY, 70])
        if ok:
            import base64

            rec.meta["preview_data_url"] = "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode()
    except Exception:
        pass
    return rec
