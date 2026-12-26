"""Water-quality impact model.

Two regressors (predicted_wqi_30d and water_quality_stress_index — the latter
is already produced by simulate_scenario, this is a faster predictor for it)
and one classifier (salinity_risk_level). Inputs deliberately emphasize
flow, salinity, upstream cuts, temperature and southern-vulnerability so the
model picks up on south-of-Iraq salinity dynamics.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.model_selection import train_test_split

from ml.dataset import build as build_dataset
from ml.eval_utils import (
    classification_scores,
    kfold_classification_cv,
    kfold_regression_cv,
    merge_metrics,
    overfit_underfit_flags,
    regression_scores,
)
from ml.pipeline import (
    GROUND_TRUTH_SOURCE,
    MODEL_VERSION,
    SCENARIO_SCOPE,
    TRAINING_DATA_TYPE,
    VALIDATION_METHOD,
    engineer_features,
)
from ml.targets import SALINITY_RISK_LABELS, attach_quality_targets, encode_categorical

MODELS_DIR = Path(__file__).parent / "trained_models"
METRICS_PATH = MODELS_DIR / "metrics.json"
MODEL_NAME = "nahrain_water_quality_impact"

_QUALITY_FEATURE_COLS = (
    "season",
    "rainfall_mm",
    "temperature_c",
    "tigris_flow_m3s",
    "euphrates_flow_m3s",
    "upstream_reduction_turkey_pct",
    "upstream_reduction_iran_pct",
    "salinity_pressure",
    "water_quality_index",
    "external_dependency_score",
    "region_upstream",
    "region_midstream",
    "region_downstream",
    "region_delta",
    "season_1",
    "season_2",
    "season_3",
    "season_4",
    "upstream_total_cut_pct",
    "tigris_flow_norm",
    "euphrates_flow_norm",
    "salinity_norm" if False else "rainfall_per_season_demand",  # placeholder
)


def _select_quality_features(X: pd.DataFrame) -> pd.DataFrame:
    cols = [c for c in _QUALITY_FEATURE_COLS if c in X.columns]
    return X[cols]


def _regressor() -> xgb.XGBRegressor:
    return xgb.XGBRegressor(
        objective="reg:squarederror",
        n_estimators=600,
        max_depth=4,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_alpha=0.4,
        reg_lambda=1.5,
        min_child_weight=3,
        tree_method="hist",
        eval_metric="rmse",
        early_stopping_rounds=30,
        random_state=42,
    )


def _classifier() -> xgb.XGBClassifier:
    return xgb.XGBClassifier(
        objective="multi:softprob",
        num_class=len(SALINITY_RISK_LABELS),
        n_estimators=500,
        max_depth=4,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_alpha=0.4,
        reg_lambda=1.5,
        min_child_weight=3,
        tree_method="hist",
        eval_metric="mlogloss",
        early_stopping_rounds=30,
        random_state=42,
    )


def _holdout_reg(model, holdouts, target):
    out = {}
    for name, df in holdouts.items():
        df = attach_quality_targets(df)
        X = _select_quality_features(engineer_features(df.to_dict(orient="records")))
        y = df[target].to_numpy(dtype=float)
        out[name] = regression_scores(y, model.predict(X))
    return out


def _holdout_clf(model, holdouts):
    out = {}
    for name, df in holdouts.items():
        df = attach_quality_targets(df)
        X = _select_quality_features(engineer_features(df.to_dict(orient="records")))
        y = encode_categorical(df["salinity_risk_level"], SALINITY_RISK_LABELS)
        pred = model.predict(X)
        rep = classification_scores(y, pred, list(SALINITY_RISK_LABELS))
        rep["class_distribution"] = {
            label: int((df["salinity_risk_level"] == label).sum())
            for label in SALINITY_RISK_LABELS
        }
        out[name] = rep
    return out


def main() -> None:
    MODELS_DIR.mkdir(exist_ok=True, parents=True)
    train_df, holdouts = build_dataset()
    train_df = attach_quality_targets(train_df)

    X = _select_quality_features(engineer_features(train_df.to_dict(orient="records")))
    feature_names = list(X.columns)
    print(f"Training samples: {len(X)}  features: {feature_names}")

    idx_pool, idx_test = train_test_split(np.arange(len(X)), test_size=0.20, random_state=42)
    idx_train, idx_val = train_test_split(idx_pool, test_size=0.25, random_state=42)

    summary: dict = {
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "training_data_type": TRAINING_DATA_TYPE,
        "ground_truth_source": GROUND_TRUTH_SOURCE,
        "validated_on_real_world_data": False,
        "validation_method": VALIDATION_METHOD,
        "scenario_scope": SCENARIO_SCOPE,
        "intended_use": (
            "Predict water-quality index 30 days ahead, the water-quality "
            "stress index used by the digital twin, and a categorical "
            "salinity-risk tier. Surfaces southern-Iraq salinity dynamics in "
            "particular for what-if exploration."
        ),
        "limitations": [
            "Quality projection is a 1st-order decay-and-recovery model; it "
            "ignores point-source pollution events and reservoir mixing.",
            "Targets come from physics extensions, not measured Iraqi WQI data.",
            "Salinity tier thresholds are global; local norms may differ.",
        ],
        "trained_on": datetime.now().isoformat(timespec="seconds"),
        "training_samples": int(len(train_df)),
        "features_used": feature_names,
        "regressors": {},
    }

    for target in ("predicted_wqi_30d", "water_quality_stress_index"):
        print(f"\n=== regressor: {target} ===")
        y = train_df[target].to_numpy(dtype=float)
        Xtr, Xva, Xte = X.iloc[idx_train], X.iloc[idx_val], X.iloc[idx_test]
        ytr, yva, yte = y[idx_train], y[idx_val], y[idx_test]
        model = _regressor()
        model.fit(Xtr, ytr, eval_set=[(Xva, yva)], verbose=False)

        train_m = regression_scores(ytr, model.predict(Xtr))
        val_m = regression_scores(yva, model.predict(Xva))
        test_m = regression_scores(yte, model.predict(Xte))
        cv = kfold_regression_cv(X, y, _regressor)
        flags = overfit_underfit_flags(train_m, test_m, metric_key="rmse", lower_is_better=True, r2_for_underfit=test_m["r2"])
        print(f"  train RMSE={train_m['rmse']:.3f}  test RMSE={test_m['rmse']:.3f}  CV={cv['cv_rmse_mean']:.3f}")
        print(f"  flags: {flags}")

        holdout_scores = _holdout_reg(model, holdouts, target)
        for g, s in holdout_scores.items():
            print(f"    {g:38s} MAE={s['mae']:.3f}  RMSE={s['rmse']:.3f}  R2={s['r2']:.3f}")

        importances = sorted(zip(feature_names, model.feature_importances_), key=lambda x: x[1], reverse=True)
        top = [{"feature": f, "importance": float(i)} for f, i in importances[:8]]
        joblib.dump(model, MODELS_DIR / f"quality_regressor_{target}.pkl")
        summary["regressors"][target] = {
            "train": train_m, "val": val_m, "test": test_m,
            "cross_validation": cv,
            "scenario_holdouts": holdout_scores,
            "overfit_underfit_flags": flags,
            "top_features": top,
        }

    # salinity classifier ------------------------------------------------
    print("\n=== classifier: salinity_risk_level ===")
    y = encode_categorical(train_df["salinity_risk_level"], SALINITY_RISK_LABELS)
    counts = pd.Series(y).value_counts()
    print(f"  class dist: {pd.Series(y).map(dict(enumerate(SALINITY_RISK_LABELS))).value_counts().to_dict()}")
    stratify = y if counts.min() >= 5 else None
    Xtr_all, Xte_c, ytr_all, yte_c = train_test_split(X, y, test_size=0.20, random_state=42, stratify=stratify)
    strat2 = ytr_all if stratify is not None else None
    Xtr_c, Xva_c, ytr_c, yva_c = train_test_split(Xtr_all, ytr_all, test_size=0.25, random_state=42, stratify=strat2)
    clf = _classifier()
    clf.fit(Xtr_c, ytr_c, eval_set=[(Xva_c, yva_c)], verbose=False)

    train_rep = classification_scores(ytr_c, clf.predict(Xtr_c), list(SALINITY_RISK_LABELS))
    val_rep = classification_scores(yva_c, clf.predict(Xva_c), list(SALINITY_RISK_LABELS))
    test_rep = classification_scores(yte_c, clf.predict(Xte_c), list(SALINITY_RISK_LABELS))
    cv = kfold_classification_cv(X, y, _classifier)
    flags = overfit_underfit_flags(train_rep, test_rep, metric_key="accuracy", lower_is_better=False)
    print(f"  train acc={train_rep['accuracy']:.4f}  test acc={test_rep['accuracy']:.4f}  CV acc={cv['cv_accuracy_mean']:.4f}")
    print(f"  flags: {flags}")

    holdout_clf_scores = _holdout_clf(clf, holdouts)
    for g, rep in holdout_clf_scores.items():
        print(f"    {g:38s} acc={rep['accuracy']:.4f}  bal_acc={rep['balanced_accuracy']:.4f}  f1m={rep['f1_macro']:.4f}")

    importances = sorted(zip(feature_names, clf.feature_importances_), key=lambda x: x[1], reverse=True)
    top = [{"feature": f, "importance": float(i)} for f, i in importances[:8]]
    joblib.dump(clf, MODELS_DIR / "quality_salinity_classifier.pkl")

    summary["salinity_classifier"] = {
        "labels": list(SALINITY_RISK_LABELS),
        "train": train_rep, "val": val_rep, "test": test_rep,
        "cross_validation": cv,
        "scenario_holdouts": holdout_clf_scores,
        "overfit_underfit_flags": flags,
        "top_features": top,
    }
    merge_metrics(METRICS_PATH, {"water_quality_impact": summary})
    print(f"\nSaved quality models → {MODELS_DIR}")


if __name__ == "__main__":
    main()
