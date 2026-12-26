"""Registry-driven entity normalizer.

Replaces the inline alias dicts that used to live in services/ai/tools/_resolve.py.
Resolution is purely lookup against the entity registry; no entity-specific
if/else exists here.
"""
import re
import unicodedata
from typing import Any, Optional

from .entities import entity_registry


def _normalize_token(text: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace. Preserves Arabic letters."""
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", text).strip().lower()
    s = s.replace("-", " ").replace("_", " ")
    s = re.sub(r"[\.,!?؟،;:()\"']", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _build_alias_index() -> dict[tuple[str, str], dict[str, Any]]:
    """Map (type, normalized_alias) -> entity dict."""
    index: dict[tuple[str, str], dict[str, Any]] = {}
    entity_registry.load()
    for entity in entity_registry.all_entities():
        type_ = entity["type"]
        for alias in entity.get("aliases", []):
            norm = _normalize_token(alias)
            if norm:
                index[(type_, norm)] = entity
        # Also map the canonical id itself.
        norm_id = _normalize_token(entity["id"])
        if norm_id:
            index.setdefault((type_, norm_id), entity)
    return index


_INDEX_CACHE: Optional[dict[tuple[str, str], dict[str, Any]]] = None


def _index() -> dict[tuple[str, str], dict[str, Any]]:
    global _INDEX_CACHE
    if _INDEX_CACHE is None:
        _INDEX_CACHE = _build_alias_index()
    return _INDEX_CACHE


def reset_cache() -> None:
    """Drop the alias index cache. Call after entity-registry reloads."""
    global _INDEX_CACHE
    _INDEX_CACHE = None


def normalize(raw: Optional[str], *, type_: Optional[str] = None) -> dict[str, Any]:
    """Normalize a free-text mention to a canonical entity id.

    Returns {raw, normalized, type, confidence, found}. If unresolved,
    normalized is None — callers should treat that as 'unresolved' rather
    than guess.
    """
    if not raw:
        return {"raw": raw, "normalized": None, "type": type_, "confidence": 0.0, "found": False}

    raw_str = str(raw).strip()
    norm = _normalize_token(raw_str)
    if not norm:
        return {"raw": raw, "normalized": None, "type": type_, "confidence": 0.0, "found": False}

    idx = _index()

    if type_:
        ent = idx.get((type_, norm))
        if ent:
            return _match(raw_str, ent, confidence=1.0)
        # Substring fallback within the requested type (longest alias first).
        ent = _substring_match(idx, raw_str, type_=type_)
        if ent:
            return _match(raw_str, ent, confidence=0.7)
        return {"raw": raw, "normalized": None, "type": type_, "confidence": 0.0, "found": False}

    # Untyped: exact match across all types.
    for (t, n), ent in idx.items():
        if n == norm:
            return _match(raw_str, ent, confidence=1.0)
    ent = _substring_match(idx, raw_str)
    if ent:
        return _match(raw_str, ent, confidence=0.7)
    return {"raw": raw, "normalized": None, "type": None, "confidence": 0.0, "found": False}


def _match(raw: str, entity: dict[str, Any], *, confidence: float) -> dict[str, Any]:
    return {
        "raw": raw,
        "normalized": entity["id"],
        "type": entity["type"],
        "confidence": confidence,
        "found": True,
        "display_name": entity.get("display_name"),
    }


def _substring_match(
    idx: dict[tuple[str, str], dict[str, Any]],
    raw: str,
    *,
    type_: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """Find the longest alias that appears as a substring of `raw` (case-insensitive)."""
    haystack = _normalize_token(raw)
    haystack_arabic = raw  # keep Arabic characters as-is for direct search
    candidates: list[tuple[str, str, dict[str, Any]]] = [
        (t, alias, ent) for (t, alias), ent in idx.items()
        if (type_ is None or t == type_)
    ]
    candidates.sort(key=lambda x: -len(x[1]))
    for t, alias, ent in candidates:
        if not alias:
            continue
        if alias in haystack or alias in haystack_arabic:
            return ent
    return None


def extract_all(text: str, *, type_: Optional[str] = None) -> list[dict[str, Any]]:
    """Find every entity (of an optional type) referenced in free text."""
    if not text:
        return []
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    idx = _index()
    candidates: list[tuple[str, str, dict[str, Any]]] = [
        (t, alias, ent) for (t, alias), ent in idx.items()
        if (type_ is None or t == type_)
    ]
    candidates.sort(key=lambda x: -len(x[1]))
    haystack_norm = _normalize_token(text)
    haystack_raw = text
    for t, alias, ent in candidates:
        if not alias:
            continue
        if alias in haystack_norm or alias in haystack_raw:
            if ent["id"] in seen:
                continue
            seen.add(ent["id"])
            out.append(_match(alias, ent, confidence=0.9))
    return out
