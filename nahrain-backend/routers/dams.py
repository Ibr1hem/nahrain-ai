"""Dam endpoints."""
from fastapi import APIRouter, HTTPException
from services.data_loader import data_loader

router = APIRouter()


@router.get("")
def list_dams():
    return {
        "metadata": data_loader.dams_raw.get("metadata", {}),
        "dams": list(data_loader.dams_by_id.values()),
    }


@router.get("/by-river/{river_id}")
def dams_by_river(river_id: str):
    dams = data_loader.dams_by_river(river_id)
    return {"river_id": river_id, "count": len(dams), "dams": dams}


@router.get("/by-governorate/{gov_id}")
def dams_by_governorate(gov_id: str):
    if data_loader.get_governorate(gov_id) is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "Governorate not found",
                "error_ar": "المحافظة غير موجودة",
                "code": "GOV_NOT_FOUND",
                "details": {"requested_id": gov_id},
            },
        )
    dams = data_loader.dams_by_governorate(gov_id)
    return {"governorate_id": gov_id, "count": len(dams), "dams": dams}


@router.get("/{dam_id}")
def get_dam(dam_id: str):
    dam = data_loader.get_dam(dam_id)
    if dam is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "Dam not found",
                "error_ar": "السد غير موجود",
                "code": "DAM_NOT_FOUND",
                "details": {"requested_id": dam_id},
            },
        )
    return dam
