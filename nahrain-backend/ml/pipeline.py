"""Shared feature engineering for the digital-twin ML pipeline.

Centralizes the input schema, categorical encoding, and engineered features so
that scenario generation, training, and live inference cannot drift apart.
"""
from __future__ import annotations

from typing import Any, Iterable, Sequence

import numpy as np
import pandas as pd

MODEL_VERSION = "2.0.0"
TRAINING_DATA_TYPE = "synthetic_scenarios"
GROUND_TRUTH_SOURCE = "water_balance_simulation"
SCENARIO_SCOPE = "synthetic_digital_twin"
VALIDATION_METHOD = "scenario_holdout"

REGIONS = ("upstream", "midstream", "downstream", "delta")
SEASONS = (1, 2, 3, 4)

# Raw scenario inputs the user enumerated. Categorical fields are encoded
# one-hot in `engineer_features`.
RAW_INPUT_FIELDS: tuple[str, ...] = (
    "governorate",
    "region",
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
    "demand_mcm",
    "supply_mcm",
    "water_quality_index",
    "salinity_pressure",
    "external_dependency_score",
)

REGRESSION_TARGETS: tuple[str, ...] = (
    "deficit_pct_30d",
    "deficit_pct_90d",
    "unmet_demand_mcm",
    "storage_stress_index",
    "criticality_score",
)

CLASSIFICATION_TARGET = "risk_level"
CLASS_LABELS: tuple[str, ...] = ("safe", "warning", "danger")

# Per-target feature drops to prevent leakage. The named features are
# essentially closed-form transforms of the target inside `simulate_scenario`;
# leaving them in would let the regressor memorize the simulator instead of
# learning the underlying physical relationship.
LEAKY_FEATURES_FOR_TARGET: dict[str, tuple[str, ...]] = {
    "unmet_demand_mcm": ("supply_demand_gap_mcm",),
    "storage_stress_index": (),  # dam_stress no longer in feature set
}


def drop_leaky_features(X, target: str):
    cols = LEAKY_FEATURES_FOR_TARGET.get(target, ())
    if not cols:
        return X
    return X.drop(columns=[c for c in cols if c in X.columns])


def _one_hot(values: Iterable[Any], categories: Sequence[Any], prefix: str) -> pd.DataFrame:
    s = pd.Series(list(values))
    frame = pd.DataFrame(
        {f"{prefix}_{c}": (s == c).astype(np.int8) for c in categories}
    )
    return frame


def engineer_features(scenarios: list[dict[str, Any]]) -> pd.DataFrame:
    """Build the model input matrix.

    Engineered features capture interactions the raw fields alone don't expose
    cleanly — e.g. the joint effect of low dam storage + high upstream cut,
    or rainfall normalized by season. Keeps the model from having to learn
    those products from scratch and helps the regularized small-depth trees
    generalize to unseen scenario types.
    """
    df = pd.DataFrame(scenarios)
    missing = [c for c in RAW_INPUT_FIELDS if c not in df.columns]
    if missing:
        raise ValueError(f"scenarios missing required fields: {missing}")

    # --- one-hot categoricals (governorate intentionally NOT one-hot:
    #     too many levels relative to interaction signal; use region instead)
    region_oh = _one_hot(df["region"], REGIONS, "region")
    season_oh = _one_hot(df["season"].astype(int), SEASONS, "season")

    eng = pd.DataFrame(index=df.index)
    # NOTE on leakage: features that are a 1-to-1 monotonic transform of a
    # single input (e.g. `dam_stress = clip((60 - dam_fill)/60)`) are excluded
    # because they would let the regressors trivially memorize the simulator
    # outputs that share the same formula. The trees can rediscover linear/
    # clipped transforms of a single input on their own.
    eng["supply_demand_gap_mcm"] = df["demand_mcm"] - df["supply_mcm"]
    eng["supply_demand_ratio_raw"] = df["supply_mcm"] / df["demand_mcm"].clip(lower=1.0)
    eng["upstream_total_cut_pct"] = (
        df["upstream_reduction_turkey_pct"] + df["upstream_reduction_iran_pct"]
    )
    eng["tigris_flow_norm"] = df["tigris_flow_m3s"] / 2500.0
    eng["euphrates_flow_norm"] = df["euphrates_flow_m3s"] / 700.0
    eng["pressure_load"] = (
        0.5 * df["population_pressure"] + 0.5 * df["agriculture_pressure"]
    )
    # Cross-feature interactions trees would otherwise need many splits to find.
    eng["cut_x_low_storage"] = (
        eng["upstream_total_cut_pct"]
        * (100.0 - df["dam_fill_percent"]).clip(lower=0.0)
        / 10_000.0
    )
    eng["rainfall_per_season_demand"] = df["rainfall_mm"] / (
        1.0
        + df["season"].map({1: 1.6, 2: 1.0, 3: 0.1, 4: 0.6}).fillna(1.0) * 200.0
    )
    eng["flow_x_dependency"] = (
        (eng["tigris_flow_norm"] + eng["euphrates_flow_norm"])
        * df["external_dependency_score"]
        / 2.0
    )

    raw_numeric = df[[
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
        "demand_mcm",
        "supply_mcm",
        "water_quality_index",
        "salinity_pressure",
        "external_dependency_score",
    ]].astype(float)

    return pd.concat([raw_numeric, region_oh, season_oh, eng], axis=1)


def feature_names_from(df: pd.DataFrame) -> list[str]:
    return list(df.columns)


def encode_labels(y: Iterable[str]) -> np.ndarray:
    idx = {lab: i for i, lab in enumerate(CLASS_LABELS)}
    return np.array([idx[v] for v in y], dtype=np.int64)


def decode_labels(idx: Iterable[int]) -> list[str]:
    return [CLASS_LABELS[i] for i in idx]
