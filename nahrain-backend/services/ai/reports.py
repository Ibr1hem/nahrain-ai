"""Structured report generation.

Unlike /api/ai/chat (freeform conversational answer), this endpoint produces a
typed JSON document suitable for rendering in a fixed UI layout. It runs the
same registry-driven tool collection step, then asks the LLM for JSON-only
output that conforms to a known schema. Falls back to a deterministic
non-LLM report when OpenRouter is unconfigured.
"""
import json
import logging
import time
from typing import Any, Optional

from .intent_classifier import classify_intent
from .orchestrator import GEOGRAPHY_TRIGGER_TOKENS, _build_meta, _build_sources
from .prompts.system import SYSTEM_PROMPT
from .provider.openrouter import OpenRouterError, openrouter_client
from .registry import tools as tool_registry
from .registry.arg_canon import canonical_key

logger = logging.getLogger(__name__)


REPORT_SCHEMA_NOTE = """\
Return a single JSON object with the schema below. Do NOT include any prose
outside of the JSON. Do NOT include markdown fences.

{
  "title": short string (12-80 chars),
  "scope": {
    "topic": string,
    "governorate": canonical id or null,
    "river": canonical id or null,
    "scenario": short description or null
  },
  "language": short tag matching the user (e.g. "en", "ar", "ar-iq"),
  "summary": one paragraph plain-text summary (max 4 sentences),
  "sections": [
    {
      "heading": short string,
      "content_md": markdown body (no top-level heading; you may use paragraphs, bullets, simple tables),
      "source_tools": [ list of tool names that informed this section ]
    }
  ],
  "key_numbers": [
    { "label": short string, "value": string-as-shown, "unit": string or "", "source_tool": tool name or null }
  ],
  "limitations": [ short strings ],
  "recommendations": [ short strings (decision-support, not authoritative) ]
}

Rules:
- Every numeric claim must trace to one of the tool results below.
- If a tool returned 'unavailable', acknowledge in limitations; do not invent.
- Keep sections focused (4-7 sections is typical).
- limitations should reflect actual gaps (missing tools, scenario nature, etc.).
- recommendations are decision-support suggestions, not official decisions.
"""


async def generate_report(
    topic: str,
    *,
    governorate: Optional[str] = None,
    river: Optional[str] = None,
    scenario_id: Optional[str] = None,
    language_hint: Optional[str] = None,
    debug: bool = False,
) -> dict[str, Any]:
    """Run tool collection + LLM JSON generation; return a structured report dict."""
    start = time.perf_counter()
    user_prompt = _build_user_prompt(topic, governorate, river, scenario_id, language_hint)

    classification = await classify_intent(user_prompt, history=None)
    # Force a report-flavored plan even if the classifier missed it.
    classification.setdefault("needs", {})["report_format"] = True

    plan = _plan_for_report(topic, governorate, river, scenario_id, classification)
    plan = _dedup_plan(plan)
    tool_results = await _run_tool_plan(plan)

    if openrouter_client.is_configured:
        try:
            report = await _llm_generate(user_prompt, classification, tool_results, language_hint)
        except OpenRouterError as e:
            logger.warning("Report LLM generation failed: %s", e)
            report = _fallback_report(topic, governorate, river, scenario_id, tool_results, classification, error=str(e))
    else:
        report = _fallback_report(topic, governorate, river, scenario_id, tool_results, classification)

    sources = _build_sources(tool_results)
    meta = _build_meta(classification, tool_results)
    elapsed_ms = round((time.perf_counter() - start) * 1000, 1)

    payload: dict[str, Any] = {
        "report": report,
        "sources": sources,
        "meta": meta,
        "model": report.pop("_model", None) if isinstance(report, dict) else None,
        "fallback_used": report.pop("_fallback_used", False) if isinstance(report, dict) else False,
        "latency_ms": elapsed_ms,
    }
    if debug:
        payload["debug"] = {
            "classification": classification,
            "tool_results": tool_results,
            "plan": plan,
            "user_prompt": user_prompt,
        }
    return payload


# ---- planning ----

def _build_user_prompt(
    topic: str,
    governorate: Optional[str],
    river: Optional[str],
    scenario_id: Optional[str],
    language_hint: Optional[str],
) -> str:
    bits = [f"Generate a structured Nahrain AI report on: {topic}."]
    if governorate:
        bits.append(f"Focus governorate: {governorate}.")
    if river:
        bits.append(f"Focus river: {river}.")
    if scenario_id:
        bits.append(f"Frame around the scenario preset: {scenario_id}.")
    if language_hint:
        bits.append(f"Respond in language: {language_hint}.")
    return " ".join(bits)


def _plan_for_report(
    topic: str,
    governorate: Optional[str],
    river: Optional[str],
    scenario_id: Optional[str],
    classification: dict[str, Any],
) -> list[dict[str, Any]]:
    plan: list[dict[str, Any]] = []
    # LLM-proposed tools (already validated).
    for proposed in classification.get("tool_plan") or []:
        plan.append({"tool": proposed["tool"], "args": dict(proposed.get("args") or {})})

    if governorate:
        plan.append({"tool": "getGovernorateStatus", "args": {"governorate_name": governorate}})
        plan.append({"tool": "predictGovernorateRisk", "args": {"governorate_name": governorate}})
        plan.append({"tool": "predictDaysToCritical", "args": {"governorate_name": governorate}})
    if river:
        plan.append({"tool": "getRiverStatus", "args": {"river_name": river}})
        plan.append({"tool": "forecastRiverFlow", "args": {"river_name": river, "days": 30}})
    if scenario_id:
        plan.append({"tool": "runScenarioPreset", "args": {"preset_id": scenario_id}})
    if governorate or river:
        plan.append({"tool": "getGeographyContext", "args": {"entity": governorate, "river": river}})

    # A topic-aware default: a general report touches water quality + system overview.
    topic_lower = (topic or "").lower()
    if any(k in topic_lower for k in ("water quality", "salinity", "ملوحة", "جودة")):
        if governorate:
            plan.append({"tool": "getWaterQuality", "args": {"location": governorate}})
    if "anomal" in topic_lower or "alert" in topic_lower:
        plan.append({"tool": "detectAnomalies", "args": {}})
    if "risk" in topic_lower or "danger" in topic_lower:
        plan.append({"tool": "predictRiskAllGovernorates", "args": {}})
    if not (governorate or river or scenario_id):
        plan.append({"tool": "getSystemOverview", "args": {}})
    return plan


def _dedup_plan(plan: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for item in plan:
        key = canonical_key(item["tool"], item.get("args"))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


async def _run_tool_plan(plan: list[dict[str, Any]]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for call in plan:
        payload = await tool_registry.execute(call["tool"], call.get("args") or {})
        results.append({"tool": call["tool"], "args": call.get("args") or {}, "result": payload})
    return results


# ---- LLM generation ----

async def _llm_generate(
    user_prompt: str,
    classification: dict[str, Any],
    tool_results: list[dict[str, Any]],
    language_hint: Optional[str],
) -> dict[str, Any]:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "system", "content": _format_tool_context_for_report(classification, tool_results)},
        {"role": "system", "content": REPORT_SCHEMA_NOTE},
        {"role": "user", "content": user_prompt},
    ]
    result = await openrouter_client.chat(
        messages,
        temperature=0.3,
        max_tokens=2000,
        response_format={"type": "json_object"},
    )
    raw = (result.get("content") or "").strip()
    if raw.startswith("```"):
        # Defensive: model wrapped despite instructions.
        import re as _re
        raw = _re.sub(r"^```(?:json)?\s*", "", raw)
        raw = _re.sub(r"\s*```$", "", raw)
    parsed = json.loads(raw)
    parsed["_model"] = result.get("model")
    parsed["_fallback_used"] = result.get("fallback_used", False)
    return parsed


def _format_tool_context_for_report(
    classification: dict[str, Any], tool_results: list[dict[str, Any]]
) -> str:
    lines = [
        "Internal Nahrain AI context (not visible to the user).",
        f"Classified intent: {classification.get('intent')}",
        "Tool results follow as JSON. Ground every numeric claim and every section in these.",
        "If a tool returned 'unavailable', do not invent — flag it in 'limitations' instead.",
        "",
    ]
    for tr in tool_results:
        spec = tool_registry.get_tool(tr["tool"]) or {}
        category = spec.get("category", "tool")
        lines.append(f"### {category} — {tr['tool']}({json.dumps(tr['args'], default=str)})")
        try:
            lines.append(json.dumps(tr["result"], ensure_ascii=False, default=str))
        except (TypeError, ValueError):
            lines.append(str(tr["result"]))
        lines.append("")
    return "\n".join(lines)


# ---- non-LLM fallback ----

def _fallback_report(
    topic: str,
    governorate: Optional[str],
    river: Optional[str],
    scenario_id: Optional[str],
    tool_results: list[dict[str, Any]],
    classification: dict[str, Any],
    *,
    error: Optional[str] = None,
) -> dict[str, Any]:
    """Deterministic structured report when no LLM is available."""
    sections = []
    key_numbers: list[dict[str, Any]] = []
    limitations: list[str] = []

    for tr in tool_results:
        result = tr.get("result") or {}
        if result.get("status") != "ok":
            limitations.append(f"{tr['tool']}: {result.get('reason') or 'unavailable'}")
            continue
        sections.append({
            "heading": f"{tr['tool']}",
            "content_md": "```json\n" + json.dumps(result, ensure_ascii=False, indent=2)[:1200] + "\n```",
            "source_tools": [tr["tool"]],
        })
        if "estimated_demand_mcm_year" in result:
            key_numbers.append({"label": "Estimated annual demand", "value": str(result["estimated_demand_mcm_year"]), "unit": "MCM/year", "source_tool": tr["tool"]})
        if "estimated_supply_mcm_year" in result:
            key_numbers.append({"label": "Estimated annual supply", "value": str(result["estimated_supply_mcm_year"]), "unit": "MCM/year", "source_tool": tr["tool"]})
        if "estimated_deficit_mcm_year" in result:
            key_numbers.append({"label": "Estimated annual deficit", "value": str(result["estimated_deficit_mcm_year"]), "unit": "MCM/year", "source_tool": tr["tool"]})

    if error:
        limitations.append(f"LLM generation failed; deterministic fallback used. Reason: {error}")
    else:
        limitations.append("LLM is not configured; this is a deterministic fallback report — sections show raw tool output.")

    return {
        "title": (topic or "Nahrain AI report")[:80],
        "scope": {
            "topic": topic,
            "governorate": governorate,
            "river": river,
            "scenario": scenario_id,
        },
        "language": "en",
        "summary": "Deterministic fallback report; see sections for raw tool output.",
        "sections": sections or [{
            "heading": "No data",
            "content_md": "No tool results available for this topic.",
            "source_tools": [],
        }],
        "key_numbers": key_numbers,
        "limitations": limitations,
        "recommendations": [],
        "_model": None,
        "_fallback_used": False,
    }
