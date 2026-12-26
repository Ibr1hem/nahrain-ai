"""Lake and marsh schemas."""
from typing import Any, Optional
from pydantic import BaseModel


class Lake(BaseModel):
    model_config = {"extra": "allow"}

    id: str
    name_ar: str
    name_en: str
    type: str
    coordinates: dict[str, float]
    governorate: Optional[str] = None
    governorate_ar: Optional[str] = None
    governorates: list[str] = []
    governorates_ar: list[str] = []
    data_quality: dict[str, Any] = {}


class Marsh(BaseModel):
    model_config = {"extra": "allow"}

    id: str
    name_ar: str
    name_en: str
    type: str
    coordinates: dict[str, float]
    governorate: Optional[str] = None
    governorates: list[str] = []
    governorates_ar: list[str] = []
    fed_by: list[str] = []
    status: Optional[str] = None
    unesco_world_heritage: Optional[bool] = None
    data_quality: dict[str, Any] = {}


class LakesResponse(BaseModel):
    metadata: dict[str, Any]
    lakes: list[dict[str, Any]]
    marshes: list[dict[str, Any]]
