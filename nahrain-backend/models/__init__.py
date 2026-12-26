"""Pydantic schemas for Nahrain AI."""
from .common import Coordinates, DataQuality, ErrorResponse
from .dam import Dam, DamsResponse
from .river import River, RiversResponse
from .governorate import Governorate, GovernoratesResponse, GovernorateRisk
from .lake import Lake, Marsh, LakesResponse
from .water_source import WaterSourcesResponse
from .stats import DashboardStats, AlertItem, RegionStats
from .simulation import SimulationParams, SimulationResult, ScenarioRequest
from .prediction import RiskPrediction, FlowForecast, AnomalyResult

__all__ = [
    "Coordinates",
    "DataQuality",
    "ErrorResponse",
    "Dam",
    "DamsResponse",
    "River",
    "RiversResponse",
    "Governorate",
    "GovernoratesResponse",
    "GovernorateRisk",
    "Lake",
    "Marsh",
    "LakesResponse",
    "WaterSourcesResponse",
    "DashboardStats",
    "AlertItem",
    "RegionStats",
    "SimulationParams",
    "SimulationResult",
    "ScenarioRequest",
    "RiskPrediction",
    "FlowForecast",
    "AnomalyResult",
]
