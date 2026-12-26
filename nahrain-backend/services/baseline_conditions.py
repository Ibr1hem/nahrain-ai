"""Regionally-aware baseline conditions for a governorate.

Used as the fallback input when no live telemetry is provided. Picks rainfall,
temperature, river-flow, and dam-fill values that match the *training-time*
distributional norms for the governorate's region — so the anomaly detector
doesn't (correctly) flag every default-conditions call as out-of-distribution.

Replaces the one-size-fits-all defaults that used to live (duplicated) in both
routers/predictions.py and services/ai/tools/ml.py.
"""
from __future__ import annotations

from typing import Any

# Region-typical rainfall / temperature for season 2 (spring, the default).
# These mirror the prior assumptions used inside ml.scenario_generator so the
# defaults sit cleanly in the middle of the training distribution.
_REGION_RAINFALL_MM = {"upstream": 600.0, "midstream": 250.0, "downstream": 130.0, "delta": 90.0}
_REGION_TEMP_C = {"upstream": 18.0, "midstream": 24.0, "downstream": 28.0, "delta": 30.0}
# Season-2 (spring) defaults; rainfall_factor=1.0, demand_factor=1.0, temp adj=+1.0.
_DEFAULT_SEASON = 2

# Salinity baseline by reported risk tier (matches scenario_generator).
_SALINITY_BASE = {"low": 12.0, "medium": 32.0, "high": 55.0, "critical": 78.0}

# Reasonable governorate-baseline pressures. Larger pop → higher pressure;
# capped so the demand classifier doesn't always read "critical".
def _pop_pressure(pop_est: float | None) -> float:
    if not pop_est or pop_est <= 0:
        return 0.45
    p = (pop_est / 1000.0) / 4000.0  # ~population_thousands / 4000
    return float(max(0.15, min(0.9, p)))


def _agri_pressure_for_region(region: str) -> float:
    return {"upstream": 0.45, "midstream": 0.65, "downstream": 0.7, "delta": 0.55}.get(region, 0.55)


def _normalize_region(raw: str | None) -> str:
    if not raw:
        return "midstream"
    base = raw.lower().split("_")[0]
    return base if base in {"upstream", "midstream", "downstream", "delta"} else "midstream"


# Live tigris/euphrates carrying capacity expressed at each governorate's
# point on the river — upstream stations see more flow than the delta.
_REGION_TIGRIS_FRACTION = {"upstream": 1.0, "midstream": 0.85, "downstream": 0.70, "delta": 0.55}
_REGION_EUPHRATES_FRACTION = {"upstream": 1.0, "midstream": 0.80, "downstream": 0.65, "delta": 0.45}
_BASE_TIGRIS = 2500.0
_BASE_EUPHRATES = 700.0
# Dam fill in calm conditions varies a bit by region (upstream reservoirs
# typically sit higher than southern barrages).
_REGION_DAM_FILL = {"upstream": 75.0, "midstream": 70.0, "downstream": 60.0, "delta": 55.0}

_IRAN_DEPENDENT = {"diyala", "wasit", "maysan", "basra"}


def baseline_conditions_for(gov: dict[str, Any]) -> dict[str, Any]:
    """Build a complete, regionally-realistic conditions dict for inference.

    Output is guaranteed to populate every field the v2 predictors expect, so
    callers don't have to invent defaults themselves. The shape matches what
    the old `_conditions_for(gov)` helpers returned, with a few new fields the
    v2 schema introduced (temperature_c, salinity_pressure, etc.).

    Supply is computed from the same supply_factor formula `scenario_generator`
    uses (river dependency × iran factor + dam contribution + rainfall buffer),
    so the (demand, supply) pair sits inside the training distribution. This
    matters for the density-based anomaly detector.
    """
    gov_id = gov.get("id", "")
    region = _normalize_region(gov.get("upstream_downstream"))
    sources = str(gov.get("main_water_sources", []))
    depends_tigris = "Tigris" in sources
    depends_euphrates = "Euphrates" in sources
    iran_dependent = gov_id in _IRAN_DEPENDENT

    demand = float(gov.get("estimated_demand_mcm_year") or 1200.0)
    turkey_cut = 7.0
    iran_cut = 5.0 if iran_dependent else 2.0
    rainfall = _REGION_RAINFALL_MM.get(region, 200.0)
    dam_fill = _REGION_DAM_FILL.get(region, 65.0)

    # Mirror scenario_generator._draw_scenario supply construction so a
    # density-based model sees this baseline as part of the normal cluster.
    tigris_flow = _BASE_TIGRIS * (1 - turkey_cut / 100.0) * _REGION_TIGRIS_FRACTION.get(region, 0.8)
    euphrates_flow = _BASE_EUPHRATES * (1 - turkey_cut / 110.0) * _REGION_EUPHRATES_FRACTION.get(region, 0.75)
    river_supply = 0.0
    if depends_tigris:
        river_supply += 0.5 * (tigris_flow / _BASE_TIGRIS)
    if depends_euphrates:
        river_supply += 0.5 * (euphrates_flow / _BASE_EUPHRATES)
    if not (depends_tigris or depends_euphrates):
        river_supply = 0.5  # groundwater / tributary baseline
    iran_term = 1 - (iran_cut / 100.0) if iran_dependent else 1.0
    region_base_mm = _REGION_RAINFALL_MM.get(region, 200.0)
    supply_factor = (
        river_supply * iran_term
        + 0.20 * (dam_fill / 100.0)
        + 0.10 * (rainfall / max(1.0, region_base_mm))
    )
    supply_factor = max(0.15, min(1.4, supply_factor))
    supply = demand * supply_factor * 0.95
    deficit = max(0.0, demand - supply)
    deficit_pct = (deficit / demand * 100.0) if demand else 0.0

    return {
        "region": region,
        "season": _DEFAULT_SEASON,
        "tigris_flow_m3s": tigris_flow,
        "euphrates_flow_m3s": euphrates_flow,
        "dam_fill_percent": dam_fill,
        "rainfall_mm": rainfall,
        "turkey_import_reduction_pct": turkey_cut,
        "iran_import_reduction_pct": iran_cut,
        "demand_mcm": demand,
        "supply_mcm": supply,
        "deficit_pct": deficit_pct,
        "water_quality_index": float(gov.get("water_quality_index_0_100", 60)),
        "depends_on_tigris": depends_tigris,
        "depends_on_euphrates": depends_euphrates,
        "depends_on_iran": iran_dependent,
        # v2 schema additions
        "temperature_c": _REGION_TEMP_C.get(region, 25.0) + 1.0,  # season-2 delta
        "salinity_pressure": _SALINITY_BASE.get(str(gov.get("salinity_risk", "low")), 20.0),
        "population_pressure": _pop_pressure(gov.get("population_estimate")),
        "agriculture_pressure": _agri_pressure_for_region(region),
    }
