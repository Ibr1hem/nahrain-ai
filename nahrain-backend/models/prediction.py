"""ML prediction schemas."""
from typing import Any, Optional
from pydantic import BaseModel


class ContributingFactor(BaseModel):
    factor: str
    value: float
    importance: float


class RiskPrediction(BaseModel):
    governorate_id: str
    risk_level: str
    confidence: float
    probabilities: dict[str, float]
    contributing_factors: list[ContributingFactor]
    model: str


class FlowForecastPoint(BaseModel):
    date: str
    flow_m3s: float
    flow_lower: float
    flow_upper: float


class FlowForecast(BaseModel):
    river: str
    days_ahead: int
    forecast: list[FlowForecastPoint]
    model: str


class AnomalyResult(BaseModel):
    is_anomaly: bool
    anomaly_score: float
    features_analyzed: list[str]
    details: Optional[dict[str, Any]] = None
