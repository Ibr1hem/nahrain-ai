"""Water source schemas."""
from typing import Any
from pydantic import BaseModel


class WaterSourcesResponse(BaseModel):
    metadata: dict[str, Any]
    external_sources: list[dict[str, Any]]
    internal_sources: list[dict[str, Any]]
    dependency_summary: dict[str, Any]
