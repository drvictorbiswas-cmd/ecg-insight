"""Train + evaluate the PTB-XL superclass models on the official stratified folds.

Protocol (the one PTB-XL recommends):
    fold 1–8  → train
    fold 9    → validation (early stopping / calibration)
    fold 10   → test (never touched during training)

One gradient-boosted tree per superclass on the shared 139-feature vector from
``app.pipeline.features``. Probabilities are isotonically calibrated on fold 9 so
the confidence shown in the UI means something.

Outputs
-------
``backend/app/models/ecg_superclass.joblib``  bundle used by the API
``backend/app/models/model_card.json``        version, metrics, provenance
``ml/results/metrics.json``                   full numbers
``ml/results/auroc_table.md``                 the table copied into docs/validation.md
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sklearn.ensemble import HistGradientBoostingClassifier  # noqa: E402
from sklearn.isotonic import IsotonicRegression  # noqa: E402
from sklearn.metrics import (  # noqa: E402
    average_precision_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)

CLASSES = ["NORM", "MI", "STTC", "CD", "HYP"]


def ece(y_true: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0, 1, bins + 1)
    total = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p >= lo) & (p < hi)
        if m.sum() == 0:
            continue
        total += m.mean() * abs(y_true[m].mean() - p[m].mean())
    return float(total)


def bootstrap_auroc(y: np.ndarray, p: np.ndarray, n: int = 500, seed: int = 7) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(n):
        idx = rng.integers(0, len(y), len(y))
        if y[idx].min() == y[idx].max():
            continue
        vals.append(roc_auc_score(y[idx], p[idx]))
    if not vals:
        return (float("nan"), float("nan"))
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def main() -> None:
    data = np.load(Path("/tmp/ecg_features.npz"), allow_pickle=True)
    X, Y, folds = data["X"], data["Y"], data["folds"]
    tr = folds <= 8
    va = folds == 9
    te = folds == 10
    print(f"train={tr.sum()} val={va.sum()} test={te.sum()} features={X.shape[1]}")

    Xtr, Xva, Xte = X[tr], X[va], X[te]
    models, calibrators = {}, {}
    metrics = {"classes": {}, "protocol": {"train_folds": [1, 8], "val_fold": 9, "test_fold": 10},
               "n_train": int(tr.sum()), "n_val": int(va.sum()), "n_test": int(te.sum()),
               "n_features": int(X.shape[1]), "model": "HistGradientBoosting per superclass + isotonic calibration"}

    for j, cls in enumerate(CLASSES):
        ytr, yva, yte = Y[tr, j], Y[va, j], Y[te, j]
        t0 = time.time()
        clf = HistGradientBoostingClassifier(
            max_iter=360,
            learning_rate=0.06,
            max_leaf_nodes=31,
            min_samples_leaf=40,
            l2_regularization=1.0,
            max_bins=255,
            random_state=42,
            early_stopping=False,
        )
        clf.fit(Xtr, ytr)
        p_va_raw = clf.predict_proba(Xva)[:, 1]
        p_te_raw = clf.predict_proba(Xte)[:, 1]

        iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
        iso.fit(p_va_raw, yva)
        p_va = iso.predict(p_va_raw)
        p_te = iso.predict(p_te_raw)

        row = {
            "n_positive_test": int(yte.sum()),
            "auroc_val": round(float(roc_auc_score(yva, p_va)), 4),
            "auroc_test": round(float(roc_auc_score(yte, p_te)), 4),
            "auroc_test_uncalibrated": round(float(roc_auc_score(yte, p_te_raw)), 4),
            "auprc_test": round(float(average_precision_score(yte, p_te)), 4),
            "f1_test_at_0.5": round(float(f1_score(yte, p_te >= 0.5, zero_division=0)), 4),
            "precision_test_at_0.5": round(float(precision_score(yte, p_te >= 0.5, zero_division=0)), 4),
            "recall_test_at_0.5": round(float(recall_score(yte, p_te >= 0.5, zero_division=0)), 4),
            "brier_test": round(float(brier_score_loss(yte, p_te)), 4),
            "ece_test": round(ece(yte, p_te), 4),
            "train_seconds": round(time.time() - t0, 1),
        }
        row["auroc_test_ci95"] = [round(v, 4) for v in bootstrap_auroc(yte, p_te)]
        metrics["classes"][cls] = row
        print(f"{cls}: AUROC test {row['auroc_test']} (val {row['auroc_val']}), AUPRC {row['auprc_test']}")

        models[cls] = clf
        calibrators[cls] = iso

    macro = float(np.mean([metrics["classes"][c]["auroc_test"] for c in CLASSES]))
    metrics["macro_auroc_test"] = round(macro, 4)
    metrics["macro_auroc_val"] = round(float(np.mean([metrics["classes"][c]["auroc_val"] for c in CLASSES])), 4)

    # ROC points for the validation figure
    roc_payload = {}
    for j, cls in enumerate(CLASSES):
        p_te = calibrators[cls].predict(models[cls].predict_proba(Xte)[:, 1])
        fpr, tpr, _ = roc_curve(Y[te, j], p_te)
        step = max(1, len(fpr) // 120)
        roc_payload[cls] = {
            "fpr": [round(float(v), 4) for v in fpr[::step]],
            "tpr": [round(float(v), 4) for v in tpr[::step]],
        }
    metrics["roc_curves"] = roc_payload

    import joblib

    model_dir = ROOT / "backend" / "app" / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    bundle = {
        "model": models,
        "calibrators": calibrators,
        "classes": CLASSES,
        "meta": {
            "version": "1.0.0",
            "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "dataset": "PTB-XL 1.0.3 (100 Hz, records100)",
            "folds": {"train": "1-8", "val": "9", "test": "10"},
            "n_features": int(X.shape[1]),
            "macro_auroc_test": metrics["macro_auroc_test"],
        },
    }
    joblib.dump(bundle, model_dir / "ecg_superclass.joblib", compress=3)

    card = {
        "name": "ecg-insight-superclass-gbm",
        "version": "1.0.0",
        "trained": True,
        "type": "HistGradientBoosting (one-vs-rest) + isotonic calibration",
        "trained_at": bundle["meta"]["trained_at"],
        "dataset": bundle["meta"]["dataset"],
        "folds": bundle["meta"]["folds"],
        "n_features": int(X.shape[1]),
        "auroc_test": {c: metrics["classes"][c]["auroc_test"] for c in CLASSES},
        "macro_auroc_test": metrics["macro_auroc_test"],
        "intended_use": "Clinical decision support for 12-lead ECG triage. Not a diagnosis.",
        "limitations": [
            "Trained on PTB-XL (single-centre German cohort, 1984–2001); site shift is expected.",
            "100 Hz inputs: fine interval detail below 10 ms is not represented.",
            "Multi-label superclasses; paediatric ECGs and paced rhythms are under-represented.",
        ],
    }
    (model_dir / "model_card.json").write_text(json.dumps(card, indent=2))

    out = ROOT / "ml" / "results"
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2))

    # Per-class test probabilities, reused by the table and by validation scripts.
    p_test = {c: calibrators[c].predict(models[c].predict_proba(Xte)[:, 1]) for c in CLASSES}
    np.savez(Path("/tmp/ecg_test_predictions.npz"),
             y=Y[te], p=np.vstack([p_test[c] for c in CLASSES]).T,
             ids=data["ids"][te], classes=np.array(CLASSES))

    lines = [
        "| Superclass | Test AUROC (95% CI) | Val AUROC | AUPRC | F1 @0.5 | Sens @0.5 | Spec @0.5 | ECE | Positives (test) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for c in CLASSES:
        m = metrics["classes"][c]
        neg = Y[te, CLASSES.index(c)] == 0
        spec = float((p_test[c][neg] < 0.5).mean())
        lines.append(
            f"| {c} | {m['auroc_test']:.3f} ({m['auroc_test_ci95'][0]:.3f}–{m['auroc_test_ci95'][1]:.3f}) | "
            f"{m['auroc_val']:.3f} | {m['auprc_test']:.3f} | {m['f1_test_at_0.5']:.3f} | "
            f"{m['recall_test_at_0.5']:.3f} | {spec:.3f} | {m['ece_test']:.3f} | {m['n_positive_test']} |"
        )
    lines.append(
        f"| **Macro** | **{metrics['macro_auroc_test']:.3f}** | **{metrics['macro_auroc_val']:.3f}** | | | | | | |"
    )
    (out / "auroc_table.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print("saved", model_dir / "ecg_superclass.joblib")


if __name__ == "__main__":
    main()
