"""One feature vector, two consumers: training and serving.

The PTB-XL training script and the live API both call :func:`extract`. If they
diverged, offline AUROC would stop meaning anything for the deployed model, so the
order and meaning of every feature is fixed here and nowhere else.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from ..types import STANDARD_LEADS, ECGRecord

LEADS = list(STANDARD_LEADS)
PER_LEAD_KEYS = [
    "r_amp_mv", "s_amp_mv", "q_amp_mv", "st_j_mv", "st60_mv", "t_amp_mv",
    "r_peak_time_ms", "q_duration_ms", "rs_ratio",
]

FEATURE_NAMES: list[str] = (
    ["hr_bpm", "rr_sd", "rr_cv", "rmssd", "pnn50",
     "pr_ms", "qrs_ms", "qt_ms", "qtc_bazett", "qtc_fridericia",
     "axis_sin", "axis_cos", "p_amplitude", "n_beats"]
    + [f"{lead}_{key}" for lead in LEADS for key in PER_LEAD_KEYS]
    + ["sokolow_lyon", "cornell", "max_st_elev", "max_st_dep", "n_st_elev_0_1",
       "n_st_dep_0_05", "n_t_inversion", "inferior_st_sum", "anterior_st_sum",
       "lateral_st_sum", "qrs_wide", "axis_abnormal", "low_voltage",
       "r_progression_bad", "hr_high", "hr_low", "qtc_long"]
)


def _g(v: Any, default: float = np.nan) -> float:
    try:
        if v is None:
            return default
        return float(v)
    except (TypeError, ValueError):
        return default


def extract(analysis: dict[str, Any], rec: ECGRecord) -> np.ndarray:
    """Build the fixed-length vector. Missing leads become NaN (imputed downstream)."""
    a = analysis
    iv = a.get("intervals", {})
    rr = a.get("rr", {})
    per_lead = a.get("per_lead", {})
    axis = a.get("axis_deg")
    axis_rad = np.radians(axis) if axis is not None else 0.0
    lvh = a.get("lvh", {})

    st_values = {l: per_lead.get(l, {}).get("st60_mv", np.nan) for l in LEADS}
    st_arr = np.array([v for v in st_values.values() if np.isfinite(v)], dtype=float)
    t_inv = sum(1 for l in LEADS if (per_lead.get(l, {}).get("t_amp_mv") or 0) < -0.05)

    def region_sum(leads: list[str]) -> float:
        vals = [st_values.get(l, 0.0) for l in leads]
        vals = [v for v in vals if np.isfinite(v)]
        return float(np.sum(vals)) if vals else 0.0

    limb_amps = [abs(_g(per_lead.get(l, {}).get("r_amp_mv"), 0)) + abs(_g(per_lead.get(l, {}).get("s_amp_mv"), 0))
                 for l in ("I", "II", "III", "aVR", "aVL", "aVF")]

    values: list[float] = [
        _g(a.get("hr_bpm")), _g(rr.get("sd")), _g(rr.get("cv")), _g(rr.get("rmssd")), _g(rr.get("pnn50")),
        _g(iv.get("pr_ms")), _g(iv.get("qrs_ms")), _g(iv.get("qt_ms")), _g(iv.get("qtc_ms")),
        _g(iv.get("qtc_fridericia_ms")),
        float(np.sin(axis_rad)), float(np.cos(axis_rad)),
        _g(iv.get("p_amplitude_mv"), 0.0), _g(a.get("n_beats")),
    ]
    for lead in LEADS:
        d = per_lead.get(lead, {})
        for key in PER_LEAD_KEYS:
            values.append(_g(d.get(key)))
    values += [
        _g(lvh.get("sokolow_lyon_mv")), _g(lvh.get("cornell_mv")),
        float(np.nanmax(st_arr)) if st_arr.size else 0.0,
        float(np.nanmin(st_arr)) if st_arr.size else 0.0,
        float(np.sum(st_arr > 0.1)) if st_arr.size else 0.0,
        float(np.sum(st_arr < -0.05)) if st_arr.size else 0.0,
        float(t_inv),
        region_sum(["II", "III", "aVF"]),
        region_sum(["V1", "V2", "V3", "V4"]),
        region_sum(["I", "aVL", "V5", "V6"]),
        1.0 if _g(iv.get("qrs_ms"), 0) > 120 else 0.0,
        1.0 if axis is not None and not -30 <= axis <= 90 else 0.0,
        1.0 if limb_amps and max(limb_amps) < 0.5 else 0.0,
        1.0 if _g(per_lead.get("V3", {}).get("r_amp_mv"), 0) < 0.3 else 0.0,
        1.0 if _g(a.get("hr_bpm"), 0) > 100 else 0.0,
        1.0 if 0 < _g(a.get("hr_bpm"), 0) < 60 else 0.0,
        1.0 if _g(iv.get("qtc_ms"), 0) > 460 else 0.0,
    ]
    vec = np.array(values, dtype=np.float64)
    if vec.size != len(FEATURE_NAMES):
        raise AssertionError(f"feature length mismatch: {vec.size} != {len(FEATURE_NAMES)}")
    return vec
