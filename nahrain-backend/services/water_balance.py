"""Water balance physics engine."""
from typing import Any
from config import (
    REGION_VULNERABILITY,
    BASE_TIGRIS_FLOW_M3S,
    BASE_EUPHRATES_FLOW_M3S,
    SEASON_FACTORS,
    IRAN_DEPENDENT_GOVS,
)
from .baseline_conditions import baseline_conditions_for
from .risk_calculator import classify_risk, estimate_days_to_risk


# Composite criticality bins used as the ML ground-truth label. These are
# intentionally NOT routed through classify_risk(): the goal is for the ML
# model to learn the multi-factor physics, not memorize a single discrete
# rule. classify_risk() is retained for baseline comparison only.
#
# The cut-offs are calibrated so that recorded present-day conditions give each
# governorate the status in data/governorates.json. Those statuses are the
# project's own estimates, so agreeing with them is not real-world validation.
RISK_BIN_WARNING = 0.04
RISK_BIN_DANGER = 0.25
# Shortage that counts as the most severe. The worst recorded one is 29% (Basra).
SEVERE_SHORTAGE_PCT = 30.0


def _normalize_region(raw: str) -> str:
    """Map governorate `upstream_downstream` field to one of the 4 vulnerability buckets."""
    if not raw:
        return "midstream"
    base = raw.lower().split("_")[0]
    if base in REGION_VULNERABILITY:
        return base
    return "midstream"


# Slider positions that mean "today": no cuts, usual rain, dams at 70%, spring.
_NO_CHANGE: dict[str, float] = {
    "turkey_reduction": 0,
    "iran_reduction": 0,
    "rainfall_change": 0,
    "dam_fill_initial": 70,
}
_NO_CHANGE_SEASON = 2


def _what_if_supply_factor(
    gov: dict[str, Any], params: dict[str, Any], season: int
) -> float:
    """Relative supply under the chosen what-if settings (unitless)."""
    vulnerability = REGION_VULNERABILITY[
        _normalize_region(gov.get("upstream_downstream", "midstream"))
    ]
    turkey_net = params["turkey_reduction"] - params.get("turkey_overflow", 0)
    turkey_factor = 1 - (turkey_net / 100) * vulnerability
    rainfall_factor = 1 + (
        (params["rainfall_change"] + params.get("rainfall_overflow", 0) * 0.6) / 200
    )

    sources = str(gov.get("main_water_sources", []))
    river = 0.0
    if "Tigris" in sources:
        river += 0.4 * turkey_factor
    if "Euphrates" in sources:
        river += 0.4 * turkey_factor
    if river == 0.0:
        river = 0.4  # fed by tributaries, not by the two main rivers

    factor = river * rainfall_factor
    factor += 0.15 * params.get("dam_fill_initial", 70) / 100
    factor += 0.05 * SEASON_FACTORS[season]["rain"] * rainfall_factor

    if gov["id"] in IRAN_DEPENDENT_GOVS:
        iran_net = params["iran_reduction"] - params.get("iran_overflow", 0)
        factor *= 1 - iran_net / 100
    return max(0.05, factor)


def calculate_governorate_balance(
    gov: dict[str, Any], params: dict[str, Any], season: int = 2
) -> dict[str, Any]:
    """Compute water balance for a single governorate.

    Settings are changes from today, so with no changes the result is the
    governorate's recorded supply, demand and quality.
    """
    region = _normalize_region(gov.get("upstream_downstream", "midstream"))
    vulnerability = REGION_VULNERABILITY[region]
    today = baseline_conditions_for(gov)
    season_data = SEASON_FACTORS[season]

    actual_demand = (
        today["demand_mcm"] * season_data["demand"] * (1 + params["demand_change"] / 100)
    )
    actual_supply = (
        today["supply_mcm"]
        * _what_if_supply_factor(gov, params, season)
        / _what_if_supply_factor(gov, _NO_CHANGE, _NO_CHANGE_SEASON)
    )

    deficit = max(0.0, actual_demand - actual_supply)
    deficit_pct = (deficit / actual_demand) * 100 if actual_demand > 0 else 0

    quality = int(today["water_quality_index"])
    quality -= int(params["turkey_reduction"] * 0.3 * vulnerability)
    overflow_stress = (
        params.get("turkey_overflow", 0) * (0.5 if region in {"upstream", "midstream"} else 0.2)
        + params.get("iran_overflow", 0) * (0.4 if gov["id"] in IRAN_DEPENDENT_GOVS else 0.1)
        + params.get("rainfall_overflow", 0) * 0.35
    )
    if overflow_stress > 20:
        quality -= int(min(25, overflow_stress * 0.4))
    quality += int(params.get("quality_change", 0))
    quality = max(10, min(100, quality))

    # Same calibrated score as the trained model, so both screens agree.
    dam_change = params.get("dam_fill_initial", 70) - _NO_CHANGE["dam_fill_initial"]
    status = simulate_scenario(
        {
            **today,
            "season": season,
            "demand_mcm": actual_demand,
            "supply_mcm": actual_supply,
            "water_quality_index": quality,
            "rainfall_mm": today["rainfall_mm"] * (1 + params["rainfall_change"] / 100),
            "dam_fill_percent": max(0.0, min(100.0, today["dam_fill_percent"] + dam_change)),
            "upstream_reduction_turkey_pct": min(
                100.0, today["turkey_import_reduction_pct"] + params["turkey_reduction"]
            ),
            "upstream_reduction_iran_pct": min(
                100.0, today["iran_import_reduction_pct"] + params["iran_reduction"]
            ),
        }
    )["risk_level"]
    # Overflow can create flood hazard even if deficit isn't severe yet.
    if overflow_stress > 35 and region in {"upstream", "midstream"} and deficit_pct < 25 and status == "safe":
        status = "warning"
    days_to_risk = estimate_days_to_risk(status, deficit_pct, vulnerability)

    return {
        "supply_mcm": round(actual_supply, 0),
        "demand_mcm": round(actual_demand, 0),
        "deficit_mcm": round(deficit, 0),
        "deficit_pct": round(deficit_pct, 1),
        "water_quality_index": quality,
        "status": status,
        "days_to_risk": days_to_risk,
    }


def calculate_river_flows(params: dict[str, Any]) -> dict[str, dict[str, float]]:
    """Compute current Tigris and Euphrates flows under simulation params."""
    rainfall_factor = 1 + (
        (params["rainfall_change"] + params.get("rainfall_overflow", 0) * 0.6) / 200
    )
    turkey_net = params["turkey_reduction"] - params.get("turkey_overflow", 0)
    turkey_factor = 1 - (turkey_net / 100)

    tigris_current = BASE_TIGRIS_FLOW_M3S * turkey_factor * rainfall_factor
    euphrates_current = BASE_EUPHRATES_FLOW_M3S * turkey_factor * rainfall_factor

    return {
        "tigris": {
            "flow_m3s_baseline": float(BASE_TIGRIS_FLOW_M3S),
            "flow_m3s_current": round(tigris_current, 1),
            "change_pct": round(
                (tigris_current - BASE_TIGRIS_FLOW_M3S) / BASE_TIGRIS_FLOW_M3S * 100, 1
            ),
        },
        "euphrates": {
            "flow_m3s_baseline": float(BASE_EUPHRATES_FLOW_M3S),
            "flow_m3s_current": round(euphrates_current, 1),
            "change_pct": round(
                (euphrates_current - BASE_EUPHRATES_FLOW_M3S) / BASE_EUPHRATES_FLOW_M3S * 100,
                1,
            ),
        },
    }


def calculate_dam_states(
    dams: list[dict[str, Any]], params: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    """Adjust dam fills from `dam_fill_initial` baseline using params.

    Dams downstream of high-deficit upstream get drained faster.
    """
    rainfall_factor = 1 + (
        (params["rainfall_change"] + params.get("rainfall_overflow", 0) * 0.6) / 200
    )
    initial = params.get("dam_fill_initial", 70)
    overflow_fill = (
        params.get("turkey_overflow", 0) * 0.25
        + params.get("iran_overflow", 0) * 0.15
        + params.get("rainfall_overflow", 0) * 0.35
    )
    out: dict[str, dict[str, Any]] = {}
    for d in dams:
        baseline = d.get("fill_percentage_estimated") or initial
        adjusted = baseline * (0.7 + 0.3 * rainfall_factor)
        adjusted -= params["turkey_reduction"] * 0.4
        adjusted += overflow_fill * 0.5
        adjusted = max(5.0, min(100.0, adjusted))
        if adjusted >= 95:
            status = "spill_risk"
        elif adjusted < 25:
            status = "critical"
        elif adjusted < 50:
            status = "low"
        else:
            status = "operational"
        out[d["id"]] = {"fill_pct": round(adjusted, 1), "status": status}
    return out


def _criticality_to_risk(score: float) -> str:
    if score >= RISK_BIN_DANGER:
        return "danger"
    if score >= RISK_BIN_WARNING:
        return "warning"
    return "safe"


def simulate_scenario(scenario: dict[str, Any]) -> dict[str, Any]:
    """Ground-truth physics simulator for the synthetic digital twin.

    Consumes a scenario produced by `ml.scenario_generator` (or any dict with
    the same schema) and returns the 8 outcome fields used to train the ML
    pipeline. The risk_level here is derived from `criticality_score`, a
    composite of deficit, storage stress, quality stress, supply/demand ratio
    and external dependency — NOT from classify_risk() directly.
    """
    season = int(scenario.get("season", 2))
    region_raw = str(scenario.get("region", "midstream"))
    region = _normalize_region(region_raw)
    vulnerability = REGION_VULNERABILITY[region]

    demand = max(1.0, float(scenario["demand_mcm"]))
    supply = max(0.0, float(scenario["supply_mcm"]))
    rainfall_mm = float(scenario.get("rainfall_mm", 100.0))
    dam_fill = float(scenario.get("dam_fill_percent", 60.0))
    quality = float(scenario.get("water_quality_index", 60.0))
    salinity = float(scenario.get("salinity_pressure", 30.0))
    ext_dep = float(scenario.get("external_dependency_score", 0.5))
    turkey_cut = float(scenario.get("upstream_reduction_turkey_pct", 0.0))
    iran_cut = float(scenario.get("upstream_reduction_iran_pct", 0.0))
    season_data = SEASON_FACTORS[season]

    # --- 30-day vs 90-day deficit horizons ------------------------------
    # The 30-day window reacts mostly to immediate supply/demand; the 90-day
    # window adds inertia from storage and accumulated upstream cuts.
    unmet_demand_mcm = max(0.0, demand - supply)
    base_deficit_pct = (unmet_demand_mcm / demand) * 100.0

    storage_buffer = max(0.0, dam_fill - 15.0) / 100.0  # 0..0.85
    rainfall_relief = min(0.20, rainfall_mm / 2000.0)
    deficit_pct_30d = max(
        0.0,
        base_deficit_pct * (1.0 - 0.35 * storage_buffer - rainfall_relief)
        * season_data["demand"] / 1.2,
    )
    upstream_drag = 0.4 * vulnerability * (turkey_cut + iran_cut * (1 if region in {"downstream", "delta"} else 0.3)) / 100.0
    deficit_pct_90d = max(
        deficit_pct_30d,
        base_deficit_pct * (1.0 + upstream_drag - 0.6 * storage_buffer),
    )

    # --- stress indices (0..1) -----------------------------------------
    storage_stress_index = float(max(0.0, min(1.0, (60.0 - dam_fill) / 60.0)))
    quality_component = max(0.0, (60.0 - quality) / 60.0)
    salinity_component = salinity / 100.0
    water_quality_stress_index = float(
        max(0.0, min(1.0, 0.55 * quality_component + 0.45 * salinity_component))
    )
    supply_demand_ratio = float(max(0.0, min(2.0, supply / demand)))

    # --- composite criticality (0..1) ----------------------------------
    deficit_term = min(1.0, deficit_pct_90d / SEVERE_SHORTAGE_PCT)
    sdr_term = max(0.0, min(1.0, (1.0 - supply_demand_ratio) / (SEVERE_SHORTAGE_PCT / 100.0)))
    ext_term = max(0.0, min(1.0, (ext_dep - 0.4) / 0.6)) * vulnerability
    season_summer_term = 0.10 if season == 3 and region in {"downstream", "delta"} else 0.0

    criticality_score = float(
        max(
            0.0,
            min(
                1.0,
                0.40 * deficit_term
                + 0.20 * storage_stress_index
                + 0.20 * water_quality_stress_index
                + 0.15 * sdr_term
                + 0.05 * ext_term
                + season_summer_term,
            ),
        )
    )

    risk_level = _criticality_to_risk(criticality_score)

    # Baseline comparison only — never used as the training label.
    baseline_classify_risk = classify_risk(
        deficit_pct_90d, quality, region, season, dam_fill / 100.0
    )

    return {
        "deficit_pct_30d": round(deficit_pct_30d, 3),
        "deficit_pct_90d": round(deficit_pct_90d, 3),
        "unmet_demand_mcm": round(unmet_demand_mcm, 3),
        "storage_stress_index": round(storage_stress_index, 4),
        "water_quality_stress_index": round(water_quality_stress_index, 4),
        "supply_demand_ratio": round(supply_demand_ratio, 4),
        "criticality_score": round(criticality_score, 4),
        "risk_level": risk_level,
        "baseline_classify_risk": baseline_classify_risk,
    }


# ---------------------------------------------------------------------------
# Calendar-projected ground-truth helpers
#
# Scenarios are snapshots, but several downstream ML models need 30d / 90d
# projections. These functions deterministically blend the current scenario
# into next-season norms based on `days_ahead` (no randomness), so they can
# serve as labels.
# ---------------------------------------------------------------------------

_NEXT_SEASON = {1: 2, 2: 3, 3: 4, 4: 1}


def _seasonal_demand_factor(season: int) -> float:
    return SEASON_FACTORS[season]["demand"]


def project_demand(scenario: dict[str, Any], days_ahead: int) -> float:
    """Project demand `days_ahead` into the future under seasonal drift.

    `demand_mcm` in the snapshot already encodes the current season's
    multiplier; we strip it, blend into the next-season multiplier by the
    fraction of a quarter we're projecting, and add a small population creep.
    """
    season = int(scenario.get("season", 2))
    next_season = _NEXT_SEASON[season]
    current_factor = _seasonal_demand_factor(season)
    next_factor = _seasonal_demand_factor(next_season)
    blend = min(1.0, max(0.0, days_ahead / 90.0))
    season_factor = (1 - blend) * current_factor + blend * next_factor

    demand_now = float(scenario["demand_mcm"])
    deseasoned = demand_now / current_factor
    pop_pressure = float(scenario.get("population_pressure", 0.5))
    # Population pressure contributes a small monotonic growth over 90 days.
    pop_growth = 1.0 + 0.012 * pop_pressure * (days_ahead / 90.0)
    return deseasoned * season_factor * pop_growth


def project_water_quality(scenario: dict[str, Any], days_ahead: int) -> float:
    """Project WQI `days_ahead` ahead.

    Quality decays under upstream cuts and salinity pressure; rainfall provides
    partial recovery. Decay scales with vulnerability of the region.
    """
    region = _normalize_region(str(scenario.get("region", "midstream")))
    vuln = REGION_VULNERABILITY[region]
    wqi_now = float(scenario.get("water_quality_index", 60.0))
    cuts = (
        float(scenario.get("upstream_reduction_turkey_pct", 0.0))
        + float(scenario.get("upstream_reduction_iran_pct", 0.0))
    ) / 100.0
    salinity = float(scenario.get("salinity_pressure", 30.0)) / 100.0
    rainfall = float(scenario.get("rainfall_mm", 150.0))

    days_norm = days_ahead / 30.0
    decay = (4.0 * cuts * vuln + 5.0 * salinity * vuln) * days_norm
    recovery = min(8.0, rainfall / 60.0) * days_norm * 0.4
    projected = wqi_now - decay + recovery
    return float(max(5.0, min(100.0, projected)))


def salinity_risk_level(salinity_pressure: float) -> str:
    if salinity_pressure >= 65.0:
        return "critical"
    if salinity_pressure >= 45.0:
        return "high"
    if salinity_pressure >= 25.0:
        return "medium"
    return "low"


def demand_pressure_level(projected_demand: float, scenario: dict[str, Any]) -> str:
    """Classify projected vs gov-baseline demand into 4 pressure tiers.

    The snapshot's `demand_mcm` is already seasoned. We strip the current
    season factor to recover a stable governorate baseline, then bin
    `projected / baseline`. Thresholds were picked from the realized scenario
    distribution so all four classes appear with enough support for
    stratified training.
    """
    season = int(scenario.get("season", 2))
    season_factor = SEASON_FACTORS[season]["demand"]
    snapshot_demand = float(scenario.get("demand_mcm", 1.0))
    if season_factor <= 0 or snapshot_demand <= 0:
        return "low"
    gov_baseline = snapshot_demand / season_factor
    if gov_baseline <= 0:
        return "low"
    ratio = projected_demand / gov_baseline
    if ratio >= 1.40:
        return "critical"
    if ratio >= 1.15:
        return "high"
    if ratio >= 0.85:
        return "medium"
    return "low"


def compute_drought_signals(scenario: dict[str, Any]) -> dict[str, Any]:
    """Composite drought signals derived from the scenario.

    Returns a continuous `drought_index` in [0,1] and a categorical
    `drought_level` (normal / moderate / severe / extreme). Designed to be
    distinct from `risk_level` — drought is about rainfall + flow + temperature
    anomalies, not the supply/demand outcome.
    """
    region = _normalize_region(str(scenario.get("region", "midstream")))
    # Region-baseline rainfall by season (loosely matches scenario_generator).
    base_mm = {"upstream": 600, "midstream": 250, "downstream": 130, "delta": 90}[region]
    season = int(scenario.get("season", 2))
    season_rain_factor = {1: 1.6, 2: 1.0, 3: 0.05, 4: 0.5}[season]
    expected_mm = max(5.0, base_mm * season_rain_factor)
    rainfall = float(scenario.get("rainfall_mm", expected_mm))
    rain_deficit = max(0.0, 1.0 - rainfall / expected_mm)  # 0..1

    base_temp = {"upstream": 18.0, "midstream": 24.0, "downstream": 28.0, "delta": 30.0}[region]
    season_temp_delta = {1: -6.0, 2: 1.0, 3: 12.0, 4: 3.0}[season]
    expected_temp = base_temp + season_temp_delta
    temp = float(scenario.get("temperature_c", expected_temp))
    temp_anomaly = max(0.0, min(1.0, (temp - expected_temp) / 8.0))

    # Flow deficit relative to seasonal-baseline flows.
    tigris = float(scenario.get("tigris_flow_m3s", BASE_TIGRIS_FLOW_M3S))
    euph = float(scenario.get("euphrates_flow_m3s", BASE_EUPHRATES_FLOW_M3S))
    flow_def = max(0.0, 1.0 - (tigris / BASE_TIGRIS_FLOW_M3S) * 0.5 - (euph / BASE_EUPHRATES_FLOW_M3S) * 0.5)
    flow_def = min(1.0, flow_def)

    dam_fill = float(scenario.get("dam_fill_percent", 60.0))
    dam_def = max(0.0, (50.0 - dam_fill) / 50.0)
    dam_def = min(1.0, dam_def)

    drought_index = float(
        max(
            0.0,
            min(
                1.0,
                0.40 * rain_deficit
                + 0.30 * flow_def
                + 0.15 * temp_anomaly
                + 0.15 * dam_def,
            ),
        )
    )

    if drought_index >= 0.75:
        level = "extreme"
    elif drought_index >= 0.50:
        level = "severe"
    elif drought_index >= 0.28:
        level = "moderate"
    else:
        level = "normal"

    return {
        "drought_index": round(drought_index, 4),
        "drought_level": level,
        "rainfall_deficit_ratio": round(rain_deficit, 4),
        "flow_deficit_ratio": round(flow_def, 4),
        "temperature_anomaly_norm": round(temp_anomaly, 4),
        "dam_deficit_ratio": round(dam_def, 4),
    }
