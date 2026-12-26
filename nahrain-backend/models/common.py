"""Shared Pydantic types."""
from typing import Any, Optional
from pydantic import BaseModel, Field


class Coordinates(BaseModel):
    lat: float
    lng: float


class DataQuality(BaseModel):
    """Indicates which fields are real / estimated / simulated."""
    model_config = {"extra": "allow"}


class ErrorResponse(BaseModel):
    error: str
    error_ar: Optional[str] = None
    code: Optional[str] = None
    details: Optional[dict[str, Any]] = None
