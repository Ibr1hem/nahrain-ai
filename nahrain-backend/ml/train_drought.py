"""Drought severity model.

Regressor for continuous `drought_index` (0..1) and classifier for
`drought_level` ∈ {normal, moderate, severe, extreme}. Inputs focus on
rainfall, rainfall-deficit-ratio, temperature, season, flow reduction,
and demand-pressure proxies.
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
from ml.targets import DROUGHT_LEVEL_LABELS, attach_drought_targets, encode_categorical

MODELS_DIR = Path(__file__).parent / "trained_models"
METRICS_PATH = MODELS_DIR / "metrics.json"
MODEL_NAME = "nahrain_drought_severity"

# Drought-relevant subset only — no demand/supply or salinity (those belong
# to the demand and quality models). The model should learn from
# meteorological + hydrological signals.
_DROUGHT_FEATURE_COLS = (
    "season",
    "rainfall_mm",
    "temperature_c",
    "tigris_flow_m3s",
    "euphrates_flow_m3s",
    "dam_fill_percent",
    "upstream_reduction_turkey_pct",
    "upstream_reduction_iran_pct",
    "population_pressure",
    "agriculture_pressure",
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
    "rainfall_per_season_demand",
    "pressure_load",
)


def _select(X: pd.DataFrame) -> pd.DataFrame:
    return X[[c for c in _DROUGHT_FEATURE_COLS if c in X.columns]]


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
        num_class=len(DROUGHT_LEVEL_LABELS),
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


def _holdout_reg(model, holdouts):
    out = {}
    for name, df in holdouts.items():
        df = attach_drought_targets(df)
        X = _select(engineer_features(df.to_dict(orient="records")))
        y = df["drought_index"].to_numpy(dtype=float)
        out[name] = regression_scores(y, model.predict(X))
    return out


def _holdout_clf(model, holdouts):
    out = {}
    for name, df in holdouts.items():
        df = attach_drought_targets(df)
        X = _select(engineer_features(df.to_dict(orient="records")))
        y = encode_categorical(df["drought_level"], DROUGHT_LEVEL_LABELS)
        pred = model.predict(X)
        rep = classification_scores(y, pred, list(DROUGHT_LEVEL_LABELS))
        rep["class_distribution"] = {
            label: int((df["drought_level"] == label).sum())
            for label in DROUGHT_LEVEL_LABELS
        }
        out[name] = rep
    return out


def main() -> None:
    MODELS_DIR.mkdir(exist_ok=True, parents=True)
    train_df, holdouts = build_dataset()
    train_df = attach_drought_targets(train_df)

    X = _select(engineer_features(train_df.to_dict(orient="records")))
    feature_names = list(X.columns)
    print(f"Training samples: {len(X)}  features: {feature_names}")
    print(f"Drought level dist: {train_df['drought_level'].value_counts().to_dict()}")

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
            "Estimate a composite drought severity index and a discrete "
            "drought level (normal/moderate/severe/extreme) for what-if "
            "scenarios — distinct from the supply/demand risk classifier."
        ),
        "limitations": [
            "Drought index is a composite of physics-derived deficits, not a "
            "standard SPI or SPEI; comparisons across studies should account "
            "for this.",
            "Region-baseline rainfall and temperature norms are coarse "
            "constants rather than localized climatologies.",
            "Trained on synthetic scenarios; not validated against historical "
            "Iraqi drought records.",
        ],
        "trained_on": datetime.now().isoformat(timespec="seconds"),
        "training_samples": int(len(train_df)),
        "features_used": feature_names,
    }

    # Index regressor ----------------------------------------------------
    print("\n=== regressor: drought_index ===")
    y = train_df["drought_index"].to_numpy(dtype=float)
    Xtr, Xva, Xte = X.iloc[idx_train], X.iloc[idx_val], X.iloc[idx_test]
    ytr, yva, yte = y[idx_train], y[idx_val], y[idx_test]
    reg = _regressor()
    reg.fit(Xtr, ytr, eval_set=[(Xva, yva)], verbose=False)
    train_m = regression_scores(ytr, reg.predict(Xtr))
    val_m = regression_scores(yva, reg.predict(Xva))
    test_m = regression_scores(yte, reg.predict(Xte))
    cv = kfold_regression_cv(X, y, _regressor)
    flags = overfit_underfit_flags(train_m, test_m, metric_key="rmse", lower_is_better=True, r2_for_underfit=test_m["r2"])
    print(f"  train RMSE={train_m['rmse']:.4f}  test RMSE={test_m['rmse']:.4f}  R2={test_m['r2']:.4f}")
    print(f"  CV RMSE={cv['cv_rmse_mean']:.4f}  flags: {flags}")
    holdout_reg = _holdout_reg(reg, holdouts)
    for g, s in holdout_reg.items():
        print(f"    {g:38s} MAE={s['mae']:.4f}  RMSE={s['rmse']:.4f}  R2={s['r2']:.4f}")
    importances = sorted(zip(feature_names, reg.feature_importances_), key=lambda x: x[1], reverse=True)
    top_reg = [{"feature": f, "importance": float(i)} for f, i in importances[:8]]
    joblib.dump(reg, MODELS_DIR / "drought_index_regressor.pkl")
    summary["regressor"] = {
        "target": "drought_index",
        "train": train_m, "val": val_m, "test": test_m,
        "cross_validation": cv,
        "scenario_holdouts": holdout_reg,
        "overfit_underfit_flags": flags,
        "top_features": top_reg,
    }

    # Level classifier ---------------------------------------------------
    print("\n=== classifier: drought_level ===")
    yc = encode_categorical(train_df["drought_level"], DROUGHT_LEVEL_LABELS)
    counts = pd.Series(yc).value_counts()
    stratify = yc if counts.min() >= 5 else None
    Xtr_all, Xte_c, ytr_all, yte_c = train_test_split(X, yc, test_size=0.20, random_state=42, stratify=stratify)
    strat2 = ytr_all if stratify is not None else None
    Xtr_c, Xva_c, ytr_c, yva_c = train_test_split(Xtr_all, ytr_all, test_size=0.25, random_state=42, stratify=strat2)
    clf = _classifier()
    clf.fit(Xtr_c, ytr_c, eval_set=[(Xva_c, yva_c)], verbose=False)
    train_rep = classification_scores(ytr_c, clf.predict(Xtr_c), list(DROUGHT_LEVEL_LABELS))
    val_rep = classification_scores(yva_c, clf.predict(Xva_c), list(DROUGHT_LEVEL_LABELS))
    test_rep = classification_scores(yte_c, clf.predict(Xte_c), list(DROUGHT_LEVEL_LABELS))
    cv_clf = kfold_classification_cv(X, yc, _classifier)
    flags_clf = overfit_underfit_flags(train_rep, test_rep, metric_key="accuracy", lower_is_better=False)
    print(f"  train acc={train_rep['accuracy']:.4f}  test acc={test_rep['accuracy']:.4f}  CV={cv_clf['cv_accuracy_mean']:.4f}")
    print(f"  flags: {flags_clf}")
    holdout_clf = _holdout_clf(clf, holdouts)
    for g, rep in holdout_clf.items():
        print(f"    {g:38s} acc={rep['accuracy']:.4f}  bal_acc={rep['balanced_accuracy']:.4f}  f1m={rep['f1_macro']:.4f}")
    importances = sorted(zip(feature_names, clf.feature_importances_), key=lambda x: x[1], reverse=True)
    top_clf = [{"feature": f, "importance": float(i)} for f, i in importances[:8]]
    joblib.dump(clf, MODELS_DIR / "drought_level_classifier.pkl")
    summary["classifier"] = {
        "target": "drought_level",
        "labels": list(DROUGHT_LEVEL_LABELS),
        "train": train_rep, "val": val_rep, "test": test_rep,
        "cross_validation": cv_clf,
        "scenario_holdouts": holdout_clf,
        "overfit_underfit_flags": flags_clf,
        "top_features": top_clf,
    }
    merge_metrics(METRICS_PATH, {"drought_severity": summary})
    print(f"\nSaved drought models → {MODELS_DIR}")


if __name__ == "__main__":
    main()
