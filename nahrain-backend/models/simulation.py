"""Simulation schemas."""
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class SimulationParams(BaseModel):
    turkey_reduction: float = Field(0, ge=0, le=50, description="% reduction in Turkey releases")
    iran_reduction: float = Field(0, ge=0, le=50, description="% reduction in Iran releases")
    turkey_overflow: float = Field(0, ge=0, le=50, description="% extra Turkey releases (flood scenario)")
    iran_overflow: float = Field(0, ge=0, le=50, description="% extra Iran/Karun inflows (flood scenario)")
    rainfall_overflow: float = Field(0, ge=0, le=50, description="% extra local rainfall surge")
    rainfall_change: float = Field(0, ge=-60, le=30, description="% change in rainfall")
    demand_change: float = Field(0, ge=-30, le=50, description="% change in demand")
    quality_change: float = Field(0, ge=-30, le=0, description="% change in water quality")
    dam_fill_initial: float = Field(70, ge=30, le=100, description="Initial dam fill %")
    season: int = Field(2, ge=1, le=4, description="1=winter,2=spring,3=summer,4=autumn")
    use_real_weather: bool = Field(
        False, description="When true, override rainfall_change with WeatherAPI live data per gov"
    )


class ScenarioRequest(BaseModel):
    type: Literal["load_scenario"] = "load_scenario"
    scenario_id: Literal["drought_2025", "normal_year", "iran_cuts_diyala"]


class UpdateMessage(BaseModel):
    type: Literal["update"] = "update"
    params: SimulationParams


class GovernorateSimResult(BaseModel):
    status: str
    supply_mcm: float
    demand_mcm: float
    deficit_mcm: float
    deficit_pct: float
    water_quality_index: int
    days_to_risk: Optional[int] = None


class RiverSimResult(BaseModel):
    flow_m3s_baseline: float
    flow_m3s_current: float
    change_pct: float


class DamSimResult(BaseModel):
    fill_pct: float
    status: str


class SimulationSummary(BaseModel):
    total_supply_bcm: float
    total_demand_bcm: float
    deficit_bcm: float
    in_danger: int
    in_warning: int
    safe: int


class SimulationResult(BaseModel):
    type: Literal["simulation_result"] = "simulation_result"
    timestamp: str
    computation_time_ms: float
    governorates: dict[str, GovernorateSimResult]
    rivers: dict[str, RiverSimResult]
    dams: dict[str, DamSimResult]
    summary: SimulationSummary
    recommendations: list[str]
