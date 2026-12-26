"""Dashboard and stats schemas."""
from typing import Any, Optional
from pydantic import BaseModel


class AlertItem(BaseModel):
    severity: str
    governorate_id: Optional[str] = None
    title_ar: str
    title_en: str
    deficit_pct: Optional[float] = None
    days_to_risk: Optional[int] = None


class TopRisk(BaseModel):
    governorate: str
    name_ar: str
    name_en: str
    deficit_pct: float
    days_to_risk: Optional[int]


class DashboardKPIs(BaseModel):
    total_water_available_bcm: float
    governorates_in_danger: int
    governorates_in_warning: int
    governorates_safe: int
    avg_dam_fill_pct: float
    active_alerts_count: int
    external_dependency_pct: float


class DashboardStats(BaseModel):
    timestamp: str
    kpis: DashboardKPIs
    top_risks: list[TopRisk]
    top_recommendation: str


class RegionStats(BaseModel):
    region: str
    governorates: int
    total_demand_mcm: float
    total_supply_mcm: float
    total_deficit_mcm: float
    in_danger: int
    in_warning: int
    safe: int
    avg_quality: float


class AlertsResponse(BaseModel):
    alerts: list[AlertItem]
    count: int


class RegionStatsResponse(BaseModel):
    regions: list[RegionStats]
