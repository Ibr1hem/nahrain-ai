"""Evaluate trained regressors + classifier on each held-out scenario group.

Reports a rich set of metrics per group (balanced accuracy, weighted+macro F1,
per-class precision/recall, class distribution) so that imbalanced groups
like `low_dam_storage` and the stress-test buckets can be interpreted without
misreading raw accuracy. Also keeps the `classify_risk()` baseline side-by-
side, so it stays obvious whether the ML model is doing more than mimicking
the legacy rule.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_recall_fscore_support,
    r2_score,
)

from ml.dataset import build as build_dataset
from ml.pipeline import (
    CLASSIFICATION_TARGET,
    CLASS_LABELS,
    REGRESSION_TARGETS,
    drop_leaky_features,
    encode_labels,
    engineer_features,
)

MODELS_DIR = Path(__file__).parent / "trained_models"
REPORT_PATH = MODELS_DIR / "holdout_report.json"


def _load(name: str):
    path = MODELS_DIR / name
    if not path.exists():
        raise FileNotFoundError(
            f"{path} missing. Run train_regression.py and train_classification.py first."
        )
    return joblib.load(path)


def _class_distribution(labels: list[str]) -> dict[str, int]:
    counts = Counter(labels)
    return {label: int(counts.get(label, 0)) for label in CLASS_LABELS}


def _classification_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    label_idx = list(range(len(CLASS_LABELS)))
    p, r, f, sup = precision_recall_fscore_support(
        y_true, y_pred, labels=label_idx, zero_division=0
    )
    per_class = {
        CLASS_LABELS[i]: {
            "precision": float(p[i]),
            "recall": float(r[i]),
            "f1": float(f[i]),
            "support": int(sup[i]),
        }
        for i in label_idx
    }
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "f1_macro": float(f1_score(y_true, y_pred, average="macro", zero_division=0)),
        "f1_weighted": float(f1_score(y_true, y_pred, average="weighted", zero_division=0)),
        "per_class": per_class,
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=label_idx).tolist(),
        "confusion_matrix_labels": list(CLASS_LABELS),
        "classification_report": classification_report(
            y_true,
            y_pred,
            labels=label_idx,
            target_names=list(CLASS_LABELS),
            output_dict=True,
            zero_division=0,
        ),
    }


def main() -> None:
    _train_df, holdouts = build_dataset()

    classifier = _load("risk_classifier.pkl")
    regressors = {t: _load(f"regressor_{t}.pkl") for t in REGRESSION_TARGETS}

    report: dict[str, dict] = {}
    print("\n========= SCENARIO HOLDOUT EVALUATION =========")
    for group, df in holdouts.items():
        print(f"\n--- {group} (n={len(df)}) ---")
        X = engineer_features(df.to_dict(orient="records"))

        # class distribution -------------------------------------------
        dist = _class_distribution(df[CLASSIFICATION_TARGET].tolist())
        print(f"  class dist: {dist}")

        # classification ----------------------------------------------
        y = encode_labels(df[CLASSIFICATION_TARGET])
        pred = classifier.predict(X)
        clf = _classification_metrics(y, pred)

        baseline_idx = {l: i for i, l in enumerate(CLASS_LABELS)}
        baseline_enc = np.array([baseline_idx[v] for v in df["baseline_classify_risk"]])
        baseline_metrics = {
            "accuracy": float(accuracy_score(y, baseline_enc)),
            "balanced_accuracy": float(balanced_accuracy_score(y, baseline_enc)),
            "f1_macro": float(f1_score(y, baseline_enc, average="macro", zero_division=0)),
        }
        print(
            f"  classifier  acc={clf['accuracy']:.4f}  bal_acc={clf['balanced_accuracy']:.4f}"
            f"  f1m={clf['f1_macro']:.4f}  f1w={clf['f1_weighted']:.4f}"
            f"  baseline_acc={baseline_metrics['accuracy']:.4f}"
        )
        for lab, m in clf["per_class"].items():
            print(f"    {lab:8s}  P={m['precision']:.3f}  R={m['recall']:.3f}  F1={m['f1']:.3f}  n={m['support']}")

        # regression --------------------------------------------------
        reg_scores: dict[str, dict[str, float]] = {}
        for target, reg in regressors.items():
            yh = df[target].to_numpy(dtype=float)
            yp = reg.predict(drop_leaky_features(X, target))
            reg_scores[target] = {
                "mae": float(mean_absolute_error(yh, yp)),
                "rmse": float(np.sqrt(mean_squared_error(yh, yp))),
                "r2": float(r2_score(yh, yp)),
            }
            print(
                f"  {target:25s} MAE={reg_scores[target]['mae']:.3f}"
                f"  RMSE={reg_scores[target]['rmse']:.3f}"
                f"  R2={reg_scores[target]['r2']:.3f}"
            )

        report[group] = {
            "n": int(len(df)),
            "class_distribution": dist,
            "classifier": clf,
            "baseline_classify_risk": baseline_metrics,
            "regressors": reg_scores,
        }

    REPORT_PATH.write_text(json.dumps(report, indent=2))
    print(f"\nSaved holdout report → {REPORT_PATH}")


if __name__ == "__main__":
    main()
