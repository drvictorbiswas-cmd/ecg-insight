"""Measure the image pipeline against ground truth (render → degrade → digitise).

For N test-fold PTB-XL records:
1. render the real 12-lead waveform onto ECG paper (3×4 + rhythm strip),
2. degrade it like a phone photo (perspective, rotation, glare, shadow, blur, JPEG),
3. run the production digitiser on the resulting pixels,
4. compare the recovered waveform with the signal we rendered.

Reports per-lead correlation / MAE, heart-rate agreement, and the end-to-end
superclass AUROC obtained from *digitised* signals.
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
sys.path.insert(0, str(ROOT / "ml"))

from render_ecg import degrade, render_paper  # noqa: E402

CLASSES = ["NORM", "MI", "STTC", "CD", "HYP"]


def load_subset(n: int, seed: int = 11, fold: int = 10):
    data_dir = Path("/tmp/ptbxl")
    root = next(data_dir.glob("ptb-xl*"))
    df = pd.read_csv(root / "ptbxl_database.csv", index_col="ecg_id")
    df["scp_codes"] = df["scp_codes"].apply(ast.literal_eval)
    scp = pd.read_csv(root / "scp_statements.csv", index_col=0)
    scp = scp[scp["diagnostic"] == 1]
    sub = df[df["strat_fold"] == fold].sample(n=n, random_state=seed)
    rows = []
    for rec_id, row in sub.iterrows():
        labels = set()
        for code, lik in row["scp_codes"].items():
            if lik >= 50 and code in scp.index:
                cls = scp.loc[code, "diagnostic_class"]
                if isinstance(cls, str) and cls in CLASSES:
                    labels.add(cls)
        rows.append((int(rec_id), str(root / row.filename_lr), labels))
    return rows


def align(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    a = a - np.nanmean(a)
    b = b - np.nanmean(b)
    if np.nanstd(a) < 1e-6 or np.nanstd(b) < 1e-6:
        return a, b
    lags = range(-int(0.15 * len(a)), int(0.15 * len(a)), max(1, len(a) // 400))
    best, best_lag = -1.0, 0
    for lag in lags:
        if lag >= 0:
            x, y = a[lag:], b[: n - lag]
        else:
            x, y = a[: n + lag], b[-lag:]
        if len(x) < 50:
            continue
        r = np.corrcoef(x, y)[0, 1]
        if r > best:
            best, best_r_lag = r, lag
    return a, b


def corr(a: np.ndarray, b: np.ndarray) -> float:
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    if n < 20 or np.std(a) < 1e-6 or np.std(b) < 1e-6:
        return float("nan")
    return float(np.corrcoef(a, b)[0, 1])


def main() -> None:
    import wfdb

    from app.pipeline.analysis import analyze, detect_r_peaks, clean
    from app.pipeline.features import extract
    from app.pipeline.image_ecg import digitize_photograph
    from app.pipeline.ingest import normalise_lead
    from app.pipeline.quality import assess, assess_image
    from app.pipeline.report import ml_probabilities
    from app.types import ECGRecord

    n = int(sys.argv[1]) if len(sys.argv) > 1 else 120
    heavy = "--heavy" in sys.argv
    rows = load_subset(n)
    per_lead_r: dict[str, list[float]] = {l: [] for l in ["I", "II", "III", "aVR", "aVL", "aVF", "V1", "V2", "V3", "V4", "V5", "V6"]}
    per_lead_mae: dict[str, list[float]] = {k: [] for k in per_lead_r}
    hr_errors: list[float] = []
    quality_scores: list[float] = []
    accepted = 0
    y_true, p_dig, p_clean = [], [], []
    failures = 0
    t0 = time.time()

    for k, (rec_id, base, labels) in enumerate(rows):
        try:
            r = wfdb.rdrecord(base)
            sig = np.asarray(r.p_signal, dtype=np.float32).T
            names = [normalise_lead(x) or x for x in r.sig_name]
            signals = {n_: sig[i] for i, n_ in enumerate(names)}
            if "II" not in signals or len(signals) < 10:
                continue
            # render at 4x the 100 Hz sampling for smooth print
            from scipy.signal import resample_poly

            hi = {n_: resample_poly(v, 5, 2).astype(np.float64) for n_, v in signals.items()}
            paper = render_paper(hi, fs=250.0, duration=min(10.0, sig.shape[1] / 100.0))
            photo = degrade(paper, seed=1000 + k, heavy=heavy)

            rec_img = digitize_photograph(photo, f"render_{rec_id}.jpg")
            q = assess(rec_img, assess_image(photo))
            quality_scores.append(q.score)
            accepted += int(q.accepted)

            # Waveform fidelity. A 3×4 print devotes one 2.5 s column to each lead, so
            # compare a lead against the ground-truth window it was printed from —
            # comparing it with the full 10 s strip would report r≈0 for a perfect
            # extraction. Lead II additionally has the 10 s rhythm strip.
            columns = {"I": 0, "II": 0, "III": 0, "aVR": 1, "aVL": 1, "aVF": 1,
                       "V1": 2, "V2": 2, "V3": 2, "V4": 3, "V5": 3, "V6": 3}

            def printed_window(lead: str) -> np.ndarray:
                full = signals[lead]
                if lead == "II":
                    return full
                span = full.shape[0] / 4.0
                c = columns.get(lead, 0)
                return full[int(c * span):int((c + 1) * span)]

            gt = signals["II"]
            got = rec_img.lead("II")
            if got is not None:
                gt_rs = np.interp(np.linspace(0, 1, len(got)), np.linspace(0, 1, len(gt)), gt)
                per_lead_r["II"].append(corr(got, gt_rs))
                scale = np.nanstd(gt_rs) / (np.nanstd(got) + 1e-9)
                per_lead_mae["II"].append(float(np.nanmean(np.abs(got * min(scale, 3.0) - gt_rs))))
                for lead, gt_lead in signals.items():
                    seg = rec_img.lead(lead)
                    if seg is None or lead not in per_lead_r:
                        continue
                    # The record tiles a short lead to a common time base; compare
                    # only the window that was actually printed for that lead.
                    win = rec_img.meta.get("lead_windows_s", {}).get(lead, 10.0)
                    seg = seg[: int(win * rec_img.fs)]
                    gt_lead = printed_window(lead)
                    gt_i = np.interp(np.linspace(0, 1, len(seg)), np.linspace(0, 1, len(gt_lead)), gt_lead)
                    per_lead_r[lead].append(corr(seg, gt_i))
                    sc = np.nanstd(gt_i) / (np.nanstd(seg) + 1e-9)
                    per_lead_mae[lead].append(float(np.nanmean(np.abs(seg * min(sc, 3.0) - gt_i))))

                x_img, _ = clean(rec_img)
                pk_img, _ = detect_r_peaks(x_img, rec_img.fs)
                x_gt = ECGRecord(signal=sig, fs=100.0, lead_names=names, source="wfdb").to_full_12()
                xg, _ = clean(x_gt)
                pk_gt, _ = detect_r_peaks(xg, 100.0)
                if len(pk_img) > 1 and len(pk_gt) > 1:
                    hr_img = 60000 / np.median(np.diff(pk_img) / rec_img.fs * 1000)
                    hr_gt = 60000 / np.median(np.diff(pk_gt) / 100.0 * 1000)
                    hr_errors.append(abs(hr_img - hr_gt))

            a_img = analyze(rec_img, display=False)
            v_img = extract(a_img, rec_img)
            a_gt = analyze(ECGRecord(signal=sig, fs=100.0, lead_names=names, source="wfdb").to_full_12(), display=False)
            v_gt = extract(a_gt, ECGRecord(signal=sig, fs=100.0, lead_names=names, source="wfdb").to_full_12())
            y_true.append([1 if c in labels else 0 for c in CLASSES])
            pr_img = ml_probabilities(v_img) or {}
            pr_gt = ml_probabilities(v_gt) or {}
            p_dig.append([float(pr_img.get(c, np.nan)) for c in CLASSES])
            p_clean.append([float(pr_gt.get(c, np.nan)) for c in CLASSES])
        except Exception as exc:  # pragma: no cover - data dependent
            failures += 1
            if failures <= 3:
                print(f"  [fail] {rec_id}: {type(exc).__name__}: {exc}", flush=True)
        if (k + 1) % 40 == 0:
            print(f"  {k + 1}/{len(rows)} ({time.time() - t0:.0f}s)", flush=True)

    from sklearn.metrics import roc_auc_score

    y = np.array(y_true)
    p_img = np.array(p_dig, dtype=float)
    p_gt = np.array(p_clean, dtype=float)
    auroc_dig = {}
    auroc_clean = {}
    for j, c in enumerate(CLASSES):
        mask = ~np.isnan(p_img[:, j]) & ~np.isnan(p_gt[:, j])
        if y[mask, j].min() == y[mask, j].max():
            continue
        auroc_dig[c] = round(float(roc_auc_score(y[mask, j], p_img[mask, j])), 4)
        auroc_clean[c] = round(float(roc_auc_score(y[mask, j], p_gt[mask, j])), 4)

    result = {
        "n_records": len(rows),
        "n_evaluated": int(len(y)),
        "failures": failures,
        "degradation": "heavy" if heavy else "standard",
        "seconds": round(time.time() - t0, 1),
        "per_lead_correlation_median": {l: round(float(np.nanmedian(v)) if v else float("nan"), 3) for l, v in per_lead_r.items()},
        "per_lead_mae_median_mv": {l: round(float(np.nanmedian(v)) if v else float("nan"), 3) for l, v in per_lead_mae.items()},
        "lead_ii_correlation_median": round(float(np.nanmedian(per_lead_r["II"])), 3) if per_lead_r["II"] else None,
        "hr_mae_bpm": round(float(np.nanmedian(hr_errors)), 2) if hr_errors else None,
        "hr_within_5bpm_pct": round(float(np.mean(np.array(hr_errors) <= 5) * 100), 1) if hr_errors else None,
        "quality_median": round(float(np.median(quality_scores)), 3) if quality_scores else None,
        "accepted_pct": round(accepted / max(1, len(quality_scores)) * 100, 1),
        "auroc_digitised": auroc_dig,
        "auroc_clean_same_subset": auroc_clean,
    }
    if auroc_dig and auroc_clean:
        result["macro_auroc_digitised"] = round(float(np.mean(list(auroc_dig.values()))), 4)
        result["macro_auroc_clean_same_subset"] = round(float(np.mean(list(auroc_clean.values()))), 4)

    out = ROOT / "ml" / "results"
    out.mkdir(parents=True, exist_ok=True)
    name = "digitization_heavy.json" if heavy else "digitization.json"
    (out / name).write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
