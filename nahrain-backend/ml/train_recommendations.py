"""Recommendation ranking model.

For each scenario, every action in `ml.actions.ACTION_CATALOG` is applied,
the resulting scenario re-simulated, and `delta_criticality =
baseline_criticality - action_criticality` recorded as the regression target.
A single regressor learns: given (scenario, action) → expected criticality
reduction. At inference time we score the whole catalog and return the top-K.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.model_selection import train_test_split

from ml.actions import ACTION_CATALOG, ACTION_IDS
from ml.dataset import build as build_dataset
from ml.eval_utils import (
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
from services.water_balance import simulate_scenario

MODELS_DIR = Path(__file__).parent / "trained_models"
METRICS_PATH = MODELS_DIR / "metrics.json"
MODEL_NAME = "nahrain_action_recommender"


def _expand_scenarios_with_actions(df: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray]:
    """Cross-product scenarios × actions; return (feature_df, delta_y).

    `feature_df` has the engineered features of the *baseline* scenario plus
    a one-hot action block. `delta_y` is criticality_baseline - criticality_action.
    """
    base_records = df.to_dict(orient="records")
    base_X = engineer_features(base_records)
    base_crit = df["criticality_score"].to_numpy(dtype=float)

    feature_frames: list[pd.DataFrame] = []
    deltas: list[float] = []

    for action in ACTION_CATALOG:
        action_rows = [action.apply(rec) for rec in base_records]
        action_crit = np.array(
            [simulate_scenario(r)["criticality_score"] for r in action_rows],
            dtype=float,
        )
        d = base_crit - action_crit  # positive == improvement
        action_oh = pd.DataFrame(
            {f"action__{aid}": (1 if aid == action.id else 0) for aid in ACTION_IDS},
            index=base_X.index,
        )
        feature_frames.append(pd.concat([base_X.reset_index(drop=True), action_oh.reset_index(drop=True)], axis=1))
        deltas.append(d)

    big_X = pd.concat(feature_frames, axis=0, ignore_index=True)
    big_y = np.concatenate(deltas, axis=0)
    return big_X, big_y


def _regressor() -> xgb.XGBRegressor:
    return xgb.XGBRegressor(
        objective="reg:squarederror",
        n_estimators=800,
        max_depth=4,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_alpha=0.4,
        reg_lambda=1.5,
        min_child_weight=5,
        tree_method="hist",
        eval_metric="rmse",
        early_stopping_rounds=40,
        random_state=42,
    )


def _holdout_top_k_quality(
    model: xgb.XGBRegressor,
    holdouts: dict[str, pd.DataFrame],
    k: int = 3,
) -> dict[str, dict]:
    """Per archetype: how often is the top-K predicted action actually one of
    the top-K best by re-simulated criticality reduction.

    Also reports the model's mean predicted top-1 improvement vs the actual
    top-1 simulated improvement, so we see calibration of the *magnitude*
    not just the ranking.
    """
    out: dict[str, dict] = {}
    action_count = len(ACTION_CATALOG)
    for name, df in holdouts.items():
        # subsample for speed: 100 scenarios per archetype is enough to score
        df_s = df.sample(n=min(100, len(df)), random_state=0).reset_index(drop=True)
        X_big, y_big = _expand_scenarios_with_actions(df_s)
        pred = model.predict(X_big)

        n = len(df_s)
        pred_mat = pred.reshape(action_count, n).T  # rows = scenarios
        true_mat = y_big.reshape(action_count, n).T

        # Top-k overlap (Jaccard between predicted-top-k and true-top-k action sets)
        overlaps: list[float] = []
        top1_pred_impacts: list[float] = []
        top1_true_impacts: list[float] = []
        for i in range(n):
            pred_top = set(np.argsort(-pred_mat[i])[:k].tolist())
            true_top = set(np.argsort(-true_mat[i])[:k].tolist())
            overlaps.append(len(pred_top & true_top) / max(1, k))
            top1_pred_impacts.append(float(true_mat[i, np.argmax(pred_mat[i])]))
            top1_true_impacts.append(float(true_mat[i].max()))

        regret = float(np.mean(np.array(top1_true_impacts) - np.array(top1_pred_impacts)))
        out[name] = {
            "n_scenarios_evaluated": n,
            "topk_overlap_mean": float(np.mean(overlaps)),
            "top1_mean_realized_improvement": float(np.mean(top1_pred_impacts)),
            "top1_mean_optimal_improvement": float(np.mean(top1_true_impacts)),
            "top1_regret": regret,  # 0 = picked best; >0 = left improvement on the table
            "regression": regression_scores(y_big, pred),
        }
    return out


def main() -> None:
    MODELS_DIR.mkdir(exist_ok=True, parents=True)
    train_df, holdouts = build_dataset()

    print(f"Expanding {len(train_df)} scenarios × {len(ACTION_CATALOG)} actions ...")
    X_big, y_big = _expand_scenarios_with_actions(train_df)
    print(f"Expanded dataset: {X_big.shape}  delta range [{y_big.min():.3f}, {y_big.max():.3f}]  mean {y_big.mean():.4f}")

    # Train/val/test split on the expanded dataset
    idx = np.arange(len(X_big))
    idx_pool, idx_test = train_test_split(idx, test_size=0.20, random_state=42)
    idx_train, idx_val = train_test_split(idx_pool, test_size=0.25, random_state=42)
    Xtr, Xva, Xte = X_big.iloc[idx_train], X_big.iloc[idx_val], X_big.iloc[idx_test]
    ytr, yva, yte = y_big[idx_train], y_big[idx_val], y_big[idx_test]

    model = _regressor()
    model.fit(Xtr, ytr, eval_set=[(Xva, yva)], verbose=False)

    train_m = regression_scores(ytr, model.predict(Xtr))
    val_m = regression_scores(yva, model.predict(Xva))
    test_m = regression_scores(yte, model.predict(Xte))
    print(f"train RMSE={train_m['rmse']:.4f}  test RMSE={test_m['rmse']:.4f}  R2={test_m['r2']:.4f}")

    # CV is expensive on the expanded set; subsample for the CV pass.
    cv_sample_idx = np.random.default_rng(42).choice(len(X_big), size=min(20000, len(X_big)), replace=False)
    cv = kfold_regression_cv(X_big.iloc[cv_sample_idx].reset_index(drop=True), y_big[cv_sample_idx], _regressor)
    flags = overfit_underfit_flags(train_m, test_m, metric_key="rmse", lower_is_better=True, r2_for_underfit=test_m["r2"])
    print(f"CV RMSE={cv['cv_rmse_mean']:.4f}  flags: {flags}")

    print("\nPer-archetype top-K ranking quality:")
    holdout_metrics = _holdout_top_k_quality(model, holdouts, k=3)
    for g, m in holdout_metrics.items():
        print(
            f"  {g:38s} top3_overlap={m['topk_overlap_mean']:.3f}  "
            f"top1_regret={m['top1_regret']:.4f}  "
            f"R2_delta={m['regression']['r2']:.3f}"
        )

    importances = sorted(
        zip(list(X_big.columns), model.feature_importances_), key=lambda x: x[1], reverse=True
    )
    top = [{"feature": f, "importance": float(i)} for f, i in importances[:12]]

    joblib.dump(model, MODELS_DIR / "action_recommender.pkl")
    joblib.dump(list(X_big.columns), MODELS_DIR / "action_recommender_features.pkl")

    summary = {
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "training_data_type": TRAINING_DATA_TYPE,
        "ground_truth_source": "simulate_scenario delta (baseline vs action-applied scenario)",
        "validated_on_real_world_data": False,
        "validation_method": VALIDATION_METHOD,
        "scenario_scope": SCENARIO_SCOPE,
        "intended_use": (
            "Rank mitigation actions by expected criticality_score reduction "
            "for a given scenario. Used to surface what-if recommendations in "
            "the digital twin UI."
        ),
        "limitations": [
            "Action effects are modeled through `ml.actions` apply functions; "
            "real-world cost, time-to-execute and political feasibility are "
            "out of scope.",
            "The recommender ranks actions by simulator-predicted impact; it "
            "does not pursue Pareto-optimality across cost and impact.",
            "Top-K accuracy is measured on synthetic scenarios — real-world "
            "deployment requires an additional impact-validation layer.",
        ],
        "actions": [{"id": a.id, "description": a.description} for a in ACTION_CATALOG],
        "trained_on": datetime.now().isoformat(timespec="seconds"),
        "training_samples": int(len(X_big)),
        "feature_count": int(X_big.shape[1]),
        "train": train_m,
        "val": val_m,
        "test": test_m,
        "cross_validation": cv,
        "scenario_holdouts": holdout_metrics,
        "overfit_underfit_flags": flags,
        "top_features": top,
    }
    merge_metrics(METRICS_PATH, {"action_recommender": summary})
    print(f"\nSaved recommender → {MODELS_DIR}")


if __name__ == "__main__":
    main()
