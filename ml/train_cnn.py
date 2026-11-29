"""Compact 1-D ResNet over raw 12-lead waveforms (PTB-XL, 100 Hz).

Rows are the same folds as the feature model (1–8 train, 9 validation, 10 test), so
the two families are directly comparable. The CNN sees the waveform; the GBM sees
measurements. Serving uses whichever wins on fold 10 (the ONNX export of this net
when available, else the GBM).

This model is small on purpose (~400k parameters): it must run on a district
hospital's CPU, not a GPU cluster.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parents[1]
CLASSES = ["NORM", "MI", "STTC", "CD", "HYP"]


class Block(nn.Module):
    def __init__(self, cin: int, cout: int, stride: int = 1) -> None:
        super().__init__()
        self.c1 = nn.Conv1d(cin, cout, 7, stride=stride, padding=3, bias=False)
        self.b1 = nn.BatchNorm1d(cout)
        self.c2 = nn.Conv1d(cout, cout, 5, padding=2, bias=False)
        self.b2 = nn.BatchNorm1d(cout)
        self.act = nn.ReLU(inplace=True)
        self.short = (
            nn.Sequential(nn.Conv1d(cin, cout, 1, stride=stride, bias=False), nn.BatchNorm1d(cout))
            if (cin != cout or stride != 1)
            else nn.Identity()
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        y = self.act(self.b1(self.c1(x)))
        y = self.b2(self.c2(y))
        return self.act(y + self.short(x))


class ECGNet(nn.Module):
    def __init__(self, n_leads: int = 12, n_classes: int = 5) -> None:
        super().__init__()
        self.stem = nn.Sequential(
            nn.Conv1d(n_leads, 48, 11, stride=2, padding=5, bias=False),
            nn.BatchNorm1d(48),
            nn.ReLU(inplace=True),
        )
        self.blocks = nn.Sequential(Block(48, 48), Block(48, 96, 2), Block(96, 192, 2), Block(192, 256, 2))
        self.head = nn.Sequential(nn.AdaptiveAvgPool1d(1), nn.Flatten(), nn.Dropout(0.25), nn.Linear(256, n_classes))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.head(self.blocks(self.stem(x)))


def normalise(batch: np.ndarray) -> np.ndarray:
    """Per-record, per-lead centring + a single robust gain per record.

    One gain across all 12 leads preserves the *relative* amplitudes that carry
    voltage criteria (LVH, low voltage) while removing machine/gain differences.
    """
    x = batch.astype(np.float32)
    x = x - np.median(x, axis=2, keepdims=True)
    scale = np.percentile(np.abs(x), 99.5, axis=(1, 2), keepdims=True).astype(np.float32)
    return (x / np.maximum(scale, 0.5)).astype(np.float32)


def augment(x: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    n = x.shape[0]
    gains = rng.uniform(0.88, 1.12, size=(n, 1, 1)).astype(np.float32)
    x = x * gains
    shifts = rng.integers(-40, 40, size=n)
    for i, s in enumerate(shifts):
        if s:
            x[i] = np.roll(x[i], int(s), axis=1)
    noise = rng.normal(0, 0.02, size=x.shape).astype(np.float32)
    x = x + noise
    t = np.linspace(0, 10, x.shape[2], dtype=np.float32)
    for i in range(n):
        if rng.random() < 0.5:
            f = rng.uniform(0.15, 0.6)
            amp = rng.uniform(0.02, 0.12)
            x[i] += amp * np.sin(2 * np.pi * f * t + rng.uniform(0, 6.28)).astype(np.float32)
        if rng.random() < 0.3:  # lead dropout: simulates a loose electrode
            lead = rng.integers(0, x.shape[1])
            x[i, lead] *= 0.1
    return x.astype(np.float32)


def auroc(y: np.ndarray, p: np.ndarray) -> float:
    from sklearn.metrics import roc_auc_score

    return float(roc_auc_score(y, p)) if y.min() != y.max() else float("nan")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--signals", default="/tmp/ecg_signals")
    ap.add_argument("--epochs", type=int, default=16)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--out", default=str(ROOT / "backend" / "app" / "models"))
    ap.add_argument("--max-seconds", type=float, default=0.0,
                    help="Stop training after this wall-clock budget and evaluate the best weights.")
    args = ap.parse_args()

    torch.set_num_threads(2)
    X = np.load(args.signals + ".npy", mmap_mode="r")
    lab = np.load(args.signals + "_labels.npz")
    Y, folds = lab["Y"], lab["folds"]
    tr, va, te = np.flatnonzero(folds <= 8), np.flatnonzero(folds == 9), np.flatnonzero(folds == 10)
    print(f"train={len(tr)} val={len(va)} test={len(te)}", flush=True)

    model = ECGNet()
    n_params = sum(p.numel() for p in model.parameters())
    print(f"parameters={n_params / 1e3:.0f}k", flush=True)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    steps = math.ceil(len(tr) / args.batch) * args.epochs
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=args.lr, total_steps=steps, pct_start=0.2)
    pos = Y[tr].sum(axis=0)
    pos_weight = torch.tensor(np.clip((len(tr) - pos) / np.maximum(pos, 1), 1.0, 3.0), dtype=torch.float32)
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
    rng = np.random.default_rng(0)

    def evaluate(idx: np.ndarray, bs: int = 128) -> tuple[np.ndarray, np.ndarray]:
        model.eval()
        preds = []
        with torch.no_grad():
            for s in range(0, len(idx), bs):
                chunk = normalise(np.array(X[idx[s:s + bs]]))
                preds.append(torch.sigmoid(model(torch.from_numpy(chunk))).numpy())
        return np.vstack(preds), Y[idx]

    best = {"auroc": -1.0, "epoch": -1, "state": None}
    t0 = time.time()
    for epoch in range(args.epochs):
        model.train()
        order = rng.permutation(tr)
        ep_loss = 0.0
        for s in range(0, len(order), args.batch):
            idx = order[s:s + args.batch]
            if len(idx) < 2:
                continue
            xb = augment(normalise(np.array(X[idx])), rng)
            yb = Y[idx].astype(np.float32)
            opt.zero_grad()
            out = model(torch.from_numpy(xb))
            loss = loss_fn(out, torch.from_numpy(yb))
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            opt.step()
            sched.step()
            ep_loss += float(loss.item())
        p_va, y_va = evaluate(va)
        va_auc = float(np.nanmean([auroc(y_va[:, j], p_va[:, j]) for j in range(len(CLASSES))]))
        print(f"epoch {epoch + 1:02d} loss {ep_loss / max(1, len(order) / args.batch):.4f} "
              f"val macro AUROC {va_auc:.4f} ({time.time() - t0:.0f}s)", flush=True)
        if va_auc > best["auroc"]:
            best = {"auroc": va_auc, "epoch": epoch + 1, "state": {k: v.clone() for k, v in model.state_dict().items()}}
            # Checkpoint every improvement so an interrupted run is never lost.
            ckpt = Path(args.out) / "ecg_cnn_checkpoint.pt"
            ckpt.parent.mkdir(parents=True, exist_ok=True)
            torch.save({"state_dict": best["state"], "classes": CLASSES,
                        "best_epoch": best["epoch"], "val_macro_auroc": best["auroc"]}, ckpt)
        if args.max_seconds and time.time() - t0 > args.max_seconds:
            print(f"time budget reached after epoch {epoch + 1}; evaluating best weights", flush=True)
            break

    model.load_state_dict(best["state"])
    p_te, y_te = evaluate(te)
    p_va, y_va = evaluate(va)

    # Isotonic calibration per class on the validation fold.
    from sklearn.isotonic import IsotonicRegression

    calibs, p_te_cal, p_va_cal = {}, np.zeros_like(p_te), np.zeros_like(p_va)
    for j in range(len(CLASSES)):
        iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
        iso.fit(p_va[:, j], y_va[:, j])
        calibs[CLASSES[j]] = iso
        p_te_cal[:, j] = iso.predict(p_te[:, j])
        p_va_cal[:, j] = iso.predict(p_va[:, j])

    metrics = {
        "model": "cnn-1d-resnet",
        "parameters": int(n_params),
        "best_epoch": best["epoch"],
        "train_seconds": round(time.time() - t0, 1),
        "folds": {"train": "1-8", "val": "9", "test": "10"},
        "classes": {},
    }
    for j, cls in enumerate(CLASSES):
        metrics["classes"][cls] = {
            "auroc_test": round(auroc(y_te[:, j], p_te_cal[:, j]), 4),
            "auroc_test_uncalibrated": round(auroc(y_te[:, j], p_te[:, j]), 4),
            "auroc_val": round(auroc(y_va[:, j], p_va_cal[:, j]), 4),
            "n_positive_test": int(y_te[:, j].sum()),
        }
    metrics["macro_auroc_test"] = round(float(np.mean([metrics["classes"][c]["auroc_test"] for c in CLASSES])), 4)
    print(json.dumps(metrics, indent=2), flush=True)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    torch.save({"state_dict": model.state_dict(), "classes": CLASSES, "metrics": metrics},
               out / "ecg_cnn.pt")
    np.savez("/tmp/ecg_cnn_test_predictions.npz", y=y_te, p=p_te_cal, classes=np.array(CLASSES))

    # ONNX export (dynamic batch) for the CPU inference path.
    model.eval()
    dummy = torch.zeros(1, 12, 1000)
    torch.onnx.export(
        model, dummy, str(out / "ecg_cnn.onnx"),
        input_names=["waveform"], output_names=["logits"],
        dynamic_axes={"waveform": {0: "batch"}, "logits": {0: "batch"}},
        opset_version=17, do_constant_folding=True,
    )
    (out / "cnn_metrics.json").write_text(json.dumps(metrics, indent=2))
    print("saved", out / "ecg_cnn.onnx", flush=True)


if __name__ == "__main__":
    main()
