"""Simulation tools — wrap the water-balance physics engine for hypothetical scenarios."""
import time
from typing import Any, Optional

from config import SCENARIO_PRESETS
from models.simulation import SimulationParams
from services.consequences import compute_consequences
from services.data_loader import data_loader
from services.recommendation import generate_recommendations
from services.scenarios import scenario_store
from services.water_balance import (
    calculate_dam_states,
    calculate_governorate_balance,
    calculate_river_flows,
)


def _unavailable(reason: str) -> dict[str, Any]:
    return {"status": "unavailable", "reason": reason}


# SimulationParams accepts bounded ranges; clamp so LLM-supplied extremes don't 422.
_CLAMP = {
    "turkey_reduction": (0.0, 50.0),
    "iran_reduction": (0.0, 50.0),
    "turkey_overflow": (0.0, 50.0),
    "iran_overflow": (0.0, 50.0),
    "rainfall_overflow": (0.0, 50.0),
    "rainfall_change": (-60.0, 30.0),
    "demand_change": (-30.0, 50.0),
    "quality_change": (-30.0, 0.0),
    "dam_fill_initial": (30.0, 100.0),
}


def _clamp_params(params: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    clamped = dict(params)
    notes: list[str] = []
    for key, (lo, hi) in _CLAMP.items():
        if key not in clamped:
            continue
        try:
            val = float(clamped[key])
        except (TypeError, ValueError):
            continue
        if val < lo or val > hi:
            clamped[key] = max(lo, min(hi, val))
            notes.append(f"{key} clamped from {val} to {clamped[key]} (allowed range {lo}..{hi})")
    return clamped, notes


def _run(params_dict: dict[str, Any]) -> dict[str, Any]:
    """Compose the simulation. Mirrors routers/simulation._run_simulation."""
    start = time.perf_counter()
    clamped, clamp_notes = _clamp_params(params_dict)
    params = SimulationParams(**clamped).model_dump()
    season = params["season"]

    gov_results: dict[str, dict[str, Any]] = {}
    for gid, gov in data_loader.governorates_by_id.items():
        gov_results[gid] = calculate_governorate_balance(gov, params, season=season)

    rivers = calculate_river_flows(params)
    dams = calculate_dam_states(list(data_loader.dams_by_id.values()), params)

    in_danger = sum(1 for r in gov_results.values() if r["status"] == "danger")
    in_warning = sum(1 for r in gov_results.values() if r["status"] == "warning")
    safe = sum(1 for r in gov_results.values() if r["status"] == "safe")
    total_supply_mcm = sum(r["supply_mcm"] for r in gov_results.values())
    total_demand_mcm = sum(r["demand_mcm"] for r in gov_results.values())
    deficit_mcm = sum(r["deficit_mcm"] for r in gov_results.values())

    summary = {
        "total_supply_bcm": round(total_supply_mcm / 1000, 2),
        "total_demand_bcm": round(total_demand_mcm / 1000, 2),
        "deficit_bcm": round(deficit_mcm / 1000, 2),
        "in_danger": in_danger,
        "in_warning": in_warning,
        "safe": safe,
    }
    recommendations = generate_recommendations(gov_results, params)
    consequences = compute_consequences(
        {"governorates": gov_results, "dams": dams, "summary": summary},
        data_loader.governorates_by_id,
        data_loader.dams_by_id,
    )

    return {
        "status": "ok",
        "computation_time_ms": round((time.perf_counter() - start) * 1000, 1),
        "params": params,
        "clamp_notes": clamp_notes,
        "summary": summary,
        "rivers": rivers,
        "governorates_top_impacted": _top_impacted(gov_results),
        "dams_top_impacted": _top_impacted_dams(dams),
        "recommendations_ar": recommendations,
        "consequences": consequences,
    }


def _top_impacted(gov_results: dict[str, dict[str, Any]], k: int = 5) -> list[dict[str, Any]]:
    rows = [
        {"governorate_id": gid, **r} for gid, r in gov_results.items()
    ]
    rows.sort(key=lambda r: r.get("deficit_pct") or 0, reverse=True)
    return rows[:k]


def _top_impacted_dams(dams: dict[str, dict[str, Any]], k: int = 5) -> list[dict[str, Any]]:
    rows = [{"dam_id": did, **r} for did, r in dams.items()]
    rows.sort(key=lambda r: r.get("fill_pct") or 100)
    return rows[:k]


def run_inflow_reduction_scenario(
    river: Optional[str] = None,
    reduction_percent: Optional[float] = None,
    iran_reduction_percent: Optional[float] = None,
) -> dict[str, Any]:
    if reduction_percent is None and iran_reduction_percent is None:
        return _unavailable("reduction_percent (or iran_reduction_percent) is required")

    river_lower = (river or "").lower()
    params: dict[str, Any] = {
        "turkey_reduction": 0,
        "iran_reduction": 0,
        "rainfall_change": 0,
        "demand_change": 0,
        "quality_change": 0,
    }
    if iran_reduction_percent is not None:
        params["iran_reduction"] = float(iran_reduction_percent)
    if reduction_percent is not None:
        if "euph" in river_lower or "فرات" in river_lower:
            params["turkey_reduction"] = float(reduction_percent)
        elif "tigris" in river_lower or "دجلة" in river_lower:
            params["turkey_reduction"] = float(reduction_percent)
        else:
            # Reduction without a named river -> treat as a turkey-side (upstream) cut.
            params["turkey_reduction"] = float(reduction_percent)

    out = _run(params)
    out["scenario"] = {"type": "inflow_reduction", "river": river or "tigris/euphrates"}
    return out


def run_rainfall_decrease_scenario(
    rainfall_change_percent: Optional[float] = None,
) -> dict[str, Any]:
    if rainfall_change_percent is None:
        return _unavailable("rainfall_change_percent is required")
    # Negative means decrease. Accept either sign convention from the LLM.
    value = float(rainfall_change_percent)
    if value > 0:
        value = -value
    params = {
        "turkey_reduction": 0,
        "iran_reduction": 0,
        "rainfall_change": value,
        "demand_change": 0,
        "quality_change": 0,
    }
    out = _run(params)
    out["scenario"] = {"type": "rainfall_decrease", "rainfall_change": value}
    return out


def run_consumption_increase_scenario(
    demand_change_percent: Optional[float] = None,
) -> dict[str, Any]:
    if demand_change_percent is None:
        return _unavailable("demand_change_percent is required")
    value = float(demand_change_percent)
    if value < 0:
        value = -value
    params = {
        "turkey_reduction": 0,
        "iran_reduction": 0,
        "rainfall_change": 0,
        "demand_change": value,
        "quality_change": 0,
    }
    out = _run(params)
    out["scenario"] = {"type": "consumption_increase", "demand_change": value}
    return out


def run_water_quality_deterioration_scenario(
    quality_change: Optional[float] = None,
) -> dict[str, Any]:
    if quality_change is None:
        return _unavailable("quality_change is required (negative = worse)")
    value = float(quality_change)
    if value > 0:
        value = -value
    params = {
        "turkey_reduction": 0,
        "iran_reduction": 0,
        "rainfall_change": 0,
        "demand_change": 0,
        "quality_change": value,
    }
    out = _run(params)
    out["scenario"] = {"type": "water_quality_deterioration", "quality_change": value}
    return out


def run_custom_water_scenario(
    turkey_reduction: float = 0,
    iran_reduction: float = 0,
    rainfall_change: float = 0,
    demand_change: float = 0,
    quality_change: float = 0,
    dam_fill_initial: float = 70,
    season: int = 2,
    **_ignored: Any,
) -> dict[str, Any]:
    params = {
        "turkey_reduction": float(turkey_reduction),
        "iran_reduction": float(iran_reduction),
        "rainfall_change": float(rainfall_change),
        "demand_change": float(demand_change),
        "quality_change": float(quality_change),
        "dam_fill_initial": float(dam_fill_initial),
        "season": int(season),
    }
    out = _run(params)
    out["scenario"] = {"type": "custom", **params}
    return out


# ----- preset + persistence tools -----


def list_scenario_presets() -> dict[str, Any]:
    """Names of pre-configured 'what-if' presets the assistant can load."""
    return {
        "status": "ok",
        "presets": [
            {"id": pid, "params": params}
            for pid, params in SCENARIO_PRESETS.items()
        ],
        "note": "These are canned baselines (e.g. drought_2025, iran_cuts_diyala). Load with runScenarioPreset.",
    }


def run_scenario_preset(preset_id: Optional[str] = None) -> dict[str, Any]:
    if not preset_id:
        return _unavailable("preset_id is required")
    preset = SCENARIO_PRESETS.get(preset_id)
    if preset is None:
        return _unavailable(
            f"Unknown preset {preset_id!r}. Available: {list(SCENARIO_PRESETS.keys())}"
        )
    out = _run(dict(preset))
    out["scenario"] = {"type": "preset", "preset_id": preset_id, **preset}
    return out


def list_saved_scenarios() -> dict[str, Any]:
    items = scenario_store.list()
    return {
        "status": "ok",
        "saved": [
            {
                "id": s["id"],
                "name": s.get("name"),
                "params": s.get("params"),
                "created_at": s.get("created_at"),
                "headline_ar": s.get("consequences_headline"),
            }
            for s in items
        ],
        "count": len(items),
        "note": "User-saved scenario snapshots. Use the params to re-run, do not invent.",
    }


def save_scenario_result(
    name: Optional[str] = None,
    params: Optional[dict[str, Any]] = None,
    summary: Optional[dict[str, Any]] = None,
    consequences_headline: Optional[str] = None,
) -> dict[str, Any]:
    if not name or not params:
        return _unavailable("name and params are required")
    clamped, _ = _clamp_params(dict(params))
    payload = scenario_store.create(
        name=name,
        params=clamped,
        summary=summary or {},
        consequences={"headline_ar": consequences_headline} if consequences_headline else None,
    )
    return {
        "status": "ok",
        "id": payload["id"],
        "name": payload.get("name"),
        "created_at": payload.get("created_at"),
        "note": "Saved as a scenario snapshot. Not used as truth; users can re-run later.",
    }
