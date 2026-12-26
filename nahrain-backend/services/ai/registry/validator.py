"""Validator — coerce raw classifier JSON into a safe, registry-grounded shape."""
from typing import Any, Optional

from . import intents as intent_registry
from . import tools as tool_registry
from .normalizer import normalize


# Canonical empty classification — every field always present.
EMPTY_ENTITIES: dict[str, Any] = {
    "governorates": [],
    "rivers": [],
    "dams": [],
    "lakes": [],
    "marshes": [],
    "locations": [],
    "percentages": [],
    "time_horizon_days": None,
    "topics": [],
}

EMPTY_NEEDS: dict[str, bool] = {
    "platform_data": False,
    "simulation": False,
    "prediction": False,
    "expert_knowledge": False,
    "expert_capture": False,
    "geography_context": False,
    "report_format": False,
}


def empty_classification(intent: str = "unclear", *, source: str = "fallback") -> dict[str, Any]:
    return {
        "intent": intent,
        "confidence": 0.0,
        "language": None,
        "entities": {**EMPTY_ENTITIES},
        "needs": {**EMPTY_NEEDS},
        "tool_plan": [],
        "source": source,
        "warnings": [],
    }


# Reasonable scalar bounds for safety.
_PERCENT_RANGE = (-200.0, 200.0)
_HORIZON_RANGE = (1, 1095)  # up to ~3 years


def validate(raw: Any) -> dict[str, Any]:
    """Validate + coerce a classifier output (typically parsed JSON from the LLM).

    Always returns a fully-shaped classification. Unknown intents become 'unclear'.
    Unknown tools are dropped from the plan. Unresolved entities are kept under
    'unresolved_entities' so the orchestrator can surface them without acting.
    """
    warnings: list[str] = []
    if not isinstance(raw, dict):
        result = empty_classification("unclear")
        result["warnings"] = ["Classifier did not return a JSON object"]
        return result

    # Intent
    intent_name = raw.get("intent")
    if intent_name not in intent_registry.INTENTS:
        warnings.append(f"Unknown intent {intent_name!r}, coerced to 'unclear'")
        intent_name = "unclear"

    # Confidence
    try:
        confidence = float(raw.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
        warnings.append("confidence was not numeric, defaulting to 0.0")
    confidence = max(0.0, min(1.0, confidence))

    # Language
    language = raw.get("language")
    if not isinstance(language, str):
        language = None

    # Entities
    entities, unresolved = _coerce_entities(raw.get("entities"), warnings)

    # Needs (intent defaults + LLM overrides)
    needs = {**intent_registry.defaults_for(intent_name), **{k: bool(v) for k, v in (raw.get("needs") or {}).items() if k in EMPTY_NEEDS}}

    # Tool plan validation
    plan = []
    for proposed in raw.get("tool_plan") or []:
        if not isinstance(proposed, dict):
            warnings.append(f"Dropping non-object tool plan entry: {proposed!r}")
            continue
        name = proposed.get("tool") or proposed.get("name")
        args = proposed.get("args") if isinstance(proposed.get("args"), dict) else {}
        if not name:
            warnings.append(f"Dropping tool plan entry without a name: {proposed!r}")
            continue
        ok, w = tool_registry.validate_call(name, args)
        warnings.extend(w)
        if not ok:
            continue
        plan.append({"tool": name, "args": args})

    return {
        "intent": intent_name,
        "confidence": confidence,
        "language": language,
        "entities": entities,
        "unresolved_entities": unresolved,
        "needs": needs,
        "tool_plan": plan,
        "source": raw.get("source") or "llm",
        "warnings": warnings,
    }


def _coerce_entities(
    raw: Any, warnings: list[str]
) -> tuple[dict[str, Any], dict[str, list[str]]]:
    out = {**EMPTY_ENTITIES}
    unresolved: dict[str, list[str]] = {}
    if not isinstance(raw, dict):
        return out, unresolved

    plurals_to_types = {
        "governorates": "governorate",
        "rivers": "river",
        "dams": "dam",
        "lakes": "lake",
        "marshes": "marsh",
    }

    for plural, type_ in plurals_to_types.items():
        values = raw.get(plural) or []
        if isinstance(values, str):
            values = [values]
        normalized: list[str] = []
        for v in values:
            if v is None:
                continue
            n = normalize(v, type_=type_)
            if n["found"]:
                if n["normalized"] not in normalized:
                    normalized.append(n["normalized"])
            else:
                unresolved.setdefault(plural, []).append(str(v))
        out[plural] = normalized

    # Locations are free-text fallbacks (e.g. "Shatt al-Arab"); pass through.
    locs = raw.get("locations") or []
    if isinstance(locs, str):
        locs = [locs]
    out["locations"] = [str(x) for x in locs if x]

    # Percentages: list of numbers (or {value, kind} pairs from richer models)
    pcts = raw.get("percentages") or []
    if isinstance(pcts, (int, float)):
        pcts = [pcts]
    cleaned_pcts: list[Any] = []
    for v in pcts:
        if isinstance(v, dict):
            try:
                v_val = float(v.get("value"))
            except (TypeError, ValueError):
                continue
            v_val = max(_PERCENT_RANGE[0], min(_PERCENT_RANGE[1], v_val))
            cleaned_pcts.append({**v, "value": v_val})
        else:
            try:
                f = float(v)
            except (TypeError, ValueError):
                continue
            f = max(_PERCENT_RANGE[0], min(_PERCENT_RANGE[1], f))
            cleaned_pcts.append(f)
    out["percentages"] = cleaned_pcts

    # Horizon days
    horizon = raw.get("time_horizon_days")
    if horizon is not None:
        try:
            h = int(horizon)
            if _HORIZON_RANGE[0] <= h <= _HORIZON_RANGE[1]:
                out["time_horizon_days"] = h
            else:
                warnings.append(f"time_horizon_days {h} out of range, dropped")
        except (TypeError, ValueError):
            warnings.append(f"time_horizon_days {horizon!r} not an integer, dropped")

    topics = raw.get("topics") or []
    if isinstance(topics, str):
        topics = [topics]
    out["topics"] = [str(t) for t in topics if t]

    return out, unresolved


def first_entity_id(classification: dict[str, Any], plural: str) -> Optional[str]:
    """Convenience: first id of an entity plural, or None."""
    vals = (classification.get("entities") or {}).get(plural) or []
    return vals[0] if vals else None
