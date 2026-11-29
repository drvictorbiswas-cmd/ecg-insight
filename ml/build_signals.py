"""Cache the raw 100 Hz waveforms for CNN training as a memory-mapped float16 array.

21 799 × 12 × 1000 samples is 2.6 GB in float32; float16 halves that and lets the
training loop stream batches from disk instead of re-reading 40 000 small files.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
SUPERCLASSES = ["NORM", "MI", "STTC", "CD", "HYP"]


def read_one(base: str) -> np.ndarray | None:
    import wfdb

    try:
        r = wfdb.rdrecord(base)
        sig = np.asarray(r.p_signal, dtype=np.float32).T  # (leads, samples)
        out = np.zeros((12, 1000), dtype=np.float32)
        n = min(12, sig.shape[0])
        m = min(1000, sig.shape[1])
        out[:n, :m] = sig[:n, :m]
        return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)
    except Exception:
        return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="/tmp/ptbxl")
    ap.add_argument("--out", default="/tmp/ecg_signals")
    args = ap.parse_args()

    data_dir = Path(args.data)
    root = next(data_dir.glob("ptb-xl*"))
    df = pd.read_csv(root / "ptbxl_database.csv", index_col="ecg_id")
    df["scp_codes"] = df["scp_codes"].apply(ast.literal_eval)
    scp = pd.read_csv(root / "scp_statements.csv", index_col=0)
    scp = scp[scp["diagnostic"] == 1]

    jobs = [str(root / row.filename_lr) for _, row in df.iterrows()]
    X = np.lib.format.open_memmap(args.out + ".npy", mode="w+", dtype=np.float16, shape=(len(jobs), 12, 1000))
    ok = 0
    with ProcessPoolExecutor(max_workers=2) as ex:
        for i, sig in enumerate(ex.map(read_one, jobs, chunksize=32)):
            if sig is None:
                sig = np.zeros((12, 1000), dtype=np.float32)
            else:
                ok += 1
            X[i] = sig.astype(np.float16)
            if (i + 1) % 4000 == 0:
                print(f"  {i + 1}/{len(jobs)}", flush=True)
    X.flush()

    Y = np.zeros((len(df), len(SUPERCLASSES)), dtype=np.int8)
    for i, codes in enumerate(df["scp_codes"].values):
        for code, lik in codes.items():
            if lik < 50 or code not in scp.index:
                continue
            cls = scp.loc[code, "diagnostic_class"]
            if isinstance(cls, str) and cls in SUPERCLASSES:
                Y[i, SUPERCLASSES.index(cls)] = 1
    np.savez(args.out + "_labels.npz", Y=Y, folds=df["strat_fold"].to_numpy(np.int16),
             ids=df.index.to_numpy(), classes=np.array(SUPERCLASSES))
    Path(args.out + ".json").write_text(json.dumps({"n": len(df), "ok": ok}, indent=2))
    print(f"signals cached: {ok}/{len(df)}")


if __name__ == "__main__":
    main()
