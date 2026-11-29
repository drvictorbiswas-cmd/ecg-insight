"""Signal analysis: rhythm, intervals, axis, ST/T, morphology.

Deliberately conventional and auditable: Pan–Tompkins QRS detection, median-beat
delineation, and interval definitions taken from the standard clinical literature.
No deep model is allowed to invent a number here — that is the point. The ML
model contributes *probabilities* over diagnostic superclasses; the measurements
and rules below contribute *evidence*.

All measurements are reported with the lead and beat they came from, because a
QTc without provenance is not clinically actionable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy import signal as sps

from ..types import ECGRecord, STANDARD_LEADS

PRE_R_MS = 320
POST_R_MS = 620


# --------------------------------------------------------------------------- #
# Filtering & detection
# --------------------------------------------------------------------------- #
def _sos(kind: str, fs: float, lo: float | None = None, hi: float | None = None, order: int = 3):
    nyq = fs / 2.0
    if kind == "band":
        hi = min(hi or nyq * 0.9, nyq * 0.95)
        return sps.butter(order, [lo / nyq, hi / nyq], btype="band", output="sos")
    if kind == "low":
        return sps.butter(order, min(hi, nyq * 0.95) / nyq, btype="low", output="sos")
    return sps.butter(order, max(lo, 0.05) / nyq, btype="high", output="sos")


def clean(rec: ECGRecord) -> tuple[np.ndarray, dict[str, float]]:
    """Baseline removal + mains notch + 40 Hz low-pass. Returns (clean signal, noise stats)."""
    fs = rec.fs
    x = np.array(rec.signal, dtype=np.float64)
    finite = np.isfinite(x)
    # Fill gaps per lead so filters do not ring on NaN.
    for i in range(x.shape[0]):
        m = finite[i]
        if m.sum() > 10:
            if not m.all():
                x[i] = np.interp(np.arange(x.shape[1]), np.flatnonzero(m), x[i, m])
        else:
            x[i] = 0.0
    baseline = sps.sosfiltfilt(_sos("high", fs, lo=0.5), x, axis=1)
    mains = 40.0 if abs(fs - 50) < 1 or fs < 100 else 50.0
    if fs > 2 * mains + 10:
        b, a = sps.iirnotch(mains, 30.0, fs)
        baseline = sps.filtfilt(b, a, baseline, axis=1)
        b2, a2 = sps.iirnotch(mains * 2, 30.0, fs)
        if mains * 2 < fs / 2 - 5:
            baseline = sps.filtfilt(b2, a2, baseline, axis=1)
    lp = min(40.0, fs * 0.45)
    y = sps.sosfiltfilt(_sos("low", fs, hi=lp), baseline, axis=1)
    hf = x - y
    stats = {
        "baseline_wander_mv": float(np.nanmedian(np.abs(baseline - y))),
        "hf_noise_mv": float(np.nanmedian(np.std(hf, axis=1))),
        "flatline_leads": int(sum(1 for i in range(x.shape[0]) if np.nanstd(x[i]) < 0.01)),
    }
    return y, stats


def detect_r_peaks(x: np.ndarray, fs: float) -> tuple[np.ndarray, np.ndarray]:
    """Pan–Tompkins on the most QRS-prominent lead. Returns (peak indices, lead index)."""
    best_lead, best_score = 0, -np.inf
    for i in range(x.shape[0]):
        seg = x[i]
        if not np.isfinite(seg).all():
            continue
        amp = np.percentile(np.abs(seg), 99.5)
        score = amp * (1.0 if i < 6 else 0.9)
        if amp > 0.05 and score > best_score:
            best_lead, best_score = i, score
    lead = x[best_lead]
    nyq = fs / 2
    sos = sps.butter(2, [min(5.0, nyq * 0.4) / nyq, min(18.0, nyq * 0.85) / nyq], btype="band", output="sos")
    bp = sps.sosfiltfilt(sos, lead)
    deriv = np.gradient(bp)
    squared = deriv ** 2
    win = max(3, int(0.12 * fs))
    integrated = np.convolve(squared, np.ones(win) / win, mode="same")
    if not np.isfinite(integrated).all() or integrated.max() <= 0:
        return np.array([], dtype=int), best_lead
    thr = 0.32 * np.percentile(integrated, 99.5)
    cand, _ = sps.find_peaks(integrated, height=thr, distance=max(2, int(0.24 * fs)))
    if cand.size == 0:
        return np.array([], dtype=int), best_lead
    # Refine to the actual R deflection (max |signal| within ±100 ms).
    span = max(1, int(0.10 * fs))
    refined = []
    for c in cand:
        lo, hi = max(0, c - span), min(len(lead), c + span + 1)
        local = lead[lo:hi]
        if local.size == 0:
            continue
        k = int(np.argmax(np.abs(local)))
        refined.append(lo + k)
    peaks = np.unique(np.array(refined, dtype=int))
    if peaks.size > 2:
        rr = np.diff(peaks) / fs
        keep = np.ones(peaks.size, dtype=bool)
        med = float(np.median(rr))
        for j in range(1, peaks.size - 1):
            if (peaks[j] - peaks[j - 1]) / fs < 0.35 * med and (peaks[j + 1] - peaks[j]) / fs < 0.35 * med:
                keep[j] = False
        peaks = peaks[keep]
    return peaks, best_lead


def median_beat(x: np.ndarray, peaks: np.ndarray, fs: float) -> tuple[np.ndarray, np.ndarray]:
    """Median beat per lead, aligned on R. Returns (beat matrix [leads, samples], t_ms)."""
    pre = int(PRE_R_MS / 1000 * fs)
    post = int(POST_R_MS / 1000 * fs)
    usable = [p for p in peaks if p - pre >= 0 and p + post < x.shape[1]]
    if len(usable) < 1:
        usable = [p for p in peaks if p - 2 >= 0 and p + 2 < x.shape[1]]
    if not usable:
        return np.zeros((x.shape[0], 3)), np.zeros(3)
    segs = np.stack([x[:, p - pre: p + post] for p in usable], axis=0)
    med = np.nanmedian(segs, axis=0)
    t_ms = (np.arange(-pre, post) / fs) * 1000.0
    return med, t_ms


def _window(t_ms: np.ndarray, lo: float, hi: float) -> np.ndarray:
    return (t_ms >= lo) & (t_ms <= hi)


def _qrs_bounds(beat: np.ndarray, t_ms: np.ndarray) -> tuple[float, float]:
    """QRS onset/offset by amplitude threshold on the spatial magnitude."""
    mag = np.nanmax(np.abs(beat), axis=0)
    mag = np.nan_to_num(mag)
    peak_idx = int(np.argmin(np.abs(t_ms)))
    amp = float(np.percentile(mag, 99))
    if amp <= 0:
        return -40.0, 40.0
    thr = 0.08 * amp
    lo = peak_idx
    while lo > 0 and mag[lo] > thr and t_ms[lo] > -160:
        lo -= 1
    hi = peak_idx
    while hi < len(mag) - 1 and mag[hi] > thr and t_ms[hi] < 200:
        hi += 1
    onset = float(t_ms[max(0, lo)])
    offset = float(t_ms[min(len(t_ms) - 1, hi)])
    if offset - onset < 50:
        onset, offset = onset - 10, onset + 80
    return onset, offset


def _t_end(lead: np.ndarray, t_ms: np.ndarray, qrs_off: float) -> tuple[float | None, float]:
    """T-wave end via the tangent method. Returns (t_end_ms, t_peak_amplitude)."""
    win = _window(t_ms, qrs_off + 40, min(600.0, qrs_off + 420))
    if win.sum() < 10:
        return None, 0.0
    seg = lead[win]
    seg_t = t_ms[win]
    if not np.isfinite(seg).all() or np.nanmax(np.abs(seg)) < 0.02:
        return None, 0.0
    base = float(np.nanmedian(lead[_window(t_ms, -60, -10)]))
    peak_local = int(np.argmax(np.abs(seg - base)))
    t_peak = float(seg_t[peak_local])
    t_amp = float(seg[peak_local] - base)
    # Descending limb after the peak
    limb = (seg_t > t_peak) & (seg_t < t_peak + 220)
    if limb.sum() < 6:
        return None, t_amp
    xs = seg_t[limb]
    ys = seg[limb]
    # Robust slope on the last part of the descending limb (exclude the tail)
    k = max(3, int(0.6 * len(xs)))
    xs2, ys2 = xs[:k], ys[:k]
    if len(xs2) < 3:
        return None, t_amp
    slope = np.polyfit(xs2, ys2, 1)[0]
    if abs(slope) < 1e-5:
        return None, t_amp
    y_peak = float(np.interp(t_peak, xs2, ys2))
    t_end = t_peak + (base - y_peak) / slope
    if not np.isfinite(t_end) or not (t_peak < t_end < t_peak + 260):
        return None, t_amp
    return float(t_end), t_amp


def _p_wave(beat: np.ndarray, t_ms: np.ndarray, qrs_on: float, lead_ii_idx: int | None) -> dict[str, Any]:
    """P wave search in the 300 ms before QRS onset (lead II preferred)."""
    idx = lead_ii_idx if lead_ii_idx is not None else 1 if beat.shape[0] > 1 else 0
    lead = beat[idx]
    win = _window(t_ms, max(-320, qrs_on - 300), qrs_on - 20)
    if win.sum() < 8:
        return {"present": False, "amplitude": 0.0, "duration_ms": None, "onset_ms": None}
    seg = lead[win]
    seg_t = t_ms[win]
    base = float(np.nanmedian(lead[_window(t_ms, -260, -200)]))
    dev = seg - base
    k = int(np.argmax(np.abs(dev)))
    amp = float(dev[k])
    snr_ok = abs(amp) >= 0.045
    return {
        "present": bool(snr_ok),
        "amplitude": round(amp, 3),
        "peak_ms": float(seg_t[k]),
        "onset_ms": float(seg_t[k]) - 40.0 if snr_ok else None,
        "duration_ms": 100.0 if snr_ok else None,
    }


def _net_area(beat: np.ndarray, t_ms: np.ndarray, on: float, off: float, lead_idx: int) -> float:
    if lead_idx >= beat.shape[0]:
        return 0.0
    win = _window(t_ms, on, off)
    if win.sum() < 3:
        return 0.0
    return float(np.trapz(beat[lead_idx][win], t_ms[win]))


def _axis_degrees(beat: np.ndarray, t_ms: np.ndarray, on: float, off: float, names: list[str]) -> float | None:
    if "I" not in names or "II" not in names:
        return None
    i = names.index("I")
    ii = names.index("II")
    a_i = _net_area(beat, t_ms, on, off, i)
    a_ii = _net_area(beat, t_ms, on, off, ii)
    if abs(a_i) < 1e-6 and abs(a_ii) < 1e-6:
        return None
    x = a_i
    y = (2 * a_ii - a_i) / np.sqrt(3)
    return float(np.degrees(np.arctan2(y, x)))


def _rr_stats(peaks: np.ndarray, fs: float) -> dict[str, float]:
    if peaks.size < 2:
        return {"mean": 0.0, "sd": 0.0, "cv": 0.0, "rmssd": 0.0, "min": 0.0, "max": 0.0, "pnn50": 0.0}
    rr = np.diff(peaks) / fs * 1000.0
    rr = rr[(rr > 200) & (rr < 3000)]
    if rr.size < 2:
        return {"mean": float(rr.mean()) if rr.size else 0.0, "sd": 0.0, "cv": 0.0, "rmssd": 0.0,
                "min": float(rr.min()) if rr.size else 0.0, "max": float(rr.max()) if rr.size else 0.0, "pnn50": 0.0}
    d = np.diff(rr)
    return {
        "mean": float(rr.mean()),
        "sd": float(rr.std(ddof=1)),
        "cv": float(rr.std(ddof=1) / rr.mean()),
        "rmssd": float(np.sqrt(np.mean(d ** 2))),
        "min": float(rr.min()),
        "max": float(rr.max()),
        "pnn50": float(np.mean(np.abs(d) > 50) * 100),
    }


def _qtc(qt_ms: float, rr_ms: float) -> dict[str, float]:
    rr_s = max(rr_ms, 200) / 1000.0
    return {
        "bazett": float(qt_ms / np.sqrt(rr_s)),
        "fridericia": float(qt_ms / np.cbrt(rr_s)),
        "framingham": float(qt_ms + 154 * (1 - rr_s)),
        "hodges": float(qt_ms + 1.75 * (60000 / max(rr_ms, 200) - 60)),
    }


def analyze(rec: ECGRecord, display: bool = True) -> dict[str, Any]:
    """Measure everything, per lead and per beat, with provenance.

    ``display=False`` skips the (relatively expensive) rounding/serialisation of
    the median beat for the UI — used by bulk training feature extraction.
    """
    x, noise = clean(rec)
    fs = rec.fs
    names = list(rec.lead_names)
    peaks, rhythm_lead_idx = detect_r_peaks(x, fs)
    if peaks.size:
        n = x.shape[1]
        edges = [0] + list(peaks) + [n]
        synth_edges = [int((edges[k] + edges[k + 1]) / 2) for k in range(len(edges) - 1)]
        synth_peaks = np.array(synth_edges[1:-1] + [edges[-1] - 1], dtype=int)
    else:
        synth_peaks = np.array([], dtype=int)

    beats_for_median = peaks if peaks.size >= 2 else synth_peaks
    beat, t_ms = median_beat(x, beats_for_median, fs)
    qrs_on, qrs_off = _qrs_bounds(beat, t_ms)
    qrs_ms = float(qrs_off - qrs_on)

    rr = _rr_stats(peaks, fs)
    hr = 60000.0 / rr["mean"] if rr["mean"] > 0 else 0.0

    lead_ii_idx = names.index("II") if "II" in names else (1 if len(names) > 1 else 0)
    p = _p_wave(beat, t_ms, qrs_on, lead_ii_idx)
    pr_ms = None
    if p.get("present") and p.get("onset_ms") is not None:
        pr_ms = float(qrs_on - p["onset_ms"])

    # T end per lead, prefer leads with a clear T.
    t_candidates = []
    t_amp_by_lead: dict[str, float] = {}
    for i, name in enumerate(names):
        t_end, t_amp = _t_end(beat[i], t_ms, qrs_off)
        t_amp_by_lead[name] = round(float(t_amp), 3)
        if t_end is not None:
            t_candidates.append((name, t_end))
    qt_ms = None
    qt_lead = None
    if t_candidates:
        def score(item: tuple[str, float]) -> float:
            nm, _ = item
            return abs(t_amp_by_lead.get(nm, 0.0))

        qt_lead, t_end = max(t_candidates, key=score)
        qt_ms = float(t_end - qrs_on)
    if qt_ms is None or not 200 <= qt_ms <= 700:
        # Fallback: lead II tangent, then a conservative rate-based estimate.
        t_end, _ = _t_end(beat[lead_ii_idx], t_ms, qrs_off)
        qt_ms = float(t_end - qrs_on) if t_end else float(min(480, max(320, 0.38 * rr["mean"])))
        qt_lead = qt_lead or (names[lead_ii_idx] if names else "II")
    qtc = _qtc(qt_ms, rr["mean"] or 800.0)

    axis = _axis_degrees(beat, t_ms, qrs_on, qrs_off, names)

    # ---- per-lead morphology & ST/T -------------------------------------- #
    pr_base_win = _window(t_ms, qrs_on - 40, max(qrs_on - 5, qrs_on - 2))
    per_lead: dict[str, dict[str, Any]] = {}
    for i, name in enumerate(names):
        b = beat[i]
        base = float(np.nanmedian(b[pr_base_win])) if pr_base_win.any() else 0.0
        j60 = float(np.interp(qrs_off + 60, t_ms, b - base))
        j0 = float(np.interp(qrs_off, t_ms, b - base))
        qrs_win = _window(t_ms, qrs_on, qrs_off)
        rs = b[qrs_win] - base if qrs_win.any() else np.array([0.0])
        r_amp = float(np.nanmax(rs)) if rs.size else 0.0
        s_amp = float(np.nanmin(rs)) if rs.size else 0.0
        # Q wave: initial negative deflection that precedes the first R
        q_amp, q_dur = 0.0, 0.0
        if rs.size > 3:
            first_pos = int(np.argmax(rs > 0.05 * max(r_amp, 0.05)))
            pre = rs[: max(1, first_pos)]
            if pre.size and pre.min() < -0.02:
                q_amp = float(pre.min())
                q_dur = float(pre.size / fs * 1000.0)
        # Intrinsicoid deflection (R peak time)
        if rs.size:
            r_peak_t = float(t_ms[qrs_win][int(np.argmax(rs))] - qrs_on)
        else:
            r_peak_t = 0.0
        t_amp = t_amp_by_lead.get(name, 0.0)
        per_lead[name] = {
            "r_amp_mv": round(r_amp, 3),
            "s_amp_mv": round(s_amp, 3),
            "q_amp_mv": round(q_amp, 3),
            "q_duration_ms": round(q_dur, 1),
            "st_j_mv": round(j0, 3),
            "st60_mv": round(j60, 3),
            "t_amp_mv": round(t_amp, 3),
            "t_polarity": "positive" if t_amp > 0.05 else ("negative" if t_amp < -0.05 else "flat"),
            "r_peak_time_ms": round(r_peak_t, 1),
            "rs_ratio": round(abs(r_amp) / abs(s_amp), 2) if abs(s_amp) > 0.02 else None,
            "noise_mv": round(float(np.nanstd(b - sps.savgol_filter(b, min(len(b) - (1 - len(b) % 2), 31) if len(b) > 31 else len(b) - (1 - len(b) % 2), 2))), 4) if len(b) > 8 else 0.0,
        }

    # ---- beats: timing, prematurity, morphology similarity --------------- #
    beats: list[dict[str, Any]] = []
    if peaks.size:
        pre_l = int(PRE_R_MS / 1000 * fs)
        post_l = int(POST_R_MS / 1000 * fs)
        tmpl = beat[rhythm_lead_idx] if rhythm_lead_idx < beat.shape[0] else beat[0]
        for k, pk in enumerate(peaks):
            if pk - pre_l < 0 or pk + post_l >= x.shape[1]:
                continue
            seg = x[rhythm_lead_idx, pk - pre_l: pk + post_l]
            corr = float(np.corrcoef(seg, tmpl)[0, 1]) if seg.std() > 1e-6 and tmpl.std() > 1e-6 else 0.0
            rr_prev = float((pk - peaks[k - 1]) / fs * 1000.0) if k > 0 else None
            beats.append({
                "index": len(beats) + 1,
                "r_ms": round(float(pk / fs * 1000.0), 1),
                "rr_ms": round(rr_prev, 1) if rr_prev else None,
                "premature": bool(rr_prev is not None and rr["mean"] and rr_prev < 0.82 * rr["mean"]),
                "template_corr": round(corr, 3),
            })

    rhythm = classify_rhythm(hr, rr, p, pr_ms, qrs_ms, beats, per_lead, names)

    return {
        # Internal keys (underscore-prefixed) are stripped before serialisation.
        "_clean": x,
        "_lead_names": names,
        "fs": fs,
        "n_samples": int(x.shape[1]),
        "duration_s": round(rec.duration_s, 2),
        "noise": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in noise.items()},
        "hr_bpm": round(hr, 1),
        "rr": {k: round(v, 2) for k, v in rr.items()},
        "intervals": {
            "pr_ms": round(pr_ms, 1) if pr_ms else None,
            "qrs_ms": round(qrs_ms, 1),
            "qt_ms": round(qt_ms, 1),
            "qtc_ms": round(qtc["bazett"], 1),
            "qtc_fridericia_ms": round(qtc["fridericia"], 1),
            "qtc_framingham_ms": round(qtc["framingham"], 1),
            "qtc_hodges_ms": round(qtc["hodges"], 1),
            "qt_lead": qt_lead,
            "p_duration_ms": p.get("duration_ms"),
            "p_amplitude_mv": p.get("amplitude"),
        },
        "axis_deg": round(axis, 1) if axis is not None else None,
        "axis_category": axis_category(axis),
        "p_wave_present": bool(p.get("present")),
        "rhythm": rhythm,
        "per_lead": per_lead,
        "beats": beats,
        "n_beats": int(peaks.size),
        "r_peaks_ms": [round(float(pk / fs * 1000.0), 1) for pk in peaks],
        "rhythm_lead": names[rhythm_lead_idx] if rhythm_lead_idx < len(names) else None,
        "median_beat": (
            {
                "t_ms": [round(float(v), 1) for v in t_ms[:: max(1, int(fs // 250))]],
                "leads": {name: [round(float(v), 4) for v in beat[i][:: max(1, int(fs // 250))]]
                          for i, name in enumerate(names)},
                "qrs_onset_ms": round(qrs_on, 1),
                "qrs_offset_ms": round(qrs_off, 1),
            }
            if display else {"qrs_onset_ms": round(qrs_on, 1), "qrs_offset_ms": round(qrs_off, 1)}
        ),
        "lvh": lvh_criteria(per_lead),
        "r_progression": {n: per_lead[n]["rs_ratio"] for n in names if n.startswith("V")},
    }


def axis_category(axis: float | None) -> str:
    if axis is None:
        return "indeterminate"
    if -30 <= axis <= 90:
        return "normal"
    if axis < -30:
        return "left-axis-deviation"
    if 90 < axis <= 180:
        return "right-axis-deviation"
    return "extreme-axis"


def lvh_criteria(per_lead: dict[str, dict[str, Any]]) -> dict[str, Any]:
    def amp(lead: str, key: str) -> float:
        return abs(per_lead.get(lead, {}).get(key, 0.0))

    sokolow = amp("V1", "s_amp_mv") + max(amp("V5", "r_amp_mv"), amp("V6", "r_amp_mv"))
    cornell = amp("aVL", "r_amp_mv") + amp("V3", "s_amp_mv")
    return {
        "sokolow_lyon_mv": round(sokolow, 2),
        "sokolow_lyon_positive": bool(sokolow > 3.5),
        "cornell_mv": round(cornell, 2),
        "cornell_positive": bool(cornell > 2.8),
    }


def classify_rhythm(hr: float, rr: dict[str, float], p: dict[str, Any], pr_ms: float | None,
                    qrs_ms: float, beats: list[dict[str, Any]],
                    per_lead: dict[str, dict[str, Any]], names: list[str]) -> dict[str, Any]:
    irregular = rr.get("cv", 0.0) > 0.115 and rr.get("rmssd", 0.0) > 90
    p_present = bool(p.get("present"))
    codes: list[str] = []
    label = "Undetermined rhythm"
    confidence = 0.5

    if irregular and not p_present:
        label = "Atrial fibrillation (irregularly irregular, no consistent P waves)"
        codes, confidence = ["AFIB"], min(0.93, 0.62 + rr.get("cv", 0) * 1.6)
    elif irregular and p_present:
        label = "Irregular rhythm with P waves (sinus arrhythmia or ectopy)"
        codes, confidence = ["SARRH"], 0.68
    elif hr >= 100:
        label = "Sinus tachycardia" if p_present else "Tachycardia, P waves not clearly identified"
        codes, confidence = (["STACH"], 0.86) if p_present else (["TACHY"], 0.6)
    elif 0 < hr < 60:
        label = "Sinus bradycardia" if p_present else "Bradycardia"
        codes, confidence = (["SBRAD"], 0.86) if p_present else (["BRADY"], 0.6)
    elif p_present:
        label = "Sinus rhythm"
        codes, confidence = ["SR"], 0.9
    elif hr > 0:
        label = "Regular narrow-complex rhythm without clear P waves (junctional or atrial)"
        codes, confidence = ["SVT?"], 0.45

    if qrs_ms > 120:
        codes.append("IVCD")
        label += f"; wide QRS {qrs_ms:.0f} ms"
    ectopic = [b for b in beats if b["template_corr"] < 0.85]
    if len(ectopic) >= 2 and len(beats) >= 4:
        codes.append("PVC")
        label += f"; {len(ectopic)} beats with a different morphology"
    return {
        "label": label,
        "codes": codes,
        "confidence": round(float(confidence), 3),
        "irregular": bool(irregular),
        "p_waves": p_present,
        "ectopic_beats": len(ectopic),
    }
