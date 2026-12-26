"""Scenarios CRUD — user-saved simulator snapshots."""
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from services.scenarios import scenario_store

router = APIRouter()


class ScenarioCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    params: dict[str, Any]
    summary: Optional[dict[str, Any]] = None
    consequences: Optional[dict[str, Any]] = None


@router.get("")
def list_scenarios():
    items = scenario_store.list()
    return {"count": len(items), "scenarios": items}


@router.post("")
def create_scenario(payload: ScenarioCreate):
    scenario = scenario_store.create(
        name=payload.name,
        params=payload.params,
        summary=payload.summary,
        consequences=payload.consequences,
    )
    return scenario


@router.get("/{scenario_id}")
def get_scenario(scenario_id: str):
    scenario = scenario_store.get(scenario_id)
    if scenario is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "Scenario not found",
                "error_ar": "السيناريو غير موجود",
                "code": "SCENARIO_NOT_FOUND",
            },
        )
    return scenario


@router.delete("/{scenario_id}")
def delete_scenario(scenario_id: str):
    if not scenario_store.delete(scenario_id):
        raise HTTPException(
            status_code=404,
            detail={
                "error": "Scenario not found",
                "error_ar": "السيناريو غير موجود",
                "code": "SCENARIO_NOT_FOUND",
            },
        )
    return {"deleted": True, "id": scenario_id}
