"""Platform data tools — read from existing data_loader and JSON sources only."""
import logging
from typing import Any, Optional

from services.data_loader import data_loader
from services.weather import rainfall_change_pct_for_gov, weather_service

from ._resolve import resolve_dam_id, resolve_governorate_id, resolve_river_id

logger = logging.getLogger(__name__)


def _unavailable(reason: str) -> dict[str, Any]:
    return {"status": "unavailable", "reason": reason}


def get_governorate_status(governorate_name: Optional[str] = None) -> dict[str, Any]:
    gov_id = resolve_governorate_id(governorate_name)
    if gov_id is None:
        return _unavailable(f"Unknown governorate: {governorate_name!r}")
    gov = data_loader.get_governorate(gov_id)
    if gov is None:
        return _unavailable(f"Governorate {gov_id!r} not loaded")
    return {
        "status": "ok",
        "governorate_id": gov_id,
        "name_en": gov.get("name_en"),
        "name_ar": gov.get("name_ar"),
        "region": gov.get("upstream_downstream"),
        "main_water_sources": gov.get("main_water_sources"),
        "estimated_demand_mcm_year": gov.get("estimated_demand_mcm_year"),
        "estimated_supply_mcm_year": gov.get("estimated_supply_mcm_year"),
        "estimated_deficit_mcm_year": gov.get("estimated_deficit_mcm_year"),
        "water_quality_index_0_100": gov.get("water_quality_index_0_100"),
        "current_status_stored": gov.get("status"),
        "days_to_risk_estimated": gov.get("days_to_risk_estimated"),
        "data_quality_note": "Baseline values from FAO/ESCWA/academic sources; not a live sensor reading.",
    }


def get_river_status(river_name: Optional[str] = None) -> dict[str, Any]:
    river_id = resolve_river_id(river_name)
    if river_id is None:
        return _unavailable(f"Unknown river: {river_name!r}")
    river = data_loader.get_river(river_id)
    if river is None:
        return _unavailable(f"River {river_id!r} not loaded")
    return {"status": "ok", "river_id": river_id, **river}


def get_dam_status(dam_name: Optional[str] = None) -> dict[str, Any]:
    dam_id = resolve_dam_id(dam_name)
    if dam_id is None:
        return _unavailable(f"Unknown dam: {dam_name!r}")
    dam = data_loader.get_dam(dam_id)
    if dam is None:
        return _unavailable(f"Dam {dam_id!r} not loaded")
    return {"status": "ok", "dam_id": dam_id, **dam}


def get_water_quality(location: Optional[str] = None) -> dict[str, Any]:
    gov_id = resolve_governorate_id(location)
    if gov_id is None:
        return _unavailable(
            f"No water-quality reading available for {location!r}. "
            "Only governorate-level baselines exist."
        )
    gov = data_loader.get_governorate(gov_id)
    if gov is None or gov.get("water_quality_index_0_100") is None:
        return _unavailable(f"No water-quality reading stored for {gov_id!r}")
    return {
        "status": "ok",
        "governorate_id": gov_id,
        "water_quality_index_0_100": gov.get("water_quality_index_0_100"),
        "scale_note": "0-100 composite index; higher is better. Baseline value, not a live reading.",
    }


def get_salinity(location: Optional[str] = None) -> dict[str, Any]:
    """Salinity tier from the v2 water-quality model.

    No live salinity sensor data exists, so we return the synthetic-twin
    salinity_risk_level for the governorate's baseline conditions plus the
    physics-based fallback (so the LLM sees both and can flag uncertainty).
    """
    # Local import: avoids a hard dependency on ml_predictor at module load.
    from services.ai.tools.ml import predict_governorate_water_quality

    r = predict_governorate_water_quality(location)
    if r.get("status") != "ok":
        return r  # already an unavailable() dict
    return {
        "status": "ok",
        "governorate_id": r["governorate_id"],
        "salinity_risk_level": r.get("salinity_risk_level"),
        "water_quality_stress_index": r.get("water_quality_stress_index"),
        "predicted_wqi_30d": r.get("predicted_wqi_30d"),
        "source": "synthetic_digital_twin (no live salinity sensor)",
        "model": r.get("model"),
    }


async def get_rainfall(region: Optional[str] = None) -> dict[str, Any]:
    """Live rainfall from WeatherAPI for a governorate (cached upstream by weather_service)."""
    gov_id = resolve_governorate_id(region)
    if gov_id is None:
        return _unavailable(
            f"Could not resolve {region!r} to a governorate. "
            "Live rainfall is only available per governorate."
        )
    try:
        state = await weather_service.fetch_governorate(gov_id)
    except Exception as e:
        logger.warning("Live rainfall fetch crashed for %s: %s", gov_id, e)
        return _unavailable(f"Live weather fetch failed for {gov_id}: {e}")

    if state is None:
        return _unavailable(f"No live weather record for {gov_id!r}")
    if not state.get("available"):
        return _unavailable(
            f"WeatherAPI did not return a usable reading for {gov_id!r}: "
            f"{state.get('error') or 'unknown error'}"
        )

    return {
        "status": "ok",
        "governorate_id": gov_id,
        "live_reading": {
            "precip_mm_per_hour": state.get("precip_mm"),
            "category": state.get("category"),
            "intensity": state.get("intensity"),
            "humidity": state.get("humidity"),
            "temp_c": state.get("temp_c"),
            "condition_text": state.get("condition_text"),
            "fetched_at": state.get("fetched_at"),
        },
        "rainfall_change_pct_vs_climatology": round(
            rainfall_change_pct_for_gov(state), 1
        ),
        "source": "WeatherAPI.com (live, cached)",
    }


def get_consumption(governorate_name: Optional[str] = None) -> dict[str, Any]:
    gov_id = resolve_governorate_id(governorate_name)
    if gov_id is None:
        return _unavailable(f"Unknown governorate: {governorate_name!r}")
    gov = data_loader.get_governorate(gov_id)
    if gov is None:
        return _unavailable(f"Governorate {gov_id!r} not loaded")
    return {
        "status": "ok",
        "governorate_id": gov_id,
        "estimated_demand_mcm_year": gov.get("estimated_demand_mcm_year"),
        "estimated_supply_mcm_year": gov.get("estimated_supply_mcm_year"),
        "estimated_deficit_mcm_year": gov.get("estimated_deficit_mcm_year"),
        "note": "Annual estimates aggregated from baseline sources, not real-time meter data.",
    }


def get_system_overview() -> dict[str, Any]:
    govs = list(data_loader.governorates_by_id.values())
    if not govs:
        return _unavailable("Governorate data not loaded")

    by_status: dict[str, int] = {"safe": 0, "warning": 0, "danger": 0}
    for g in govs:
        s = g.get("status") or "warning"
        by_status[s] = by_status.get(s, 0) + 1

    return {
        "status": "ok",
        "counts": {
            "governorates": len(govs),
            "rivers": len(data_loader.rivers_by_id),
            "dams": len(data_loader.dams_by_id),
            "lakes": len(data_loader.lakes_by_id),
            "marshes": len(data_loader.marshes_by_id),
        },
        "governorate_status_breakdown": by_status,
        "note": "Stored baseline statuses, not a live simulation result.",
    }
