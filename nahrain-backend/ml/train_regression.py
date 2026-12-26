"""Train XGBoost regressors for the digital-twin continuous outcomes.

Five targets: deficit_pct_30d, deficit_pct_90d, unmet_demand_mcm,
storage_stress_index, criticality_score.

Anti-overfitting controls:
  - train/val/test split (60/20/20) with early stopping on the validation fold
  - 5-fold cross-validation on the train+val pool
  - shallow trees (max_depth=4), subsample=0.8, colsample_bytree=0.8
  - L1+L2 regularization
  - per-target scenario-holdout report (no random split alone)
"""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import KFold, train_test_split
import xgboost as xgb

from ml.dataset import build as build_dataset
from ml.pipeline import (
    GROUND_TRUTH_SOURCE,
    MODEL_VERSION,
    REGRESSION_TARGETS,
    SCENARIO_SCOPE,
    TRAINING_DATA_TYPE,
    VALIDATION_METHOD,
    drop_leaky_features,
    engineer_features,
)

MODELS_DIR = Path(__file__).parent / "trained_models"
METRICS_PATH = MODELS_DIR / "metrics.json"


def _regressor() -> xgb.XGBRegressor:
    return xgb.XGBRegressor(
        objective="reg:squarederror",
        n_estimators=600,
        max_depth=4,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_alpha=0.5,
        reg_lambda=1.5,
        min_child_weight=3,
        tree_method="hist",
        eval_metric="rmse",
        early_stopping_rounds=30,
        random_state=42,
    )


def _scores(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    return {
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "r2": float(r2_score(y_true, y_pred)),
    }


def _cross_validate(X: pd.DataFrame, y: np.ndarray, target: str) -> dict[str, float]:
    X = drop_leaky_features(X, target)
    kf = KFold(n_splits=5, shuffle=True, random_state=42)
    fold_rmses: list[float] = []
    fold_maes: list[float] = []
    for fold_idx, (tr, va) in enumerate(kf.split(X)):
        Xtr, Xva = X.iloc[tr], X.iloc[va]
        ytr, yva = y[tr], y[va]
        Xtr_in, Xtr_es, ytr_in, ytr_es = train_test_split(Xtr, ytr, test_size=0.15, random_state=fold_idx)
        m = _regressor()
        m.fit(Xtr_in, ytr_in, eval_set=[(Xtr_es, ytr_es)], verbose=False)
        pred = m.predict(Xva)
        fold_rmses.append(float(np.sqrt(mean_squared_error(yva, pred))))
        fold_maes.append(float(mean_absolute_error(yva, pred)))
    return {
        "cv_rmse_mean": float(np.mean(fold_rmses)),
        "cv_rmse_std": float(np.std(fold_rmses)),
        "cv_mae_mean": float(np.mean(fold_maes)),
        "cv_mae_std": float(np.std(fold_maes)),
    }


def _holdout_report(
    model: xgb.XGBRegressor,
    holdouts: dict[str, pd.DataFrame],
    target: str,
) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for name, df in holdouts.items():
        Xh = drop_leaky_features(engineer_features(df.to_dict(orient="records")), target)
        yh = df[target].to_numpy()
        pred = model.predict(Xh)
        out[name] = _scores(yh, pred)
    return out


def main() -> None:
    MODELS_DIR.mkdir(exist_ok=True, parents=True)
    train_df, holdouts = build_dataset()

    X_full = engineer_features(train_df.to_dict(orient="records"))
    full_feature_names = list(X_full.columns)

    # Split: 60% train, 20% val (early stopping), 10% calibration (held out
    # of training for split-conformal prediction intervals), 10% test.
    idx_all = np.arange(len(X_full))
    idx_pool, idx_test = train_test_split(idx_all, test_size=0.10, random_state=42)
    idx_pool, idx_calib = train_test_split(idx_pool, test_size=0.111, random_state=43)
    idx_train, idx_val = train_test_split(idx_pool, test_size=0.25, random_state=42)

    all_metrics: dict[str, dict] = {}
    per_target_features: dict[str, list[str]] = {}
    for target in REGRESSION_TARGETS:
        print(f"\n=== {target} ===")
        X_all = drop_leaky_features(X_full, target)
        per_target_features[target] = list(X_all.columns)
        y_all = train_df[target].to_numpy(dtype=float)

        X_train = X_all.iloc[idx_train]
        X_val = X_all.iloc[idx_val]
        X_calib = X_all.iloc[idx_calib]
        X_test = X_all.iloc[idx_test]
        y_train, y_val = y_all[idx_train], y_all[idx_val]
        y_calib, y_test = y_all[idx_calib], y_all[idx_test]

        model = _regressor()
        model.fit(X_train, y_train, eval_set=[(X_val, y_val)], verbose=False)

        train_pred = model.predict(X_train)
        val_pred = model.predict(X_val)
        test_pred = model.predict(X_test)

        # Split-conformal prediction intervals: residual quantiles on a
        # held-out calibration fold give marginal-coverage guarantees
        # without retraining or distributional assumptions.
        calib_pred = model.predict(X_calib)
        residuals = np.abs(y_calib - calib_pred)
        conformal = {
            "calibration_set_size": int(len(X_calib)),
            "abs_residual_q50": float(np.quantile(residuals, 0.50)),
            "abs_residual_q80": float(np.quantile(residuals, 0.80)),
            "abs_residual_q90": float(np.quantile(residuals, 0.90)),
            "abs_residual_q95": float(np.quantile(residuals, 0.95)),
        }
        joblib.dump(conformal, MODELS_DIR / f"regressor_{target}_conformal.pkl")

        train_scores = _scores(y_train, train_pred)
        val_scores = _scores(y_val, val_pred)
        test_scores = _scores(y_test, test_pred)
        print(f"  train  MAE={train_scores['mae']:.3f}  RMSE={train_scores['rmse']:.3f}  R2={train_scores['r2']:.3f}")
        print(f"  val    MAE={val_scores['mae']:.3f}  RMSE={val_scores['rmse']:.3f}  R2={val_scores['r2']:.3f}")
        print(f"  test   MAE={test_scores['mae']:.3f}  RMSE={test_scores['rmse']:.3f}  R2={test_scores['r2']:.3f}")

        cv = _cross_validate(X_full, y_all, target)
        print(f"  CV     RMSE={cv['cv_rmse_mean']:.3f} ± {cv['cv_rmse_std']:.3f}")

        holdout_scores = _holdout_report(model, holdouts, target)
        print("  holdouts:")
        for name, s in holdout_scores.items():
            print(f"    {name:20s} MAE={s['mae']:.3f}  RMSE={s['rmse']:.3f}  R2={s['r2']:.3f}")

        importances = sorted(
            zip(list(X_all.columns), model.feature_importances_),
            key=lambda x: x[1],
            reverse=True,
        )
        top = [{"feature": f, "importance": float(i)} for f, i in importances[:10]]
        for f, i in importances[:5]:
            print(f"    top: {f}  {i:.3f}")

        joblib.dump(model, MODELS_DIR / f"regressor_{target}.pkl")

        all_metrics[target] = {
            "train": train_scores,
            "val": val_scores,
            "test": test_scores,
            "cross_validation": cv,
            "holdouts": holdout_scores,
            "top_features": top,
            "best_iteration": int(getattr(model, "best_iteration", model.n_estimators)),
            "features_used": list(X_all.columns),
            "conformal_prediction_intervals": conformal,
        }

    joblib.dump({"full": full_feature_names, "per_target": per_target_features}, MODELS_DIR / "feature_names.pkl")

    summary = {
        "model_family": "XGBoostRegressor",
        "model_version": MODEL_VERSION,
        "training_data_type": TRAINING_DATA_TYPE,
        "ground_truth_source": GROUND_TRUTH_SOURCE,
        "scenario_scope": SCENARIO_SCOPE,
        "validation_method": VALIDATION_METHOD,
        "trained_on": pd.Timestamp.now().isoformat(),
        "training_samples": int(len(train_df)),
        "targets": list(REGRESSION_TARGETS),
        "per_target": all_metrics,
    }
    _merge_metrics({"regressors": summary})
    print(f"\nSaved regressors and metrics to {MODELS_DIR}")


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
