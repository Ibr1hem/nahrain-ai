"""Governorate schemas."""
from typing import Any, Optional
from pydantic import BaseModel


class Governorate(BaseModel):
    model_config = {"extra": "allow"}

    id: str
    name_ar: str
    name_en: str
    region: str
    population_estimate: int
    centroid: dict[str, float]
    main_water_sources: list[str] = []
    upstream_downstream: str
    dams_in_governorate: list[str] = []
    estimated_demand_mcm_year: float
    estimated_supply_mcm_year: float
    estimated_deficit_mcm_year: float
    water_quality_index_0_100: int
    salinity_risk: str
    main_risks: list[str] = []
    sector_demand_percent: dict[str, float] = {}
    status: str
    days_to_risk_estimated: Optional[int] = None
    priority: Optional[str] = None


class GovernoratesResponse(BaseModel):
    metadata: dict[str, Any]
    governorates: list[Governorate]
    summary: dict[str, Any]


class GovernorateRisk(BaseModel):
    governorate_id: str
    name_ar: str
    name_en: str
    status: str
    deficit_pct: float
    water_quality_index: int
    days_to_risk: Optional[int]
    main_risks: list[str]
