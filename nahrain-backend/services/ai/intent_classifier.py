"""Intent classification — LLM-first, with registry validation and a thin rule-based fallback.

The LLM emits the Phase 3 JSON schema (intent/confidence/language/entities/needs/tool_plan).
The validator coerces and grounds that output against the registries. If the LLM
call or its parsing fails, the rule-based fallback produces a minimal but
schema-conformant classification using only registry data — no hardcoded lists.
"""
import json
import logging
import re
import unicodedata
from typing import Any, Optional

from config import OPENROUTER_CLASSIFIER_MODEL

from .prompts.classifier import build_classifier_system_prompt, build_classifier_user_message
from .provider.openrouter import OpenRouterClient, OpenRouterError, OpenRouterNotConfigured
from .registry import intents as intent_registry
from .registry.normalizer import extract_all
from .registry.validator import empty_classification, validate

logger = logging.getLogger(__name__)


_TRIVIAL_PATTERNS = re.compile(
    r"^("
    r"hi|hello|hey|yo|sup|hi there|hello there|"
    r"thanks?|thank you|thx|cheers|ok|okay|cool|nice|"
    r"bye|goodbye|see ya|see you|"
    r"مرحبا|مرحبًا|اهلا|أهلا|السلام عليكم|"
    r"شكرا|شكرًا|تمام|طيب|اوكي|"
    r"وداعا|مع السلامة|باي"
    r")[!?.\s]*$",
    re.IGNORECASE,
)


def _is_trivial_message(text: str) -> bool:
    """True when the message is short enough + plain enough to skip classifier LLM."""
    if not text:
        return True
    stripped = text.strip()
    if len(stripped) <= 2:
        return True
    if _TRIVIAL_PATTERNS.match(stripped):
        return True
    return False


def _strip_json_fence(text: str) -> str:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


async def classify_intent(
    user_message: str,
    *,
    history: Optional[list[dict[str, Any]]] = None,
    client: Optional[OpenRouterClient] = None,
) -> dict[str, Any]:
    """Primary LLM-driven classification with strict registry validation."""
    if client is None:
        from .provider.openrouter import openrouter_client as default_client
        client = default_client

    if not client.is_configured:
        return rule_based_classify(user_message)

    # Fast path: trivial messages (greetings, very short, no entities) skip the
    # ~7s classifier LLM call entirely. The rule-based fallback is sufficient
    # and is shaped exactly the same as the validated LLM output.
    if _is_trivial_message(user_message):
        result = rule_based_classify(user_message)
        result["source"] = "fast_path"
        return result

    system_prompt = build_classifier_system_prompt()
    messages = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": build_classifier_user_message(history or [], user_message),
        },
    ]

    try:
        result = await client.chat(
            messages,
            model=OPENROUTER_CLASSIFIER_MODEL or None,
            temperature=0.0,
            max_tokens=600,
            response_format={"type": "json_object"},
        )
    except OpenRouterNotConfigured:
        return rule_based_classify(user_message)
    except OpenRouterError as e:
        logger.warning("Classifier LLM call failed, using rule-based fallback: %s", e)
        return rule_based_classify(user_message)

    raw_text = _strip_json_fence(result.get("content", ""))
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError:
        # Retry once with a sterner instruction appended.
        logger.info("Classifier returned non-JSON, retrying once. raw=%r", raw_text[:200])
        messages.append({
            "role": "system",
            "content": "Your previous reply was not valid JSON. Return ONLY a single JSON object matching the schema. No prose, no fences.",
        })
        try:
            retry = await client.chat(
                messages,
                model=OPENROUTER_CLASSIFIER_MODEL or None,
                temperature=0.0,
                max_tokens=600,
                response_format={"type": "json_object"},
            )
            parsed = json.loads(_strip_json_fence(retry.get("content", "")))
        except (OpenRouterError, json.JSONDecodeError):
            return rule_based_classify(user_message)

    parsed.setdefault("source", "llm")
    validated = validate(parsed)
    validated["raw_llm_output"] = parsed
    return validated


# ---------------- Rule-based fallback ----------------
#
# The fallback is deliberately small. It uses the entity registry for
# resolution and the intent registry for the intent vocabulary, so no
# governorate / river / intent name is hardcoded here.

_SCENARIO_PATTERNS = re.compile(
    r"\b(what if|if .* (drop|drops|decrease|increase|rise|rises|fall|cut)|"
    r"ماذا (لو|إذا)|إذا (انخفض|ارتفع|قل|زاد))",
    re.IGNORECASE,
)
_RISK_PATTERNS = re.compile(
    r"\b(days? (until|to|till|before)|when will .* reach|"
    r"how long (until|before)|متى (تصل|سيصل)|كم (يوم|يوماً))",
    re.IGNORECASE,
)
_EXPERT_CAPTURE_HINTS = re.compile(
    r"\b(should be monitored|monitor .* early|in my experience|من تجربتي|"
    r"عادة عندما|عادةً عندما|نلاحظ أن|impact may appear|appears first)",
    re.IGNORECASE,
)
_REPORT_HINTS = re.compile(
    r"\b(report|table|summary|comparison|compare|تقرير|جدول|قارن)",
    re.IGNORECASE,
)
_PERCENT = re.compile(r"(-?\d+(?:\.\d+)?)\s*%")
_HORIZON_NUM = re.compile(
    r"(\d+)\s*(day|days|week|weeks|month|months|يوم|أيام|اسبوع|أسبوع|أسابيع|شهر|أشهر)",
    re.IGNORECASE,
)
_HORIZON_WORDS = {
    "one week": 7, "a week": 7, "two weeks": 14, "أسبوع": 7, "اسبوع": 7, "أسبوعين": 14,
    "one month": 30, "a month": 30, "two months": 60, "three months": 90,
    "شهر": 30, "شهرين": 60, "ثلاثة أشهر": 90, "ثلاث أشهر": 90,
    "half a year": 180, "six months": 180, "نصف سنة": 180, "ستة أشهر": 180,
}
_DECREASE_HINTS = re.compile(
    r"(drop|drops|decrease|fall|cut|reduce|انخفض|قل|نقص|تراجع|خفض)", re.IGNORECASE
)
_INCREASE_HINTS = re.compile(
    r"(increase|rise|rises|surge|grow|ارتفع|زاد|تزايد)", re.IGNORECASE
)


def _detect_language(text: str) -> Optional[str]:
    if not text:
        return None
    arabic = sum(1 for c in text if "؀" <= c <= "ۿ")
    latin = sum(1 for c in text if c.isascii() and c.isalpha())
    if arabic > latin and arabic > 0:
        return "ar"
    if latin > 0:
        return "en"
    return None


def _extract_horizon_days(text: str) -> Optional[int]:
    m = _HORIZON_NUM.search(text)
    if m:
        n = int(m.group(1))
        unit = m.group(2).lower()
        if unit.startswith(("day", "يوم", "أيام")):
            return n
        if unit.startswith(("week", "اسبوع", "أسبوع", "أسابيع")):
            return n * 7
        if unit.startswith(("month", "شهر", "أشهر")):
            return n * 30
    low = text.lower()
    for phrase, days in sorted(_HORIZON_WORDS.items(), key=lambda kv: -len(kv[0])):
        if phrase in low or phrase in text:
            return days
    return None


def rule_based_classify(text: str) -> dict[str, Any]:
    """Minimal deterministic classifier. Uses registries — does not hardcode entities/intents."""
    result = empty_classification("unclear", source="fallback")
    if not text:
        return result

    lower = text.lower()
    result["language"] = _detect_language(text)

    # Entity extraction from the registry.
    extracted = extract_all(text)
    by_type: dict[str, list[str]] = {}
    for ent in extracted:
        by_type.setdefault(ent["type"], []).append(ent["normalized"])
    result["entities"]["governorates"] = by_type.get("governorate", [])
    result["entities"]["rivers"] = by_type.get("river", [])
    result["entities"]["dams"] = by_type.get("dam", [])
    result["entities"]["lakes"] = by_type.get("lake", [])
    result["entities"]["marshes"] = by_type.get("marsh", [])

    horizon = _extract_horizon_days(text)
    if horizon is not None:
        result["entities"]["time_horizon_days"] = horizon

    if _REPORT_HINTS.search(text):
        result["needs"]["report_format"] = True

    # Intent gates (in priority order)
    if _SCENARIO_PATTERNS.search(text):
        intent = "scenario_simulation"
        result["needs"]["simulation"] = True
        pct = _PERCENT.search(text)
        if pct:
            value = float(pct.group(1))
            direction_neg = bool(_DECREASE_HINTS.search(text))
            direction_pos = bool(_INCREASE_HINTS.search(text))
            if "rain" in lower or "rainfall" in lower or "مطر" in text or "أمطار" in text:
                signed = -abs(value) if direction_neg or not direction_pos else abs(value)
            elif "demand" in lower or "consumption" in lower or "استهلاك" in text:
                signed = abs(value) if direction_pos or not direction_neg else -abs(value)
            else:
                signed = abs(value)
            result["entities"]["percentages"] = [signed]
    elif _RISK_PATTERNS.search(text):
        intent = "risk_prediction"
        result["needs"]["prediction"] = True
    elif _EXPERT_CAPTURE_HINTS.search(text):
        intent = "expert_knowledge_capture"
        result["needs"]["expert_capture"] = True
    elif any(k in lower for k in ("what is", "explain", "define", "ما هو", "ما هي", "كيف", "ما معنى")):
        intent = "general_question"
    elif result["entities"]["rivers"] and not result["entities"]["governorates"]:
        intent = "river_analysis"
        result["needs"]["platform_data"] = True
    elif result["entities"]["governorates"]:
        intent = "governorate_analysis"
        result["needs"]["platform_data"] = True
    elif any(k in lower for k in ("current", "now", "today", "حاليا", "الآن", "اليوم")):
        intent = "current_status_question"
        result["needs"]["platform_data"] = True
    else:
        intent = "unclear"

    # Verify intent exists in the registry (will always be true for names above,
    # but this is the safety net required by the spec).
    if intent not in intent_registry.INTENTS:
        intent = "unclear"
    result["intent"] = intent

    # Merge intent defaults with rule-derived flags (rules win when True).
    defaults = intent_registry.defaults_for(intent)
    for k, v in defaults.items():
        if not result["needs"].get(k):
            result["needs"][k] = v

    return result
