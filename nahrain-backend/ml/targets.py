"""Ground-truth label derivation for the secondary ML models.

The primary risk classifier/regressors already have targets baked into
`simulate_scenario`. This module adds the *additional* targets the demand,
quality, drought, recommendation, clustering, and anomaly-v2 models need —
each derived from physics helpers in `services.water_balance`, not from
hand-labeled or real-world data.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from services.water_balance import (
    compute_drought_signals,
    demand_pressure_level,
    project_demand,
    project_water_quality,
    salinity_risk_level,
)

DEMAND_PRESSURE_LABELS: tuple[str, ...] = ("low", "medium", "high", "critical")
SALINITY_RISK_LABELS: tuple[str, ...] = ("low", "medium", "high", "critical")
DROUGHT_LEVEL_LABELS: tuple[str, ...] = ("normal", "moderate", "severe", "extreme")


def attach_demand_targets(df: pd.DataFrame) -> pd.DataFrame:
    """Add `demand_mcm_30d`, `demand_mcm_90d`, `demand_pressure_level_30d`."""
    rows = df.to_dict(orient="records")
    d30 = [project_demand(r, 30) for r in rows]
    d90 = [project_demand(r, 90) for r in rows]
    pressure = [demand_pressure_level(d, r) for d, r in zip(d30, rows)]
    out = df.copy()
    out["demand_mcm_30d"] = d30
    out["demand_mcm_90d"] = d90
    out["demand_pressure_level_30d"] = pressure
    return out


def attach_quality_targets(df: pd.DataFrame) -> pd.DataFrame:
    """Add `predicted_wqi_30d` and `salinity_risk_level`.

    `water_quality_stress_index` already exists in simulate_scenario; we
    reuse that as a regression target for the quality model.
    """
    rows = df.to_dict(orient="records")
    out = df.copy()
    out["predicted_wqi_30d"] = [project_water_quality(r, 30) for r in rows]
    out["salinity_risk_level"] = [salinity_risk_level(float(r["salinity_pressure"])) for r in rows]
    return out


def attach_drought_targets(df: pd.DataFrame) -> pd.DataFrame:
    """Add `drought_index` (regression) and `drought_level` (classification)."""
    rows = df.to_dict(orient="records")
    signals = [compute_drought_signals(r) for r in rows]
    out = df.copy()
    out["drought_index"] = [s["drought_index"] for s in signals]
    out["drought_level"] = [s["drought_level"] for s in signals]
    out["rainfall_deficit_ratio"] = [s["rainfall_deficit_ratio"] for s in signals]
    out["flow_deficit_ratio"] = [s["flow_deficit_ratio"] for s in signals]
    out["temperature_anomaly_norm"] = [s["temperature_anomaly_norm"] for s in signals]
    out["dam_deficit_ratio"] = [s["dam_deficit_ratio"] for s in signals]
    return out


def encode_categorical(values, labels: tuple[str, ...]):
    import numpy as np
    idx = {lab: i for i, lab in enumerate(labels)}
    return np.array([idx[v] for v in values], dtype="int64")
