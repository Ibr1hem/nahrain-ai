"""Geography registry — loads river flow order, tributaries, region roles from JSON."""
import json
import logging
from typing import Any, Optional

from config import BASE_DIR

logger = logging.getLogger(__name__)

GEOGRAPHY_PATH = BASE_DIR / "config" / "ai" / "geography.json"


_FALLBACK: dict[str, Any] = {
    "rivers": {},
    "tributaries": {},
    "region_roles": {},
}


def _load() -> dict[str, Any]:
    if not GEOGRAPHY_PATH.exists():
        return dict(_FALLBACK)
    try:
        raw = json.loads(GEOGRAPHY_PATH.read_text(encoding="utf-8"))
        return {
            "rivers": raw.get("rivers", {}) or {},
            "tributaries": raw.get("tributaries", {}) or {},
            "region_roles": raw.get("region_roles", {}) or {},
        }
    except (OSError, json.JSONDecodeError) as e:
        logger.warning("Failed to load geography registry: %s", e)
        return dict(_FALLBACK)


_GEOGRAPHY: dict[str, Any] = _load()


def reload() -> None:
    global _GEOGRAPHY
    _GEOGRAPHY = _load()


def river_flow_order(river_id: str) -> Optional[list[str]]:
    river = (_GEOGRAPHY.get("rivers") or {}).get(river_id)
    return list(river.get("flow_order") or []) if river else None


def tributary_info(gov_id: str) -> Optional[dict[str, Any]]:
    return (_GEOGRAPHY.get("tributaries") or {}).get(gov_id)


def region_role_note(role: Optional[str]) -> Optional[str]:
    if not role:
        return None
    return (_GEOGRAPHY.get("region_roles") or {}).get(role)


def position_on_river(gov_id: str, river_id: str) -> Optional[dict[str, Any]]:
    order = river_flow_order(river_id)
    if not order or gov_id not in order:
        return None
    idx = order.index(gov_id)
    return {
        "index_from_upstream": idx,
        "upstream_of": order[idx + 1 :],
        "downstream_of": order[:idx],
    }


def known_rivers() -> list[str]:
    return list((_GEOGRAPHY.get("rivers") or {}).keys())


def snapshot() -> dict[str, Any]:
    return {
        "rivers": dict(_GEOGRAPHY.get("rivers") or {}),
        "tributaries": dict(_GEOGRAPHY.get("tributaries") or {}),
        "region_roles": dict(_GEOGRAPHY.get("region_roles") or {}),
    }
