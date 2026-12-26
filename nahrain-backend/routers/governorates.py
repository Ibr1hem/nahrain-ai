"""Governorate endpoints."""
from fastapi import APIRouter, HTTPException
from services.data_loader import data_loader

router = APIRouter()


@router.get("")
def list_governorates():
    return {
        "metadata": data_loader.governorates_raw.get("metadata", {}),
        "governorates": list(data_loader.governorates_by_id.values()),
        "summary": data_loader.governorates_raw.get("summary", {}),
    }


@router.get("/{gov_id}")
def get_governorate(gov_id: str):
    gov = data_loader.get_governorate(gov_id)
    if gov is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "Governorate not found",
                "error_ar": "المحافظة غير موجودة",
                "code": "GOV_NOT_FOUND",
                "details": {"requested_id": gov_id},
            },
        )
    return gov


@router.get("/{gov_id}/risk")
def governorate_risk(gov_id: str):
    """Current risk assessment from baseline data (ML predictor returns deeper analysis)."""
    gov = data_loader.get_governorate(gov_id)
    if gov is None:
        raise HTTPException(status_code=404, detail={"error": "Governorate not found"})

    deficit = gov["estimated_deficit_mcm_year"]
    demand = gov["estimated_demand_mcm_year"]
    deficit_pct = (deficit / demand * 100) if demand > 0 else 0
    return {
        "governorate_id": gov_id,
        "name_ar": gov["name_ar"],
        "name_en": gov["name_en"],
        "status": gov["status"],
        "deficit_mcm_year": deficit,
        "deficit_pct": round(deficit_pct, 1),
        "water_quality_index": gov["water_quality_index_0_100"],
        "salinity_risk": gov["salinity_risk"],
        "days_to_risk": gov.get("days_to_risk_estimated"),
        "main_risks": gov.get("main_risks", []),
    }


@router.get("/{gov_id}/dependencies")
def governorate_dependencies(gov_id: str):
    """Dams, rivers, and external sources this governorate depends on."""
    gov = data_loader.get_governorate(gov_id)
    if gov is None:
        raise HTTPException(status_code=404, detail={"error": "Governorate not found"})

    sources = gov.get("main_water_sources", [])

    matching_rivers = []
    for r in data_loader.rivers_by_id.values():
        name_en = r.get("name_en", "")
        if any(name_en in s for s in sources):
            matching_rivers.append({"id": r["id"], "name_ar": r.get("name_ar")})

    own_dams = [
        {"id": did, "name_ar": data_loader.dams_by_id[did].get("name_ar")}
        for did in gov.get("dams_in_governorate", [])
        if did in data_loader.dams_by_id
    ]

    upstream_dams = []
    for d in data_loader.dams_by_id.values():
        if gov.get("name_en") in d.get("downstream_governorates", []) or gov.get(
            "name_en", ""
        ).replace(" ", "_") in d.get("downstream_governorates", []):
            upstream_dams.append({"id": d["id"], "name_ar": d.get("name_ar")})

    return {
        "governorate_id": gov_id,
        "main_water_sources": sources,
        "rivers": matching_rivers,
        "own_dams": own_dams,
        "upstream_dams": upstream_dams,
    }
