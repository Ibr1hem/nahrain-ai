"""Dam schemas."""
from typing import Any, Optional
from pydantic import BaseModel


class Dam(BaseModel):
    model_config = {"extra": "allow"}

    id: str
    name_ar: str
    name_en: str
    river: str
    river_ar: Optional[str] = None
    governorate: str
    governorate_ar: Optional[str] = None
    coordinates: dict[str, float]
    purpose: list[str] = []
    total_capacity_bcm: Optional[float] = None
    live_storage_bcm: Optional[float] = None
    dead_storage_bcm: Optional[float] = None
    height_m: Optional[float] = None
    length_m: Optional[float] = None
    year_completed: Optional[int] = None
    hydropower_mw: Optional[float] = None
    current_storage_bcm_estimated: Optional[float] = None
    fill_percentage_estimated: Optional[float] = None
    status: Optional[str] = None
    type: Optional[str] = None
    note: Optional[str] = None
    downstream_governorates: list[str] = []
    known_risks: list[str] = []
    data_quality: dict[str, Any] = {}


class DamsResponse(BaseModel):
    metadata: dict[str, Any]
    dams: list[Dam]
