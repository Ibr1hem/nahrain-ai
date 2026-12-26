"""Water source endpoints."""
from fastapi import APIRouter
from services.data_loader import data_loader

router = APIRouter()


@router.get("")
def list_water_sources():
    return data_loader.water_sources_raw


@router.get("/dependencies")
def dependencies():
    """Compact view of Iraq's external water dependency."""
    raw = data_loader.water_sources_raw
    summary = raw.get("dependency_summary", {})
    by_country = {}
    for src in raw.get("external_sources", []):
        country = src.get("source_country", "unknown")
        inflow = src.get("annual_inflow_bcm")
        if isinstance(inflow, dict):
            total = inflow.get("total")
        else:
            total = inflow or src.get("annual_inflow_bcm_total")
        by_country[country] = {
            "annual_inflow_bcm": total,
            "percentage_of_iraq_total_surface_water": src.get(
                "percentage_of_iraq_total_surface_water"
            ),
            "rivers_affected": src.get("rivers_affected", []),
        }
    return {
        "iraq_total_bcm": summary.get("iraq_total_estimated_surface_water_bcm_year"),
        "external_pct": summary.get("external_dependency_percent"),
        "internal_pct": summary.get("iraq_internal_renewable_percent"),
        "by_country": by_country,
        "key_message_ar": summary.get("key_message_ar"),
        "key_message_en": summary.get("key_message_en"),
    }
