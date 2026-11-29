"""Export the trained CNN checkpoint to ONNX and write its metrics card.

Training (ml/train_cnn.py) checkpoints the best validation epoch to
`ecg_cnn_checkpoint.pt`; this script reloads it, evaluates fold 10 once, fits the
per-class isotonic calibration on fold 9, and writes:

  backend/app/models/ecg_cnn.onnx    CPU inference graph (dynamic batch)
  backend/app/models/cnn_metrics.json
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ml"))
sys.path.insert(0, str(ROOT / "backend"))

from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import roc_auc_score

from train_cnn import CLASSES, ECGNet, normalise  # noqa: E402

OUT = ROOT / "backend" / "app" / "models"
SIGNALS = "/tmp/ecg_signals"


def main() -> None:
    ckpt_path = OUT / "ecg_cnn_checkpoint.pt"
    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    model = ECGNet()
    model.load_state_dict(ckpt["state_dict"])
    model.eval()
    print(f"loaded epoch {ckpt.get('best_epoch')} val_macro={ckpt.get('val_macro_auroc'):.4f}", flush=True)

    X = np.load(SIGNALS + ".npy", mmap_mode="r")
    lab = np.load(SIGNALS + "_labels.npz")
    Y, folds = lab["Y"], lab["folds"]
    va, te = np.flatnonzero(folds == 9), np.flatnonzero(folds == 10)

    def predict(idx: np.ndarray, bs: int = 128) -> np.ndarray:
        out = []
        with torch.no_grad():
            for s in range(0, len(idx), bs):
                chunk = normalise(np.array(X[idx[s:s + bs]]))
                out.append(torch.sigmoid(model(torch.from_numpy(chunk))).numpy())
        return np.vstack(out)

    t0 = time.time()
    p_va, p_te = predict(va), predict(te)
    y_va, y_te = Y[va], Y[te]

    metrics: dict = {
        "model": "cnn-1d-resnet",
        "version": "1.0.0",
        "parameters": int(sum(p.numel() for p in model.parameters())),
        "best_epoch": int(ckpt.get("best_epoch", -1)),
        "dataset": "PTB-XL 1.0.3 (100 Hz records100), raw 12-lead waveform",
        "folds": {"train": "1-8", "val": "9", "test": "10"},
        "classes": {},
    }
    p_te_cal = np.zeros_like(p_te)
    calibrators = {}
    for j, cls in enumerate(CLASSES):
        iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
        iso.fit(p_va[:, j], y_va[:, j])
        calibrators[cls] = iso
        p_te_cal[:, j] = iso.predict(p_te[:, j])
        metrics["classes"][cls] = {
            "auroc_test": round(float(roc_auc_score(y_te[:, j], p_te_cal[:, j])), 4),
            "auroc_test_uncalibrated": round(float(roc_auc_score(y_te[:, j], p_te[:, j])), 4),
            "n_positive_test": int(y_te[:, j].sum()),
        }
    metrics["macro_auroc_test"] = round(float(np.mean([metrics["classes"][c]["auroc_test"] for c in CLASSES])), 4)
    metrics["eval_seconds"] = round(time.time() - t0, 1)

    import joblib

    joblib.dump({"calibrators": calibrators, "classes": CLASSES},
                OUT / "ecg_cnn_calibrators.joblib")
    np.savez("/tmp/ecg_cnn_test_predictions.npz", y=y_te, p=p_te_cal, classes=np.array(CLASSES))
    (OUT / "cnn_metrics.json").write_text(json.dumps(metrics, indent=2))

    dummy = torch.zeros(1, 12, 1000)
    torch.onnx.export(
        model, dummy, str(OUT / "ecg_cnn.onnx"),
        input_names=["waveform"], output_names=["logits"],
        dynamic_axes={"waveform": {0: "batch"}, "logits": {0: "batch"}},
        opset_version=17, do_constant_folding=True,
    )
    print(json.dumps(metrics, indent=2), flush=True)
    import onnxruntime as ort

    sess = ort.InferenceSession(str(OUT / "ecg_cnn.onnx"), providers=["CPUExecutionProvider"])
    probe = normalise(np.array(X[te[:4]]))
    logits = sess.run(None, {"waveform": probe})[0]
    probs = 1 / (1 + np.exp(-logits))
    with torch.no_grad():
        torch_probs = torch.sigmoid(model(torch.from_numpy(probe))).numpy()
    print("onnx vs torch max abs diff:", float(np.abs(probs - torch_probs).max()), flush=True)
    print("wrote", OUT / "ecg_cnn.onnx", flush=True)


if __name__ == "__main__":
    main()
