"""Dynamic classifier prompt builder.

Rebuilds the system prompt every time it's requested using the current
contents of the tool, intent, and entity registries. The classifier is told
what intents/tools/entities actually exist so it cannot invent them.
"""
import json
from typing import Any

from ..registry import entities as entity_registry_module
from ..registry import geography as geography_registry
from ..registry import intents as intent_registry
from ..registry import tools as tool_registry


_JSON_SCHEMA_DOC = """\
Return STRICT JSON only (no prose, no fences):

{
  "intent": "<one of the INTENTS names>",
  "confidence": 0..1,
  "language": "en" | "ar" | "ar-iq" | other short tag,
  "entities": {
    "governorates": [], "rivers": [], "dams": [], "lakes": [], "marshes": [],
    "locations": [], "percentages": [], "time_horizon_days": null, "topics": []
  },
  "needs": {
    "platform_data": false, "simulation": false, "prediction": false,
    "expert_knowledge": false, "expert_capture": false,
    "geography_context": false, "report_format": false
  },
  "tool_plan": [{"tool": "<name>", "args": {...}}]
}

Rules:
- Use canonical ids from ENTITY IDS. Free-text names (e.g. "Nasiriyah", "الناصرية") map to their gov id ("dhi_qar"); unresolved names go in "locations".
- "what if / if X drops / ماذا لو" -> scenario_simulation.
- Statements sharing field experience ("when X, monitor Y", "من تجربتي") -> expert_knowledge_capture.
- Educational ("what is X") with no platform entity -> general_question, all needs false.
- Only propose listed TOOLS; only listed args.
- report_format=true only when user explicitly asks for report/table/structured summary.
- Output ONLY the JSON object."""


def build_classifier_system_prompt() -> str:
    """Compact classifier prompt — only what the LLM needs to route correctly.

    Trimmed in Phase 7 stabilization: one example per intent, no per-entity
    alias examples (the entity registry already round-trips aliases server-side),
    geography rivers as ids only. Down from ~3,440 tokens to ~1,800.
    """
    intents = intent_registry.summary_for_prompt()
    tools = tool_registry.summary_for_prompt()
    entity_summary = entity_registry_module.entity_registry.summary_for_prompt()
    geo = geography_registry.snapshot()

    lines: list[str] = []
    lines.append("You are an intent classifier for Nahrain AI, an Iraqi water platform.")
    lines.append("Read the user message and emit one JSON object matching the schema below.")
    lines.append("")
    lines.append("INTENTS:")
    for i in intents:
        ex = i["examples"][:1]
        ex_str = f'  e.g. "{ex[0]}"' if ex else ""
        lines.append(f"  {i['name']}: {i['description']}{ex_str}")
    lines.append("")
    lines.append("TOOLS (only propose names from this list; only use listed args):")
    for t in tools:
        flag = "" if t["implemented"] else "  [stub]"
        req = "/".join(t["required_args"]) or "-"
        lines.append(f"  {t['name']} ({t['category']}){flag}  req: {req}")
    lines.append("")
    lines.append("ENTITY IDS (canonical; never invent new ids):")
    for block in entity_summary:
        lines.append(f"  {block['type']}: {block['ids']}")
    lines.append("")
    lines.append("GEOGRAPHY: set needs.geography_context=true if the answer may need to make positional/upstream/downstream claims.")
    if geo["rivers"]:
        lines.append(f"  rivers with known flow order: {list(geo['rivers'].keys())}")
    lines.append("")
    lines.append(_JSON_SCHEMA_DOC)
    return "\n".join(lines)


def build_classifier_user_message(
    conversation_history: list[dict[str, Any]], latest_user_text: str
) -> str:
    """Wrap the conversation + latest user message into the user turn."""
    if not conversation_history:
        return f"User message:\n{latest_user_text}"

    history_lines = []
    for turn in conversation_history[-6:]:
        role = turn.get("role", "user")
        content = (turn.get("content") or "").strip()
        if not content:
            continue
        history_lines.append(f"{role}: {content}")

    history_block = "\n".join(history_lines) if history_lines else "(none)"
    return (
        f"Recent conversation:\n{history_block}\n\n"
        f"Latest user message:\n{latest_user_text}"
    )


# Convenience exports — re-rendered each call so registry edits take effect.
def render() -> dict[str, Any]:
    return {
        "system_prompt": build_classifier_system_prompt(),
    }


# Legacy alias kept while the rest of the codebase migrates off the static prompt.
def CLASSIFIER_SYSTEM() -> str:  # noqa: N802 (legacy capitalised name)
    return build_classifier_system_prompt()
