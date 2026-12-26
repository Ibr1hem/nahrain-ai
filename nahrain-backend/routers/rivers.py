"""River endpoints."""
from fastapi import APIRouter, HTTPException
from services.data_loader import data_loader
from services.water_balance import calculate_river_flows
from config import BASE_TIGRIS_FLOW_M3S, BASE_EUPHRATES_FLOW_M3S

router = APIRouter()


@router.get("")
def list_rivers():
    return {
        "metadata": data_loader.rivers_raw.get("metadata", {}),
        "rivers": list(data_loader.rivers_by_id.values()),
    }


@router.get("/{river_id}")
def get_river(river_id: str):
    river = data_loader.get_river(river_id)
    if river is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "River not found",
                "error_ar": "النهر غير موجود",
                "code": "RIVER_NOT_FOUND",
                "details": {"requested_id": river_id},
            },
        )
    return river


@router.get("/{river_id}/flow")
def river_flow(river_id: str):
    """Current and baseline flow figures for a river."""
    river = data_loader.get_river(river_id)
    if river is None:
        raise HTTPException(status_code=404, detail={"error": "River not found"})

    baseline = {
        "tigris": BASE_TIGRIS_FLOW_M3S,
        "euphrates": BASE_EUPHRATES_FLOW_M3S,
    }.get(river_id)

    if baseline is None:
        return {
            "river_id": river_id,
            "name_ar": river.get("name_ar"),
            "annual_flow_bcm": river.get("annual_flow_bcm"),
            "note": "Flow data only tracked for main rivers (Tigris/Euphrates).",
        }

    neutral = {
        "turkey_reduction": 0,
        "iran_reduction": 0,
        "rainfall_change": 0,
        "demand_change": 0,
        "quality_change": 0,
        "dam_fill_initial": 70,
    }
    flows = calculate_river_flows(neutral)
    return {
        "river_id": river_id,
        "name_ar": river.get("name_ar"),
        "baseline_m3s": baseline,
        **flows.get(river_id, {}),
        "data_quality": "real_2026_official_statement",
    }
