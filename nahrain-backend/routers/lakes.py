"""Lakes & marshes endpoints."""
from fastapi import APIRouter, HTTPException
from services.data_loader import data_loader

router = APIRouter()
marshes_router = APIRouter()


@router.get("")
def list_lakes():
    return {
        "metadata": data_loader.lakes_raw.get("metadata", {}),
        "lakes": list(data_loader.lakes_by_id.values()),
    }


@router.get("/{lake_id}")
def get_lake(lake_id: str):
    lake = data_loader.get_lake(lake_id) or data_loader.marshes_by_id.get(lake_id)
    if lake is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "Lake/marsh not found",
                "error_ar": "البحيرة أو الهور غير موجود",
                "code": "LAKE_NOT_FOUND",
                "details": {"requested_id": lake_id},
            },
        )
    return lake


@marshes_router.get("")
def list_marshes():
    return {
        "metadata": data_loader.lakes_raw.get("metadata", {}),
        "marshes": list(data_loader.marshes_by_id.values()),
        "notes": data_loader.lakes_raw.get("notes", {}),
    }


@marshes_router.get("/{marsh_id}")
def get_marsh(marsh_id: str):
    marsh = data_loader.marshes_by_id.get(marsh_id)
    if marsh is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "Marsh not found",
                "error_ar": "الهور غير موجود",
                "code": "MARSH_NOT_FOUND",
                "details": {"requested_id": marsh_id},
            },
        )
    return marsh
