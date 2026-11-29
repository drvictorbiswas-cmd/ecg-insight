"""PTB-XL → feature matrix, using the *serving* code path.

For every record in the 100 Hz release we run ``app.pipeline.analysis.analyze`` and
``app.pipeline.features.extract`` — the same functions the API calls — so the
offline AUROC describes the deployed model rather than a parallel research script.

Labels come from the SCP-ECG statement taxonomy: ``scp_codes`` keys with a
likelihood ≥ 50 are mapped to their diagnostic superclass (NORM/MI/STTC/CD/HYP).
Rows are tagged with ``strat_fold`` so the official folds can be used (1–8 train,
9 validation, 10 test).

Usage:
    python ml/build_features.py --data /tmp/ptbxl --out /tmp/ecg_features.npz
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

SUPERCLASSES = ["NORM", "MI", "STTC", "CD", "HYP"]


def load_metadata(data_dir: Path) -> pd.DataFrame:
    root = next(data_dir.glob("ptb-xl*"))
    df = pd.read_csv(root / "ptbxl_database.csv", index_col="ecg_id")
    df["scp_codes"] = df["scp_codes"].apply(ast.literal_eval)
    scp = pd.read_csv(root / "scp_statements.csv", index_col=0)
    scp = scp[scp["diagnostic"] == 1]
    return df, scp


def labels_for(codes: dict[str, float], scp: pd.DataFrame, min_likelihood: float = 50.0) -> set[str]:
    out: set[str] = set()
    for code, likelihood in codes.items():
        if likelihood < min_likelihood:
            continue
        if code not in scp.index:
            continue
        cls = scp.loc[code, "diagnostic_class"]
        if isinstance(cls, str) and cls in SUPERCLASSES:
            out.add(cls)
    return out


def process_one(args: tuple[str, str]) -> tuple[int, np.ndarray | None, str]:
    import wfdb

    rec_id, base = args
    from app.pipeline.analysis import analyze
    from app.pipeline.features import extract
    from app.pipeline.ingest import normalise_lead
    from app.types import ECGRecord

    try:
        r = wfdb.rdrecord(base)
        sig = np.asarray(r.p_signal, dtype=np.float32).T
        names = [normalise_lead(n) or n for n in r.sig_name]
        rec = ECGRecord(signal=sig, fs=float(r.fs), lead_names=names, source="wfdb").to_full_12()
        a = analyze(rec, display=False)
        vec = extract(a, rec)
        return int(rec_id), vec, ""
    except Exception as exc:  # pragma: no cover - data dependent
        return int(rec_id), None, f"{type(exc).__name__}: {exc}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="/tmp/ptbxl")
    ap.add_argument("--out", default="/tmp/ecg_features.npz")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    data_dir = Path(args.data)
    root = next(data_dir.glob("ptb-xl*"))
    df, scp = load_metadata(data_dir)
    if args.limit:
        df = df.head(args.limit)

    jobs = [(str(idx), str(root / row.filename_lr)) for idx, row in df.iterrows()]
    print(f"[features] {len(jobs)} records, {args.workers} workers", flush=True)

    t0 = time.time()
    rows: list[tuple[int, np.ndarray | None]] = []
    errors = 0
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        for i, (rec_id, vec, err) in enumerate(ex.map(process_one, jobs, chunksize=32)):
            if vec is None:
                errors += 1
                if errors <= 5:
                    print(f"  [skip] {rec_id}: {err}", flush=True)
            rows.append((rec_id, vec))
            if (i + 1) % 2000 == 0:
                rate = (i + 1) / (time.time() - t0)
                print(f"  {i + 1}/{len(jobs)} ({rate:.0f}/s, {errors} errors)", flush=True)

    ids, feats = [], []
    for rec_id, vec in rows:
        if vec is None:
            continue
        ids.append(rec_id)
        feats.append(vec)
    X = np.vstack(feats)
    id_arr = np.array(ids)

    sub = df.loc[id_arr]
    Y = np.zeros((len(id_arr), len(SUPERCLASSES)), dtype=np.int8)
    for i, codes in enumerate(sub["scp_codes"].values):
        labs = labels_for(codes, scp)
        for j, cls in enumerate(SUPERCLASSES):
            if cls in labs:
                Y[i, j] = 1
    folds = sub["strat_fold"].to_numpy(dtype=np.int16)

    np.savez_compressed(
        args.out, X=X.astype(np.float32), Y=Y, folds=folds, ids=id_arr,
        classes=np.array(SUPERCLASSES),
    )
    meta = {
        "n_records": int(X.shape[0]),
        "n_features": int(X.shape[1]),
        "errors": errors,
        "seconds": round(time.time() - t0, 1),
        "class_positive_counts": {c: int(Y[:, j].sum()) for j, c in enumerate(SUPERCLASSES)},
        "fold_counts": {int(f): int((folds == f).sum()) for f in np.unique(folds)},
    }
    Path(args.out).with_suffix(".json").write_text(json.dumps(meta, indent=2))
    print("[features] done:", json.dumps(meta), flush=True)


if __name__ == "__main__":
    main()
