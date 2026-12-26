"""Anomaly Detector v2 — IsolationForest + LocalOutlierFactor union.

Trains both detectors on the synthetic-twin training distribution, picks
matching contamination targets, and persists them with the scaler. The union
rule fires when either detector flags a scenario; the response includes
which detector(s) agreed and the per-feature z-score deviation so users see
*why* a scenario was flagged.

The previous IsolationForest model is left untouched; this is an additive
v2 endpoint, not a replacement.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.model_selection import train_test_split
from sklearn.neighbors import LocalOutlierFactor
from sklearn.preprocessing import StandardScaler

from ml.dataset import build as build_dataset
from ml.eval_utils import merge_metrics
from ml.pipeline import (
    GROUND_TRUTH_SOURCE,
    MODEL_VERSION,
    SCENARIO_SCOPE,
    TRAINING_DATA_TYPE,
    VALIDATION_METHOD,
    engineer_features,
)

MODELS_DIR = Path(__file__).parent / "trained_models"
METRICS_PATH = MODELS_DIR / "metrics.json"
MODEL_NAME = "nahrain_anomaly_detector_v2"

CONTAMINATION = 0.05  # both detectors target ~5% anomaly rate in training

# Same numeric features the v1 detector used, plus the engineered stress
# indicators that make extreme combos more separable.
_ANOMALY_FEATURE_COLS = (
    "rainfall_mm",
    "temperature_c",
    "tigris_flow_m3s",
    "euphrates_flow_m3s",
    "dam_fill_percent",
    "upstream_reduction_turkey_pct",
    "upstream_reduction_iran_pct",
    "demand_mcm",
    "supply_mcm",
    "water_quality_index",
    "salinity_pressure",
    "external_dependency_score",
    "upstream_total_cut_pct",
    "supply_demand_ratio_raw",
    "cut_x_low_storage",
)


def _select(X: pd.DataFrame) -> pd.DataFrame:
    return X[[c for c in _ANOMALY_FEATURE_COLS if c in X.columns]]


def _predict_both(iforest, lof, X_scaled, feature_names) -> dict:
    """Return aligned binary flags from each detector.

    LOF must be fit with `novelty=True` to support .predict on new data.
    """
    if_pred = iforest.predict(X_scaled)  # -1 = anomaly, +1 = normal
    lof_pred = lof.predict(X_scaled)
    if_flag = (if_pred == -1).astype(int)
    lof_flag = (lof_pred == -1).astype(int)
    union = ((if_flag + lof_flag) > 0).astype(int)
    both = ((if_flag + lof_flag) == 2).astype(int)
    return {
        "iforest_flag": if_flag,
        "lof_flag": lof_flag,
        "union_flag": union,
        "both_flag": both,
    }


def main() -> None:
    MODELS_DIR.mkdir(exist_ok=True, parents=True)
    train_df, holdouts = build_dataset()

    # CRITICAL: fit on the "normal" archetype only. The full training set is
    # ~70% stressed by design (so the classifier sees enough warning/danger
    # examples), which would make a density-based detector flag any genuinely-
    # benign baseline input as out-of-distribution. We still evaluate against
    # every holdout group so we see when the detector fires on stress.
    normal_mask = train_df["scenario_type"] == "normal"
    train_normal = train_df[normal_mask].reset_index(drop=True)
    print(f"Total training rows: {len(train_df)}  fitting on normal-only: {len(train_normal)}")
    X_eng = _select(engineer_features(train_normal.to_dict(orient="records")))
    feature_names = list(X_eng.columns)
    print(f"Features: {feature_names}")

    X_fit, X_test = train_test_split(X_eng, test_size=0.20, random_state=42)

    scaler = StandardScaler()
    X_fit_s = scaler.fit_transform(X_fit)
    X_test_s = scaler.transform(X_test)

    iforest = IsolationForest(
        n_estimators=200, contamination=CONTAMINATION, random_state=42, n_jobs=-1
    )
    iforest.fit(X_fit_s)

    lof = LocalOutlierFactor(
        n_neighbors=25, contamination=CONTAMINATION, novelty=True, n_jobs=-1
    )
    lof.fit(X_fit_s)

    # Compute training median/std for the per-feature contribution helper at
    # inference time. Stored next to the model so inference doesn't need the
    # training data.
    medians = X_fit.median().to_dict()
    scales = X_fit.std().replace(0, 1.0).to_dict()

    # Held-out distribution check
    test_flags = _predict_both(iforest, lof, X_test_s, feature_names)
    print(
        f"Test flags: iforest={test_flags['iforest_flag'].mean():.4f}  "
        f"lof={test_flags['lof_flag'].mean():.4f}  "
        f"union={test_flags['union_flag'].mean():.4f}  "
        f"both={test_flags['both_flag'].mean():.4f}"
    )

    # Per-archetype anomaly rates — stress groups should fire more than normal.
    holdout_rates: dict[str, dict] = {}
    for name, df in holdouts.items():
        Xh = _select(engineer_features(df.to_dict(orient="records")))
        Xh_s = scaler.transform(Xh)
        flags = _predict_both(iforest, lof, Xh_s, feature_names)
        holdout_rates[name] = {
            "n": int(len(df)),
            "iforest_rate": float(flags["iforest_flag"].mean()),
            "lof_rate": float(flags["lof_flag"].mean()),
            "union_rate": float(flags["union_flag"].mean()),
            "both_agree_rate": float(flags["both_flag"].mean()),
        }
        print(
            f"  {name:38s} iforest={holdout_rates[name]['iforest_rate']:.3f}  "
            f"lof={holdout_rates[name]['lof_rate']:.3f}  "
            f"union={holdout_rates[name]['union_rate']:.3f}  "
            f"both={holdout_rates[name]['both_agree_rate']:.3f}"
        )

    bundle = {
        "iforest": iforest,
        "lof": lof,
        "scaler": scaler,
        "features": feature_names,
        "medians": medians,
        "scales": scales,
        "contamination": CONTAMINATION,
    }
    joblib.dump(bundle, MODELS_DIR / "anomaly_detector_v2.pkl")

    summary = {
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "training_data_type": TRAINING_DATA_TYPE,
        "ground_truth_source": "unsupervised over scenario_generator (synthetic) outputs",
        "validated_on_real_world_data": False,
        "validation_method": "per-archetype anomaly rate sanity check on holdouts",
        "scenario_scope": SCENARIO_SCOPE,
        "intended_use": (
            "Flag scenarios that fall outside the synthetic training "
            "distribution. Use the v2 union rule and the per-detector "
            "breakdown to triage whether a real-world input would surprise "
            "the simulator."
        ),
        "limitations": [
            "Unsupervised — no ground-truth anomalies, only distributional novelty.",
            "Trained on synthetic scenarios; real-world inputs may all look "
            "anomalous if they fall outside the simulator's input ranges.",
            "Union rule favors recall over precision. For low-noise alerting, "
            "switch the consumer to the `both_flag` field.",
        ],
        "detectors": ["IsolationForest", "LocalOutlierFactor"],
        "contamination": CONTAMINATION,
        "trained_on": datetime.now().isoformat(timespec="seconds"),
        "training_samples": int(len(X_fit)),
        "feature_count": len(feature_names),
        "test_rates": {
            "iforest_rate": float(test_flags["iforest_flag"].mean()),
            "lof_rate": float(test_flags["lof_flag"].mean()),
            "union_rate": float(test_flags["union_flag"].mean()),
            "both_agree_rate": float(test_flags["both_flag"].mean()),
        },
        "scenario_holdout_rates": holdout_rates,
    }
    merge_metrics(METRICS_PATH, {"anomaly_detector_v2": summary})
    print(f"\nSaved anomaly v2 → {MODELS_DIR}")


if __name__ == "__main__":
    main()
