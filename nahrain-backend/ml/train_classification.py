"""Train the XGBoost risk classifier for the digital twin.

Labels are derived from `simulate_scenario`'s composite criticality_score
(NOT from `classify_risk` directly); the latter is loaded only to produce a
side-by-side baseline accuracy. The classifier is fed scenario inputs +
engineered features — none of the live simulation outputs are leaked in.
"""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)
from sklearn.model_selection import StratifiedKFold, train_test_split
import xgboost as xgb

from ml.dataset import build as build_dataset
from ml.pipeline import (
    CLASSIFICATION_TARGET,
    CLASS_LABELS,
    GROUND_TRUTH_SOURCE,
    MODEL_VERSION,
    SCENARIO_SCOPE,
    TRAINING_DATA_TYPE,
    VALIDATION_METHOD,
    encode_labels,
    engineer_features,
)

MODELS_DIR = Path(__file__).parent / "trained_models"
METRICS_PATH = MODELS_DIR / "metrics.json"


def _classifier() -> xgb.XGBClassifier:
    return xgb.XGBClassifier(
        objective="multi:softprob",
        num_class=len(CLASS_LABELS),
        n_estimators=700,
        max_depth=4,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_alpha=0.5,
        reg_lambda=1.5,
        min_child_weight=3,
        tree_method="hist",
        eval_metric="mlogloss",
        early_stopping_rounds=30,
        random_state=42,
    )


def _full_report(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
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


def _reliability_curve(
    proba: np.ndarray, y_true: np.ndarray, n_bins: int = 10
) -> tuple[dict, float]:
    """Top-class reliability diagram + expected calibration error (ECE).

    For multi-class, we use the predicted-class confidence: the probability
    the model assigned to its own argmax. Each bin reports avg confidence
    vs empirical accuracy, and ECE is the support-weighted absolute gap.
    """
    confidence = proba.max(axis=1)
    predicted = proba.argmax(axis=1)
    correct = (predicted == y_true).astype(float)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    bins = []
    ece = 0.0
    n = len(confidence)
    for i in range(n_bins):
        lo, hi = edges[i], edges[i + 1]
        mask = (confidence > lo) & (confidence <= hi) if i > 0 else (confidence >= lo) & (confidence <= hi)
        support = int(mask.sum())
        if support == 0:
            bins.append({
                "bin_lower": float(lo), "bin_upper": float(hi),
                "support": 0, "avg_confidence": None, "empirical_accuracy": None,
            })
            continue
        avg_conf = float(confidence[mask].mean())
        emp_acc = float(correct[mask].mean())
        bins.append({
            "bin_lower": float(lo), "bin_upper": float(hi),
            "support": support,
            "avg_confidence": avg_conf,
            "empirical_accuracy": emp_acc,
        })
        ece += (support / n) * abs(avg_conf - emp_acc)
    return {"bins": bins, "n_bins": n_bins}, float(ece)


def _cross_validate(X: pd.DataFrame, y: np.ndarray) -> dict:
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    accs: list[float] = []
    f1s: list[float] = []
    for fold_idx, (tr, va) in enumerate(skf.split(X, y)):
        Xtr, Xva = X.iloc[tr], X.iloc[va]
        ytr, yva = y[tr], y[va]
        Xtr_in, Xtr_es, ytr_in, ytr_es = train_test_split(
            Xtr, ytr, test_size=0.15, random_state=fold_idx, stratify=ytr
        )
        m = _classifier()
        m.fit(Xtr_in, ytr_in, eval_set=[(Xtr_es, ytr_es)], verbose=False)
        pred = m.predict(Xva)
        accs.append(float(accuracy_score(yva, pred)))
        f1s.append(float(f1_score(yva, pred, average="macro")))
    return {
        "cv_accuracy_mean": float(np.mean(accs)),
        "cv_accuracy_std": float(np.std(accs)),
        "cv_f1_macro_mean": float(np.mean(f1s)),
        "cv_f1_macro_std": float(np.std(f1s)),
    }


def _holdout_report(model: xgb.XGBClassifier, holdouts: dict[str, pd.DataFrame]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for name, df in holdouts.items():
        Xh = engineer_features(df.to_dict(orient="records"))
        yh = encode_labels(df[CLASSIFICATION_TARGET])
        pred = model.predict(Xh)
        rep = _full_report(yh, pred)

        baseline_pred_strs = df["baseline_classify_risk"].tolist()
        baseline_idx = {l: i for i, l in enumerate(CLASS_LABELS)}
        baseline_enc = np.array([baseline_idx[v] for v in baseline_pred_strs])
        rep["baseline_classify_risk_accuracy"] = float(accuracy_score(yh, baseline_enc))
        rep["baseline_classify_risk_balanced_accuracy"] = float(
            balanced_accuracy_score(yh, baseline_enc)
        )
        rep["class_distribution"] = {
            label: int((df[CLASSIFICATION_TARGET] == label).sum()) for label in CLASS_LABELS
        }
        out[name] = rep
    return out


def main() -> None:
    MODELS_DIR.mkdir(exist_ok=True, parents=True)
    train_df, holdouts = build_dataset()

    X_all = engineer_features(train_df.to_dict(orient="records"))
    y_all = encode_labels(train_df[CLASSIFICATION_TARGET])
    feature_names = list(X_all.columns)
    print(f"Training samples: {len(X_all)}; class dist={pd.Series(y_all).map(dict(enumerate(CLASS_LABELS))).value_counts().to_dict()}")

    X_pool, X_test, y_pool, y_test, idx_pool, idx_test = train_test_split(
        X_all, y_all, np.arange(len(X_all)), test_size=0.20, random_state=42, stratify=y_all
    )
    # Carve out a calibration set from the pool BEFORE the early-stopping
    # split. The calibrator must not see data the base classifier was
    # optimized on, or its reliability estimates will be optimistic.
    X_fit, X_calib, y_fit, y_calib = train_test_split(
        X_pool, y_pool, test_size=0.15, random_state=43, stratify=y_pool
    )
    X_train, X_val, y_train, y_val = train_test_split(
        X_fit, y_fit, test_size=0.25, random_state=42, stratify=y_fit
    )

    model = _classifier()
    model.fit(X_train, y_train, eval_set=[(X_val, y_val)], verbose=False)

    train_pred = model.predict(X_train)
    val_pred = model.predict(X_val)
    test_pred = model.predict(X_test)
    print(f"train acc={accuracy_score(y_train, train_pred):.4f}")
    print(f"val   acc={accuracy_score(y_val, val_pred):.4f}")
    print(f"test  acc={accuracy_score(y_test, test_pred):.4f}")

    cv = _cross_validate(X_all, y_all)
    print(f"CV    acc={cv['cv_accuracy_mean']:.4f} ± {cv['cv_accuracy_std']:.4f}  f1m={cv['cv_f1_macro_mean']:.4f}")

    # --- calibration ----------------------------------------------------
    proba_test_raw = model.predict_proba(X_test)
    reliability_raw, ece_raw = _reliability_curve(proba_test_raw, y_test)

    calibrator = CalibratedClassifierCV(model, method="isotonic", cv="prefit")
    calibrator.fit(X_calib, y_calib)
    proba_test_cal = calibrator.predict_proba(X_test)
    reliability_cal, ece_cal = _reliability_curve(proba_test_cal, y_test)
    print(f"Calibration ECE   raw={ece_raw:.4f}  isotonic={ece_cal:.4f}")

    holdout_metrics = _holdout_report(model, holdouts)
    print("\nHoldout performance by scenario type:")
    for name, rep in holdout_metrics.items():
        print(
            f"  {name:20s} acc={rep['accuracy']:.4f}  f1m={rep['f1_macro']:.4f}"
            f"  baseline_acc={rep['baseline_classify_risk_accuracy']:.4f}"
        )

    importances = sorted(
        zip(feature_names, model.feature_importances_), key=lambda x: x[1], reverse=True
    )
    top_features = [{"feature": f, "importance": float(i)} for f, i in importances[:15]]
    print("\nTop features:")
    for f, i in importances[:8]:
        print(f"  {f:35s} {i:.4f}")

    joblib.dump(model, MODELS_DIR / "risk_classifier.pkl")
    joblib.dump(calibrator, MODELS_DIR / "risk_classifier_calibrator.pkl")
    joblib.dump(feature_names, MODELS_DIR / "classifier_feature_names.pkl")

    summary = {
        "model_family": "XGBoostClassifier",
        "model_version": MODEL_VERSION,
        "training_data_type": TRAINING_DATA_TYPE,
        "ground_truth_source": GROUND_TRUTH_SOURCE,
        "scenario_scope": SCENARIO_SCOPE,
        "validation_method": VALIDATION_METHOD,
        "label_derivation": "composite criticality_score thresholds (NOT classify_risk)",
        "trained_on": pd.Timestamp.now().isoformat(),
        "training_samples": int(len(train_df)),
        "class_labels": list(CLASS_LABELS),
        "synthetic_digital_twin_validation": {
            "train": _full_report(y_train, train_pred),
            "validation": _full_report(y_val, val_pred),
            "test": _full_report(y_test, test_pred),
        },
        "cross_validation": cv,
        "scenario_holdouts": holdout_metrics,
        "top_features": top_features,
        "best_iteration": int(getattr(model, "best_iteration", model.n_estimators)),
        "calibration": {
            "method": "isotonic",
            "calibration_set_size": int(len(X_calib)),
            "expected_calibration_error_raw": ece_raw,
            "expected_calibration_error_calibrated": ece_cal,
            "reliability_curve_raw": reliability_raw,
            "reliability_curve_calibrated": reliability_cal,
        },
    }
    _merge_metrics({"risk_classifier": summary})
    print(f"\nSaved classifier and metrics to {MODELS_DIR}")


def _merge_metrics(new: dict) -> None:
    existing: dict = {}
    if METRICS_PATH.exists():
        try:
            existing = json.loads(METRICS_PATH.read_text())
        except json.JSONDecodeError:
            existing = {}
    existing.update(new)
    METRICS_PATH.write_text(json.dumps(existing, indent=2))


if __name__ == "__main__":
    main()
