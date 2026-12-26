"""Expert knowledge tools — pending-capture + approved-only search via the AI store."""
import re
from typing import Any, Optional

from ..store import ai_store
from ._resolve import resolve_governorate_id, resolve_river_id


def _unavailable(reason: str) -> dict[str, Any]:
    return {"status": "unavailable", "reason": reason}


def search_expert_knowledge(
    query: Optional[str] = None,
    filters: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    filters = filters or {}
    rows = ai_store.search_approved_expert_knowledge(
        query=query,
        related_governorate=resolve_governorate_id(filters.get("governorate")),
        related_river=resolve_river_id(filters.get("river")),
        related_topic=filters.get("topic"),
        limit=int(filters.get("limit") or 5),
    )
    return {
        "status": "ok",
        "results": rows,
        "results_count": len(rows),
        "note": (
            "These entries have been approved by a reviewer and may be used as "
            "expert knowledge. If empty, no approved entries match — do not "
            "fabricate expert knowledge."
        ),
    }


def save_pending_expert_knowledge(payload: Optional[Any] = None) -> dict[str, Any]:
    if not payload:
        return _unavailable("payload is required")
    # The LLM sometimes sends payload as a bare string. Coerce to dict shape.
    if isinstance(payload, str):
        payload = {"content": payload}
    if not isinstance(payload, dict):
        return _unavailable(f"payload must be an object, got {type(payload).__name__}")

    content = (payload.get("content") or payload.get("text") or "").strip()
    if not content:
        return _unavailable("content is required")

    entities = payload.get("entities") or {}
    title = (payload.get("title") or _derive_title(content)).strip()[:200]
    summary = (payload.get("summary") or _derive_summary(content)).strip()[:500]
    tags = payload.get("tags") or _derive_tags(content)

    saved = ai_store.save_pending_expert_knowledge(
        content=content,
        title=title,
        summary=summary,
        tags=tags,
        source_type=payload.get("source_type") or "chat_capture",
        expert_id=payload.get("expert_id"),
        related_river=resolve_river_id(entities.get("river") or payload.get("related_river")),
        related_dam=entities.get("dam") or payload.get("related_dam"),
        related_governorate=resolve_governorate_id(
            entities.get("governorate") or payload.get("related_governorate")
        ),
        related_topic=payload.get("related_topic"),
        confidence_level=payload.get("confidence_level"),
    )
    if saved.get("duplicate"):
        return {
            "status": "ok",
            "id": saved["id"],
            "saved_status": saved.get("status", "pending"),
            "duplicate": True,
            "note": (
                f"This insight was already on record (status: {saved.get('status', 'pending')}). "
                "Not saved again. Acknowledge it is already captured — do NOT claim a new capture."
            ),
        }
    return {
        "status": "ok",
        "id": saved["id"],
        "saved_status": "pending",
        "duplicate": False,
        "note": (
            "Captured as pending. It is NOT yet trusted knowledge — a reviewer "
            "must approve before the assistant will use it in answers."
        ),
    }


def list_pending_expert_knowledge() -> dict[str, Any]:
    rows = ai_store.list_pending_expert_knowledge(limit=100)
    return {"status": "ok", "pending": rows, "count": len(rows)}


def get_similar_cases(
    query: Optional[str] = None, location: Optional[str] = None
) -> dict[str, Any]:
    gov_id = resolve_governorate_id(location)
    rows = ai_store.search_approved_expert_knowledge(
        query=query,
        related_governorate=gov_id,
        limit=5,
    )
    return {"status": "ok", "cases": rows, "count": len(rows)}


# ---- Heuristic extraction (no LLM) ----

_TAG_KEYWORDS = {
    "tigris": ["دجلة", "tigris"],
    "euphrates": ["الفرات", "euphrates"],
    "salinity": ["salinity", "ملوحة"],
    "drought": ["drought", "جفاف"],
    "dam": ["dam", "سد"],
    "rainfall": ["rainfall", "rain", "مطر"],
    "agriculture": ["agriculture", "زراع"],
    "drinking_water": ["drinking water", "مياه الشرب"],
    "marsh": ["marsh", "أهوار"],
}


def _derive_title(content: str) -> str:
    first = re.split(r"[.\n!?؟]", content, maxsplit=1)[0]
    return first[:120] if first else content[:120]


def _derive_summary(content: str) -> str:
    return content[:240]


def _derive_tags(content: str) -> list[str]:
    lower = content.lower()
    tags: list[str] = []
    for tag, needles in _TAG_KEYWORDS.items():
        if any(n in lower or n in content for n in needles):
            tags.append(tag)
    return tags
