"""Geography tool — thin wrapper around the geography registry."""
from typing import Any, Optional

from services.data_loader import data_loader

from ..registry import geography as geo_registry
from ..registry.normalizer import normalize


def get_geography_context(
    entity: Optional[str] = None,
    river: Optional[str] = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "status": "ok",
        "source": "Nahrain AI geography registry (config/ai/geography.json)",
        "caveat": (
            "If a positional claim is not supported by this registry, the assistant "
            "should phrase it cautiously instead of asserting confident direction."
        ),
    }

    river_id: Optional[str] = None
    if river:
        r = normalize(river, type_="river")
        if r["found"]:
            river_id = r["normalized"]

    if river_id:
        order = geo_registry.river_flow_order(river_id)
        if order:
            payload["river"] = river_id
            payload["flow_order_upstream_to_downstream"] = order
        if river_id == "tigris":
            payload["tributaries"] = geo_registry.snapshot()["tributaries"]

    gov_id: Optional[str] = None
    if entity:
        e = normalize(entity, type_="governorate")
        if e["found"]:
            gov_id = e["normalized"]

    if gov_id:
        gov = data_loader.get_governorate(gov_id) or {}
        role = (gov.get("upstream_downstream") or "").split("_")[0] or None
        gov_block: dict[str, Any] = {
            "id": gov_id,
            "name_en": gov.get("name_en"),
            "name_ar": gov.get("name_ar"),
            "region_role": role,
            "region_role_note": geo_registry.region_role_note(role),
            "main_water_sources": gov.get("main_water_sources"),
        }
        for rid in geo_registry.known_rivers():
            pos = geo_registry.position_on_river(gov_id, rid)
            if pos:
                gov_block[f"on_{rid}"] = pos
        trib = geo_registry.tributary_info(gov_id)
        if trib:
            gov_block["tributary"] = trib
        payload["governorate"] = gov_block

    if "river" not in payload and "governorate" not in payload:
        return {
            "status": "unavailable",
            "reason": (
                f"No geography reference for entity={entity!r}, river={river!r}. "
                "Phrase any position/upstream claim cautiously."
            ),
        }
    return payload
