"""Backward-compatible name resolvers — delegate to the registry normalizer.

Phase 3: the alias data was moved out of this file into the entity registry
(config/ai/entities.json + data/*.json). These wrappers exist so existing
tool modules keep working unchanged.
"""
from typing import Optional

from ..registry.normalizer import normalize


def resolve_governorate_id(name: Optional[str]) -> Optional[str]:
    n = normalize(name, type_="governorate")
    return n["normalized"] if n["found"] else None


def resolve_river_id(name: Optional[str]) -> Optional[str]:
    n = normalize(name, type_="river")
    return n["normalized"] if n["found"] else None


def resolve_dam_id(name: Optional[str]) -> Optional[str]:
    n = normalize(name, type_="dam")
    return n["normalized"] if n["found"] else None
