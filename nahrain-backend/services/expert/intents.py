"""Intent classification for the expert chatbot.

Rule-based and intentionally deterministic — every fact the expert quotes is
traceable to a known source, no hallucination. The classifier picks one of:

  - greeting
  - risk_explanation
  - quality_improvement
  - current_flow
  - dam_status
  - weather_query
  - forecast
  - comparison
  - water_sources
  - recommendation
  - general_status
  - list_query
  - help
  - general (fallback)
"""
import re
from typing import Any, Optional

from .entities import extract_entities, extract_topics


GREETING_PATTERNS = [
    r"^\s*(مرحب|اهل|أهل|سلام|hi|hello|hey|صباح|مساء)",
]

HELP_PATTERNS = [
    r"(ماذا تستطيع|ماذا تعرف|كيف تعمل|ما هي قدراتك|help|what can you do|من أنت|مين انت)",
]

QUESTION_PATTERNS_BY_INTENT: list[tuple[str, list[str]]] = [
    (
        "risk_explanation",
        [
            r"لماذا.*خطر",
            r"لماذا.*خطير",
            r"ليش.*خطر",
            r"ما.*سبب.*أزمة",
            r"ما.*سبب.*ازمة",
            r"لماذا.*ازمة",
            r"لماذا.*أزمة",
            r"سبب.*انذار",
            r"سبب.*تحذير",
            r"why is .* in danger",
            r"why .* danger",
        ],
    ),
    (
        "quality_improvement",
        [
            r"كيف.*نحسن.*جودة",
            r"كيف.*تحسين.*جودة",
            r"كيف.*أحسن.*جودة",
            r"تحسين.*المياه",
            r"تنقية",
            r"معالجة.*المياه",
            r"تقليل.*ملوحة",
            r"تقليل.*التلوث",
            r"how to (improve|enhance).*quality",
        ],
    ),
    (
        "current_flow",
        [
            r"تدفق",
            r"كم.*وارد",
            r"كم.*يصل.*من",
            r"معدل.*التدفق",
            r"كمية.*المياه.*القادمة",
            r"current.*flow",
            r"how much.*water",
        ],
    ),
    (
        "dam_status",
        [
            r"وضع.*سد",
            r"حال.*سد",
            r"حالة.*سد",
            r"امتلاء.*سد",
            r"خزين.*سد",
            r"كيف.*سد",
            r"dam.*status",
            r"dam.*fill",
        ],
    ),
    (
        "weather_query",
        [
            r"طقس",
            r"الجو",
            r"مطر",
            r"امطار",
            r"أمطار",
            r"عاصفة",
            r"درجة.*حرارة",
            r"رياح",
            r"weather",
            r"rain",
        ],
    ),
    (
        "forecast",
        [
            r"توقع",
            r"تنبؤ",
            r"ماذا.*سيحدث",
            r"غدا",
            r"غداً",
            r"بعد.*يوم",
            r"بعد.*أسبوع",
            r"بعد.*شهر",
            r"forecast",
            r"predict",
            r"future",
        ],
    ),
    (
        "comparison",
        [
            r"قارن",
            r"مقارن",
            r"مقابل",
            r"\bأم\b",
            r"compare",
            r"\bvs\b",
        ],
    ),
    (
        "water_sources",
        [
            r"من أين.*المياه",
            r"من اين.*المياه",
            r"مصادر.*المياه",
            r"اعتماد.*خارجي",
            r"واردات.*تركيا",
            r"واردات.*ايران",
            r"واردات.*إيران",
            r"حصة.*من تركيا",
        ],
    ),
    (
        "recommendation",
        [
            r"ما.*الحل",
            r"كيف.*نحل",
            r"ماذا.*نفعل",
            r"ما.*الخطة",
            r"ما.*الإجراء",
            r"ما.*الاجراء",
            r"نصيحة",
            r"تقترح",
            r"recommendation",
            r"what should",
            r"plan",
            r"\bحل\b",
        ],
    ),
    (
        "general_status",
        [
            r"ما.*الوضع",
            r"كيف.*الحال",
            r"كيف.*الوضع",
            r"ملخص",
            r"تقرير",
            r"الوضع.*العام",
            r"overall.*status",
            r"summary",
        ],
    ),
    (
        "list_query",
        [
            r"ما.*السدود",
            r"ما.*المحافظات",
            r"كم.*محافظة",
            r"قائمة",
            r"اذكر",
            r"list",
        ],
    ),
]


def classify(text: str) -> dict[str, Any]:
    """Return {intent, entities, topics}."""
    raw = text or ""
    lower = raw.lower()

    # Greeting + help first
    for pat in GREETING_PATTERNS:
        if re.search(pat, lower):
            return {"intent": "greeting", "entities": {}, "topics": []}
    for pat in HELP_PATTERNS:
        if re.search(pat, lower):
            return {"intent": "help", "entities": {}, "topics": []}

    entities = extract_entities(raw)
    topics = extract_topics(raw)

    # Pattern match
    for intent, pats in QUESTION_PATTERNS_BY_INTENT:
        for pat in pats:
            if re.search(pat, raw, flags=re.IGNORECASE):
                return {"intent": intent, "entities": entities, "topics": topics}

    # Topic-driven fallback before plain "general"
    if "quality" in topics:
        return {"intent": "quality_improvement", "entities": entities, "topics": topics}
    if "flow" in topics:
        return {"intent": "current_flow", "entities": entities, "topics": topics}
    if "dam_fill" in topics and entities.get("dam"):
        return {"intent": "dam_status", "entities": entities, "topics": topics}
    if "future" in topics:
        return {"intent": "forecast", "entities": entities, "topics": topics}
    if "recommendation" in topics:
        return {"intent": "recommendation", "entities": entities, "topics": topics}
    if "comparison" in topics:
        return {"intent": "comparison", "entities": entities, "topics": topics}
    if "external_dependency" in topics:
        return {"intent": "water_sources", "entities": entities, "topics": topics}
    if "current_status" in topics or "general" in topics:
        return {"intent": "general_status", "entities": entities, "topics": topics}
    if "danger" in topics and entities.get("governorate"):
        return {"intent": "risk_explanation", "entities": entities, "topics": topics}

    # Has a clear subject but no clear question — treat as status query.
    if entities.get("governorate") or entities.get("dam") or entities.get("river"):
        return {"intent": "general_status", "entities": entities, "topics": topics}

    return {"intent": "general", "entities": entities, "topics": topics}


def resolve_active_subject(
    classification: dict[str, Any], session_context: Optional[dict[str, Any]]
) -> dict[str, Any]:
    """When a question has no entity ("what about water quality?"), inherit
    from the active subject of the conversation."""
    entities = dict(classification.get("entities") or {})
    if entities or not session_context:
        return classification
    active = session_context.get("active_entity")
    if active:
        kind = active.get("kind")
        canonical = active.get("id")
        if kind and canonical:
            entities[kind] = [canonical]
    classification["entities"] = entities
    classification["inherited_subject"] = bool(entities) and bool(session_context.get("active_entity"))
    return classification
