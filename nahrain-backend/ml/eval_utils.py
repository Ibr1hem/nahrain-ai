"""Shared metric helpers for the secondary ML training scripts.

Centralizes the train/val/test report block, k-fold CV, and per-archetype
holdout scoring so each new model file stays small and consistent.
"""
from __future__ import annotations

from typing import Callable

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
from sklearn.model_selection import KFold, StratifiedKFold, train_test_split


def regression_scores(y_true, y_pred) -> dict[str, float]:
    return {
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "r2": float(r2_score(y_true, y_pred)),
    }


def classification_scores(y_true, y_pred, labels: list[str]) -> dict:
    label_idx = list(range(len(labels)))
    p, r, f, sup = precision_recall_fscore_support(
        y_true, y_pred, labels=label_idx, zero_division=0
    )
    per_class = {
        labels[i]: {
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
        "confusion_matrix_labels": list(labels),
        "classification_report": classification_report(
            y_true,
            y_pred,
            labels=label_idx,
            target_names=list(labels),
            output_dict=True,
            zero_division=0,
        ),
    }


def kfold_regression_cv(
    X: pd.DataFrame, y: np.ndarray, build_model: Callable, n_splits: int = 5
) -> dict[str, float]:
    kf = KFold(n_splits=n_splits, shuffle=True, random_state=42)
    rmses: list[float] = []
    maes: list[float] = []
    for fold_idx, (tr, va) in enumerate(kf.split(X)):
        Xtr, Xva = X.iloc[tr], X.iloc[va]
        ytr, yva = y[tr], y[va]
        Xtr_in, Xtr_es, ytr_in, ytr_es = train_test_split(
            Xtr, ytr, test_size=0.15, random_state=fold_idx
        )
        m = build_model()
        m.fit(Xtr_in, ytr_in, eval_set=[(Xtr_es, ytr_es)], verbose=False)
        pred = m.predict(Xva)
        rmses.append(float(np.sqrt(mean_squared_error(yva, pred))))
        maes.append(float(mean_absolute_error(yva, pred)))
    return {
        "cv_rmse_mean": float(np.mean(rmses)),
        "cv_rmse_std": float(np.std(rmses)),
        "cv_mae_mean": float(np.mean(maes)),
        "cv_mae_std": float(np.std(maes)),
    }


def kfold_classification_cv(
    X: pd.DataFrame, y: np.ndarray, build_model: Callable, n_splits: int = 5
) -> dict[str, float]:
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
    accs: list[float] = []
    f1s: list[float] = []
    bals: list[float] = []
    for fold_idx, (tr, va) in enumerate(skf.split(X, y)):
        Xtr, Xva = X.iloc[tr], X.iloc[va]
        ytr, yva = y[tr], y[va]
        Xtr_in, Xtr_es, ytr_in, ytr_es = train_test_split(
            Xtr, ytr, test_size=0.15, random_state=fold_idx, stratify=ytr
        )
        m = build_model()
        m.fit(Xtr_in, ytr_in, eval_set=[(Xtr_es, ytr_es)], verbose=False)
        pred = m.predict(Xva)
        accs.append(float(accuracy_score(yva, pred)))
        f1s.append(float(f1_score(yva, pred, average="macro", zero_division=0)))
        bals.append(float(balanced_accuracy_score(yva, pred)))
    return {
        "cv_accuracy_mean": float(np.mean(accs)),
        "cv_accuracy_std": float(np.std(accs)),
        "cv_balanced_accuracy_mean": float(np.mean(bals)),
        "cv_f1_macro_mean": float(np.mean(f1s)),
        "cv_f1_macro_std": float(np.std(f1s)),
    }


def overfit_underfit_flags(
    train: dict[str, float],
    test: dict[str, float],
    *,
    metric_key: str,
    lower_is_better: bool,
    r2_for_underfit: float | None = None,
) -> dict[str, bool]:
    """Heuristic flags for over/underfitting based on train-vs-test gap.

    For unnormalized regression metrics (e.g. RMSE in MCM) the absolute scale
    is meaningless — we compare *relative* gap (gap / max(test, eps)). Caller
    may pass `r2_for_underfit` (the test-set R²) to use that as a more
    meaningful underfit signal when R² is available.
    """
    t, te = train[metric_key], test[metric_key]
    if lower_is_better:
        gap = te - t
        rel_gap = gap / max(abs(te), 1e-6)
        overfit = rel_gap > 0.35  # test ≥ 35% worse than train
        if r2_for_underfit is not None:
            underfit = r2_for_underfit < 0.70
        else:
            underfit = False
    else:
        gap = t - te
        overfit = gap > 0.05
        underfit = t < 0.85 and te < 0.85
    return {
        "overfit": bool(overfit),
        "underfit": bool(underfit),
        "train_test_gap": float(gap),
    }


def merge_metrics(path, new: dict) -> None:
    import json
    existing: dict = {}
    if path.exists():
        try:
            existing = json.loads(path.read_text())
        except json.JSONDecodeError:
            existing = {}
    existing.update(new)
    path.write_text(json.dumps(existing, indent=2))
