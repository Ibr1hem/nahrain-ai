"""Demand forecasting model — predicts demand_mcm 30d and 90d ahead.

Two regressors (XGBoostRegressor) for the projected demand volumes and one
classifier for `demand_pressure_level_30d` (low / medium / high / critical).
All targets are derived from the deterministic projector functions in
`services.water_balance` and never come from real-world demand data.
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
from ml.targets import DEMAND_PRESSURE_LABELS, attach_demand_targets, encode_categorical

MODELS_DIR = Path(__file__).parent / "trained_models"
METRICS_PATH = MODELS_DIR / "metrics.json"

MODEL_NAME = "nahrain_demand_forecaster"

# Demand-focused subset of the engineered feature matrix. We restrict to the
# variables the user listed for this model — governorate dynamics, season,
# weather, and pressure signals — so the model can't lean on river flow or
# upstream cuts to "cheat" the projection.
_DEMAND_FEATURE_COLS = (
    "season",
    "rainfall_mm",
    "temperature_c",
    "population_pressure",
    "agriculture_pressure",
    "demand_mcm",
    "region_upstream",
    "region_midstream",
    "region_downstream",
    "region_delta",
    "season_1",
    "season_2",
    "season_3",
    "season_4",
    "pressure_load",
    "rainfall_per_season_demand",
)


def _select_demand_features(X: pd.DataFrame) -> pd.DataFrame:
    cols = [c for c in _DEMAND_FEATURE_COLS if c in X.columns]
    return X[cols]


def _regressor() -> xgb.XGBRegressor:
    return xgb.XGBRegressor(
        objective="reg:squarederror",
        n_estimators=500,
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
        num_class=len(DEMAND_PRESSURE_LABELS),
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


def _holdout_regression(
    model: xgb.XGBRegressor, holdouts: dict[str, pd.DataFrame], target: str
) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for name, df in holdouts.items():
        df = attach_demand_targets(df)
        X = _select_demand_features(engineer_features(df.to_dict(orient="records")))
        y = df[target].to_numpy(dtype=float)
        out[name] = regression_scores(y, model.predict(X))
    return out


def _holdout_classification(
    model: xgb.XGBClassifier, holdouts: dict[str, pd.DataFrame]
) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for name, df in holdouts.items():
        df = attach_demand_targets(df)
        X = _select_demand_features(engineer_features(df.to_dict(orient="records")))
        y = encode_categorical(df["demand_pressure_level_30d"], DEMAND_PRESSURE_LABELS)
        pred = model.predict(X)
        rep = classification_scores(y, pred, list(DEMAND_PRESSURE_LABELS))
        rep["class_distribution"] = {
            label: int((df["demand_pressure_level_30d"] == label).sum())
            for label in DEMAND_PRESSURE_LABELS
        }
        out[name] = rep
    return out


def main() -> None:
    MODELS_DIR.mkdir(exist_ok=True, parents=True)
    train_df, holdouts = build_dataset()
    train_df = attach_demand_targets(train_df)

    X = _select_demand_features(engineer_features(train_df.to_dict(orient="records")))
    feature_names = list(X.columns)
    print(f"Training samples: {len(X)}  features: {feature_names}")

    idx_all = np.arange(len(X))
    idx_pool, idx_test = train_test_split(idx_all, test_size=0.20, random_state=42)
    idx_train, idx_val = train_test_split(idx_pool, test_size=0.25, random_state=42)

    summary: dict[str, dict] = {
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "training_data_type": TRAINING_DATA_TYPE,
        "ground_truth_source": GROUND_TRUTH_SOURCE,
        "validated_on_real_world_data": False,
        "validation_method": VALIDATION_METHOD,
        "scenario_scope": SCENARIO_SCOPE,
        "intended_use": (
            "Provide 30-day and 90-day demand forecasts and a categorical "
            "demand-pressure tier for what-if scenarios inside the synthetic "
            "digital twin. NOT for real-world operational forecasting."
        ),
        "limitations": [
            "Targets are deterministic projections of simulate_scenario inputs; "
            "they do not capture sectoral shocks, drought-response behavior, or "
            "real population/agricultural reporting noise.",
            "No temporal context: each prediction is a snapshot projection.",
            "Generalization to real Iraqi field data is unverified.",
        ],
        "trained_on": datetime.now().isoformat(timespec="seconds"),
        "training_samples": int(len(train_df)),
        "features_used": feature_names,
        "regressors": {},
    }

    for target in ("demand_mcm_30d", "demand_mcm_90d"):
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
        flags = overfit_underfit_flags(
            train_m, test_m, metric_key="rmse", lower_is_better=True, r2_for_underfit=test_m["r2"]
        )
        print(f"  train  RMSE={train_m['rmse']:.3f}  test  RMSE={test_m['rmse']:.3f}  CV={cv['cv_rmse_mean']:.3f}±{cv['cv_rmse_std']:.3f}")
        print(f"  flags: {flags}")

        holdout_scores = _holdout_regression(model, holdouts, target)
        for g, s in holdout_scores.items():
            print(f"    {g:38s} MAE={s['mae']:.2f}  RMSE={s['rmse']:.2f}  R2={s['r2']:.3f}")

        importances = sorted(
            zip(feature_names, model.feature_importances_), key=lambda x: x[1], reverse=True
        )
        top = [{"feature": f, "importance": float(i)} for f, i in importances[:8]]

        joblib.dump(model, MODELS_DIR / f"demand_regressor_{target}.pkl")
        summary["regressors"][target] = {
            "train": train_m,
            "val": val_m,
            "test": test_m,
            "cross_validation": cv,
            "scenario_holdouts": holdout_scores,
            "overfit_underfit_flags": flags,
            "top_features": top,
            "best_iteration": int(getattr(model, "best_iteration", model.n_estimators)),
        }

    # Classifier for demand_pressure_level_30d ---------------------------
    print("\n=== classifier: demand_pressure_level_30d ===")
    y = encode_categorical(train_df["demand_pressure_level_30d"], DEMAND_PRESSURE_LABELS)
    print(f"  class dist: {pd.Series(y).map(dict(enumerate(DEMAND_PRESSURE_LABELS))).value_counts().to_dict()}")
    # Stratified split (drop any classes too small to stratify)
    counts = pd.Series(y).value_counts()
    if counts.min() < 5:
        stratify = None
    else:
        stratify = y
    Xtr_all, Xte_c, ytr_all, yte_c = train_test_split(X, y, test_size=0.20, random_state=42, stratify=stratify)
    strat2 = ytr_all if stratify is not None else None
    Xtr_c, Xva_c, ytr_c, yva_c = train_test_split(Xtr_all, ytr_all, test_size=0.25, random_state=42, stratify=strat2)

    clf = _classifier()
    clf.fit(Xtr_c, ytr_c, eval_set=[(Xva_c, yva_c)], verbose=False)
    train_rep = classification_scores(ytr_c, clf.predict(Xtr_c), list(DEMAND_PRESSURE_LABELS))
    val_rep = classification_scores(yva_c, clf.predict(Xva_c), list(DEMAND_PRESSURE_LABELS))
    test_rep = classification_scores(yte_c, clf.predict(Xte_c), list(DEMAND_PRESSURE_LABELS))
    cv = kfold_classification_cv(X, y, _classifier)
    flags = overfit_underfit_flags(train_rep, test_rep, metric_key="accuracy", lower_is_better=False)
    print(f"  train acc={train_rep['accuracy']:.4f}  test acc={test_rep['accuracy']:.4f}  CV acc={cv['cv_accuracy_mean']:.4f}")
    print(f"  flags: {flags}")

    holdout_clf = _holdout_classification(clf, holdouts)
    for g, rep in holdout_clf.items():
        print(f"    {g:38s} acc={rep['accuracy']:.4f}  bal_acc={rep['balanced_accuracy']:.4f}  f1m={rep['f1_macro']:.4f}")

    importances = sorted(
        zip(feature_names, clf.feature_importances_), key=lambda x: x[1], reverse=True
    )
    top = [{"feature": f, "importance": float(i)} for f, i in importances[:8]]
    joblib.dump(clf, MODELS_DIR / "demand_pressure_classifier.pkl")

    summary["pressure_classifier"] = {
        "labels": list(DEMAND_PRESSURE_LABELS),
        "train": train_rep,
        "val": val_rep,
        "test": test_rep,
        "cross_validation": cv,
        "scenario_holdouts": holdout_clf,
        "overfit_underfit_flags": flags,
        "top_features": top,
    }

    merge_metrics(METRICS_PATH, {"demand_forecaster": summary})
    print(f"\nSaved demand models + metrics → {MODELS_DIR}")


if __name__ == "__main__":
    main()
