"""River schemas."""
from typing import Any, Optional
from pydantic import BaseModel


class River(BaseModel):
    model_config = {"extra": "allow"}

    id: str
    name_ar: str
    name_en: str
    type: str
    total_length_km: Optional[float] = None
    length_in_iraq_km: Optional[float] = None
    annual_flow_bcm: Optional[float] = None
    governorates: list[str] = []
    governorates_ar: list[str] = []
    dams: list[str] = []
    main_risks: list[str] = []
    data_quality: dict[str, Any] = {}


class RiversResponse(BaseModel):
    metadata: dict[str, Any]
    rivers: list[dict[str, Any]]
