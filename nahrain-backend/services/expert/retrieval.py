"""Pull live facts from every subsystem for the expert to quote.

The retrieval layer never invents data — it returns dicts of facts (with
source tags) and lets the generator decide which ones to use in the prose.
"""
import logging
from typing import Any, Optional

from services.data_loader import data_loader
from services.ml_predictor import ml_predictor
from services.weather import weather_service
from config import BASE_TIGRIS_FLOW_M3S, BASE_EUPHRATES_FLOW_M3S

logger = logging.getLogger(__name__)


async def retrieve_for(
    intent: str,
    entities: dict[str, list[str]],
    topics: list[str],
) -> dict[str, Any]:
    """Pull every fact the generator may need into a single dict."""
    facts: dict[str, Any] = {"sources": []}

    gov_ids = entities.get("governorate", []) or []
    dam_ids = entities.get("dam", []) or []
    river_ids = entities.get("river", []) or []
    countries = entities.get("country", []) or []

    # --- Governorate facts ---
    if gov_ids:
        facts["governorates"] = {}
        for gid in gov_ids:
            gov = data_loader.get_governorate(gid)
            if not gov:
                continue
            facts["governorates"][gid] = _gov_facts(gov)
        facts["sources"].append("بيانات النظام")

    # --- Dam facts ---
    if dam_ids:
        facts["dams"] = {}
        for did in dam_ids:
            dam = data_loader.get_dam(did)
            if not dam:
                continue
            facts["dams"][did] = _dam_facts(dam)
        facts["sources"].append("قاعدة بيانات السدود")

    # --- River facts ---
    if river_ids or intent in ("current_flow", "water_sources"):
        facts["rivers"] = {}
        for rid in river_ids or ["tigris", "euphrates"]:
            r = data_loader.get_river(rid)
            if not r:
                continue
            facts["rivers"][rid] = _river_facts(r)
        if facts["rivers"]:
            facts["sources"].append("FAO / USGS / وزارة الموارد المائية")

    # --- Country / external dependency ---
    if countries or intent == "water_sources":
        facts["external_sources"] = _external_facts(countries)
        facts["sources"].append("ESCWA / Fanack Water")

    # --- Weather ---
    if intent == "weather_query" or "rain" in topics or "storm" in topics:
        try:
            snapshot = await weather_service.fetch_all()
            facts["weather"] = _weather_facts(snapshot, gov_ids)
            facts["sources"].append("WeatherAPI.com")
        except Exception as e:
            logger.warning("Weather lookup failed: %s", e)

    # --- ML predictions ---
    if intent in ("risk_explanation", "forecast", "recommendation"):
        if gov_ids and ml_predictor.risk_model is not None:
            facts["ml_predictions"] = {}
            for gid in gov_ids:
                pred = _predict_for_gov(gid)
                if pred:
                    facts["ml_predictions"][gid] = pred
            if facts["ml_predictions"]:
                facts["sources"].append("نموذج XGBoost المحلي")

        if intent == "forecast" and ml_predictor.flow_models:
            facts["flow_forecasts"] = {}
            for rid in river_ids or ["tigris", "euphrates"]:
                try:
                    f = ml_predictor.forecast_flow(rid, days=7)
                    if not f.get("error"):
                        facts["flow_forecasts"][rid] = f
                except Exception:
                    pass
            if facts["flow_forecasts"]:
                facts["sources"].append("نموذج التنبؤ بالتدفق")

    # --- National summary (general status / general fallback) ---
    if intent in ("general_status", "general") or not gov_ids:
        facts["national"] = _national_facts()
        facts["sources"].append("ملخص النظام")

    # Deduplicate sources while preserving order.
    seen = set()
    facts["sources"] = [s for s in facts["sources"] if not (s in seen or seen.add(s))]
    return facts


def _gov_facts(gov: dict[str, Any]) -> dict[str, Any]:
    demand = gov.get("estimated_demand_mcm_year", 0) or 0
    deficit = gov.get("estimated_deficit_mcm_year", 0) or 0
    deficit_pct = (deficit / demand * 100) if demand else 0
    return {
        "id": gov["id"],
        "name_ar": gov["name_ar"],
        "name_en": gov["name_en"],
        "status": gov.get("status"),
        "region": gov.get("region"),
        "population": gov.get("population_estimate"),
        "main_water_sources": gov.get("main_water_sources", []),
        "demand_mcm_year": demand,
        "supply_mcm_year": gov.get("estimated_supply_mcm_year"),
        "deficit_mcm_year": deficit,
        "deficit_pct": round(deficit_pct, 1),
        "water_quality_index": gov.get("water_quality_index_0_100"),
        "salinity_risk": gov.get("salinity_risk"),
        "main_risks": gov.get("main_risks", []),
        "days_to_risk": gov.get("days_to_risk_estimated"),
        "sector_demand_percent": gov.get("sector_demand_percent", {}),
        "upstream_downstream": gov.get("upstream_downstream"),
        "dams_in_governorate": gov.get("dams_in_governorate", []),
    }


def _dam_facts(dam: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": dam["id"],
        "name_ar": dam.get("name_ar"),
        "name_en": dam.get("name_en"),
        "river": dam.get("river"),
        "river_ar": dam.get("river_ar"),
        "total_capacity_bcm": dam.get("total_capacity_bcm"),
        "current_storage_bcm_estimated": dam.get("current_storage_bcm_estimated"),
        "fill_percentage_estimated": dam.get("fill_percentage_estimated"),
        "hydropower_mw": dam.get("hydropower_mw"),
        "year_completed": dam.get("year_completed"),
        "status": dam.get("status"),
        "downstream_governorates": dam.get("downstream_governorates", []),
        "known_risks": dam.get("known_risks", []),
        "note": dam.get("note"),
    }


def _river_facts(river: dict[str, Any]) -> dict[str, Any]:
    avg = river.get("average_discharge_at_entry_m3s") or river.get(
        "average_discharge_at_syrian_border_m3s"
    )
    current_m3s = None
    if isinstance(avg, dict):
        current_m3s = avg.get("current_2026") or avg.get("typical_range", [None])[-1]
    return {
        "id": river["id"],
        "name_ar": river.get("name_ar"),
        "name_en": river.get("name_en"),
        "type": river.get("type"),
        "length_km": river.get("total_length_km"),
        "length_in_iraq_km": river.get("length_in_iraq_km"),
        "annual_flow_bcm": river.get("annual_flow_bcm")
        or river.get("annual_flow_at_entry_bcm")
        or river.get("annual_flow_bcm_from_iran"),
        "source_country": river.get("source", {}).get("country")
        if isinstance(river.get("source"), dict)
        else river.get("source_country"),
        "current_m3s": current_m3s,
        "main_risks": river.get("main_risks", []),
        "dams": river.get("dams", []),
        "current_status": river.get("current_status"),
    }


def _external_facts(countries: list[str]) -> dict[str, Any]:
    raw = data_loader.water_sources_raw or {}
    summary = raw.get("dependency_summary", {}) or {}
    by_country = {}
    for src in raw.get("external_sources", []):
        c = src.get("source_country")
        if countries and c not in countries:
            continue
        inflow = src.get("annual_inflow_bcm")
        if isinstance(inflow, dict):
            total = inflow.get("total")
        else:
            total = inflow or src.get("annual_inflow_bcm_total")
        by_country[c] = {
            "annual_inflow_bcm": total,
            "percentage_of_iraq_total_surface_water": src.get(
                "percentage_of_iraq_total_surface_water"
            ),
            "rivers_affected": src.get("rivers_affected", []),
            "current_status_2026": src.get("current_status_2026"),
            "infrastructure_threat": src.get("infrastructure_threat"),
        }
    return {
        "by_country": by_country,
        "external_pct": summary.get("external_dependency_percent"),
        "total_bcm": summary.get("iraq_total_estimated_surface_water_bcm_year"),
    }


def _weather_facts(snapshot: dict, gov_ids: list[str]) -> dict[str, Any]:
    by_gov = snapshot.get("by_governorate", {}) or {}
    summary = snapshot.get("summary", {}) or {}
    out: dict[str, Any] = {"summary": summary}
    if gov_ids:
        for gid in gov_ids:
            if gid in by_gov:
                out.setdefault("by_governorate", {})[gid] = by_gov[gid]
    return out


def _predict_for_gov(gov_id: str) -> Optional[dict[str, Any]]:
    gov = data_loader.get_governorate(gov_id)
    if not gov:
        return None
    region = (gov.get("upstream_downstream") or "midstream").split("_")[0]
    demand = gov["estimated_demand_mcm_year"]
    deficit = gov["estimated_deficit_mcm_year"]
    deficit_pct = (deficit / demand * 100) if demand else 0
    sources = str(gov.get("main_water_sources", []))
    conditions = {
        "region": region,
        "season": 2,
        "tigris_flow_m3s": BASE_TIGRIS_FLOW_M3S,
        "euphrates_flow_m3s": BASE_EUPHRATES_FLOW_M3S,
        "dam_fill_percent": 70,
        "rainfall_mm": 250,
        "turkey_import_reduction_pct": 0,
        "iran_import_reduction_pct": 0,
        "demand_mcm": demand,
        "supply_mcm": gov["estimated_supply_mcm_year"],
        "deficit_pct": deficit_pct,
        "water_quality_index": gov["water_quality_index_0_100"],
        "depends_on_tigris": "Tigris" in sources,
        "depends_on_euphrates": "Euphrates" in sources,
        "depends_on_iran": gov_id in ("diyala", "wasit", "maysan", "basra"),
    }
    try:
        return ml_predictor.predict_risk(gov_id, conditions)
    except Exception:
        return None


def _national_facts() -> dict[str, Any]:
    govs = list(data_loader.governorates_by_id.values())
    dams = list(data_loader.dams_by_id.values())
    in_danger = sum(1 for g in govs if g["status"] == "danger")
    in_warning = sum(1 for g in govs if g["status"] == "warning")
    safe = sum(1 for g in govs if g["status"] == "safe")
    avg_fill = sum(d["fill_percentage_estimated"] for d in dams if "fill_percentage_estimated" in d) / max(
        1, sum(1 for d in dams if "fill_percentage_estimated" in d)
    )
    summary = data_loader.governorates_raw.get("summary", {}) or {}
    return {
        "in_danger": in_danger,
        "in_warning": in_warning,
        "safe": safe,
        "avg_dam_fill_pct": round(avg_fill, 1),
        "total_population": summary.get("total_population"),
        "total_demand_mcm_year": summary.get("total_estimated_demand_mcm_year"),
        "total_deficit_mcm_year": summary.get("total_estimated_deficit_mcm_year"),
        "most_critical": summary.get("most_critical"),
    }
