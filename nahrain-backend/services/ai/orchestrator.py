"""AI Orchestrator: classify → plan → execute (via registry) → generate answer.

Phase 3 — registry-driven. Tool execution, intent semantics, entity normalization
and geography facts are pulled from the registries rather than hardcoded here.
The orchestrator's job is:
  1. Load conversation history (DB if persisted).
  2. Run the LLM classifier; the validator coerces the output against the registries.
  3. Build a tool plan from intent defaults + LLM-proposed tools + needs flags.
  4. Execute every tool through the tool registry (validated args, async-or-sync).
  5. Hand the tool results + system prompt + history to the answer model.
  6. Persist the turn and return the full payload (lean by default, rich with debug=true).
"""
import asyncio
import json
import logging
import time
from typing import Any, Optional

from config import (
    AI_CHAT_ANSWER_MAX_TOKENS,
    AI_CHAT_HISTORY_TURNS,
    AI_MAX_ML_CALLS_PER_REQUEST,
    AI_MAX_SIMULATION_CALLS_PER_REQUEST,
    AI_MAX_TOOL_CALLS_PER_REQUEST,
)

from .intent_classifier import classify_intent
from .prompts.system import SYSTEM_PROMPT
from .provider.openrouter import (
    OpenRouterClient,
    OpenRouterError,
    openrouter_client,
)
from .registry import geography as geography_registry
from .registry import intents as intent_registry
from .registry import tools as tool_registry
from .registry.arg_canon import canonical_key
from .notify import notify_pending_capture
from .store import ai_store

logger = logging.getLogger(__name__)


GEOGRAPHY_TRIGGER_TOKENS = (
    "upstream", "downstream", "tributary", "before", "after", "flows",
    "first reach", "reach first", "north of", "south of", "between",
    "أعلى", "أسفل", "قبل", "بعد", "شمال", "جنوب", "مصب", "منبع",
)

# First-person experiential markers. When present, we force an expert-knowledge
# capture instead of trusting the LLM classifier (which is inconsistent about it).
EXPERT_CAPTURE_TRIGGERS = (
    "من تجربتي", "من خبرتي", "حسب خبرتي", "حسب تجربتي", "بحكم خبرتي", "بحكم تجربتي",
    "في تجربتي", "لاحظت", "لاحظنا", "خبرتي تقول", "القاعدة عندنا", "نصيحة ميدانية",
    "from my experience", "in my experience", "i've noticed", "i have noticed",
    "i've observed", "we've found", "in the field", "rule of thumb", "as an expert",
)


class Orchestrator:
    def __init__(self, client: Optional[OpenRouterClient] = None) -> None:
        self.client = client or openrouter_client

    async def run(
        self,
        user_message: str,
        history: Optional[list[dict[str, Any]]] = None,
        *,
        conversation_id: Optional[str] = None,
        persist: bool = True,
        expert_id: Optional[str] = None,
    ) -> dict[str, Any]:
        start = time.perf_counter()

        # ---- Conversation handling ----
        conversation: Optional[dict[str, Any]] = None
        if conversation_id:
            conversation = ai_store.get_conversation(conversation_id)
            if conversation is None:
                conversation = ai_store.create_conversation()
                conversation_id = conversation["id"]
            db_history = ai_store.get_history(conversation_id, limit=20)
            history = [{"role": h["role"], "content": h["content"]} for h in db_history]
        elif persist:
            conversation = ai_store.create_conversation()
            conversation_id = conversation["id"]
            history = history or []
        else:
            history = history or []

        # ---- Classification (LLM-first, validated, fallback safe) ----
        classification = await classify_intent(user_message, history=history, client=self.client)
        if _should_force_geography(user_message, classification):
            classification["needs"]["geography_context"] = True
        if _should_force_expert_capture(user_message, classification):
            classification["needs"]["expert_capture"] = True

        # ---- Plan + execute tools via the registry ----
        rejected_plan: list[dict[str, Any]] = []
        plan = self._build_plan(classification, user_message, rejected_plan, expert_id=expert_id)
        tool_results = await self._execute_plan(plan, rejected_plan)

        # ---- Answer generation ----
        if self.client.is_configured:
            try:
                answer = await self._generate_answer(
                    user_message, history, classification, tool_results
                )
            except OpenRouterError as e:
                logger.warning("Answer generation failed: %s", e)
                answer = self._unconfigured_answer(classification, tool_results, error=str(e))
        else:
            answer = self._unconfigured_answer(classification, tool_results)

        elapsed_ms = round((time.perf_counter() - start) * 1000, 1)

        tool_call_summary = [
            {
                "tool": t["tool"],
                "args": t["args"],
                "status": (t.get("result") or {}).get("status", "error"),
                "latency_ms": (t.get("result") or {}).get("_tool_meta", {}).get("latency_ms"),
                "warnings": (t.get("result") or {}).get("_tool_meta", {}).get("warnings") or [],
            }
            for t in tool_results
        ]

        sources = _build_sources(tool_results)
        meta = _build_meta(classification, tool_results)

        if persist and conversation_id:
            try:
                ai_store.append_message(conversation_id, "user", user_message)
                ai_store.append_message(
                    conversation_id,
                    "assistant",
                    answer["content"],
                    model=answer.get("model"),
                    fallback_used=answer.get("fallback_used", False),
                    latency_ms=elapsed_ms,
                    classification=classification,
                    tool_calls=tool_call_summary,
                )
            except Exception:
                logger.exception("Failed to persist conversation %s", conversation_id)

        # ---- metrics (best-effort; never blocks the response) ----
        try:
            sim_count = sum(1 for tc in tool_call_summary if (tool_registry.get_tool(tc["tool"]) or {}).get("category") == "simulation")
            pred_count = sum(1 for tc in tool_call_summary if (tool_registry.get_tool(tc["tool"]) or {}).get("category") == "prediction")
            ai_store.record_metric(
                conversation_id=conversation_id,
                message_id=None,
                intent=classification.get("intent"),
                language=classification.get("language"),
                classifier_source=classification.get("source"),
                classifier_confidence=classification.get("confidence"),
                model=answer.get("model"),
                fallback_used=bool(answer.get("fallback_used")),
                latency_ms=elapsed_ms,
                tool_count=len(tool_call_summary),
                simulation_count=sim_count,
                prediction_count=pred_count,
                is_scenario=meta.get("is_scenario", False),
                live_data_used=meta.get("live_data_used", False),
                expert_knowledge_used=meta.get("expert_knowledge_used", False),
                rejected_count=len(rejected_plan),
            )
        except Exception:
            logger.exception("Failed to record AI metric")

        return {
            "answer": answer["content"],
            "model": answer.get("model"),
            "fallback_used": answer.get("fallback_used", False),
            "latency_ms": elapsed_ms,
            "conversation_id": conversation_id,
            "sources": sources,
            "meta": meta,
            "classification": classification,
            "tool_calls": tool_call_summary,
            "tool_results": tool_results,
            "rejected_tools": rejected_plan,
        }

    # ---------------- Planning ----------------

    def _build_plan(
        self,
        classification: dict[str, Any],
        user_message: str,
        rejected: list[dict[str, Any]],
        *,
        expert_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        intent = classification.get("intent")
        entities = classification.get("entities") or {}
        needs = classification.get("needs") or {}

        plan: list[dict[str, Any]] = []

        # 1. Take any LLM-proposed tools (already validated by the validator).
        for proposed in classification.get("tool_plan") or []:
            plan.append({"tool": proposed["tool"], "args": dict(proposed.get("args") or {})})

        # 2. Augment from intent + needs defaults.
        plan.extend(self._derive_plan_from_needs(intent, entities, needs, user_message))

        # 3. Canonical dedup. canonical_key folds: sign of reduction args,
        #    entity-id aliases, numeric-string vs number, float precision.
        seen: set[str] = set()
        deduped: list[dict[str, Any]] = []
        for item in plan:
            key = canonical_key(item["tool"], item.get("args"))
            if key in seen:
                rejected.append({
                    "tool": item["tool"],
                    "args": item.get("args"),
                    "reason": "duplicate (canonical args match an earlier call)",
                })
                continue
            seen.add(key)
            deduped.append(item)

        # 4. Apply per-category caps to keep request cost bounded.
        capped = self._apply_call_caps(deduped, rejected)

        # 5. Keep at most one capture per request (the entity-richest one). The
        #    LLM-proposed plan and the needs-derived plan can both add a
        #    savePendingExpertKnowledge, which would create duplicate pending rows.
        saves = [it for it in capped if it["tool"] == "savePendingExpertKnowledge"]
        if len(saves) > 1:
            def _entity_score(it):
                payload = (it.get("args") or {}).get("payload")
                ent = (payload.get("entities") if isinstance(payload, dict) else None) or {}
                return sum(1 for v in (ent.values() if isinstance(ent, dict) else []) if v)
            keep = max(saves, key=_entity_score)
            capped = [
                it for it in capped
                if it["tool"] != "savePendingExpertKnowledge" or it is keep
            ]

        # 6. Attribute any capture to the logged-in expert. We force expert_id
        #    from the authenticated session rather than trusting the LLM, so a
        #    captured insight always carries the real author (or None if anon).
        for item in capped:
            if item["tool"] == "savePendingExpertKnowledge":
                payload = item.setdefault("args", {}).setdefault("payload", {})
                if isinstance(payload, dict):
                    payload["expert_id"] = expert_id

        return capped

    @staticmethod
    def _apply_call_caps(
        plan: list[dict[str, Any]], rejected: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        accepted: list[dict[str, Any]] = []
        sim_count = 0
        ml_count = 0
        for item in plan:
            if len(accepted) >= AI_MAX_TOOL_CALLS_PER_REQUEST:
                rejected.append({
                    "tool": item["tool"],
                    "args": item.get("args"),
                    "reason": f"max total tool calls per request reached ({AI_MAX_TOOL_CALLS_PER_REQUEST})",
                })
                continue
            spec = tool_registry.get_tool(item["tool"]) or {}
            category = spec.get("category")
            if category == "simulation" and sim_count >= AI_MAX_SIMULATION_CALLS_PER_REQUEST:
                rejected.append({
                    "tool": item["tool"],
                    "args": item.get("args"),
                    "reason": f"max simulation calls per request reached ({AI_MAX_SIMULATION_CALLS_PER_REQUEST})",
                })
                continue
            if category == "prediction" and ml_count >= AI_MAX_ML_CALLS_PER_REQUEST:
                rejected.append({
                    "tool": item["tool"],
                    "args": item.get("args"),
                    "reason": f"max ML calls per request reached ({AI_MAX_ML_CALLS_PER_REQUEST})",
                })
                continue
            accepted.append(item)
            if category == "simulation":
                sim_count += 1
            elif category == "prediction":
                ml_count += 1
        return accepted

    def _derive_plan_from_needs(
        self,
        intent: Optional[str],
        entities: dict[str, Any],
        needs: dict[str, bool],
        user_message: str,
    ) -> list[dict[str, Any]]:
        gov = _first(entities.get("governorates"))
        river = _first(entities.get("rivers"))
        dam = _first(entities.get("dams"))
        location = _first(entities.get("locations")) or gov
        horizon = entities.get("time_horizon_days")
        percent = _first(entities.get("percentages"))
        plan: list[dict[str, Any]] = []

        if needs.get("platform_data"):
            if intent == "river_analysis" or (river and intent != "scenario_simulation"):
                plan.append({"tool": "getRiverStatus", "args": {"river_name": river}})
            if intent == "dam_analysis" or dam:
                plan.append({"tool": "getDamStatus", "args": {"dam_name": dam}})
            if intent in {"governorate_analysis", "current_status_question", "comparison", "decision_recommendation", "report_request"} or gov:
                if gov:
                    plan.append({"tool": "getGovernorateStatus", "args": {"governorate_name": gov}})
                else:
                    plan.append({"tool": "getSystemOverview", "args": {}})
            if intent == "water_quality_question" and (location or gov):
                plan.append({"tool": "getWaterQuality", "args": {"location": location or gov}})
            if intent == "salinity_question" and (location or gov):
                plan.append({"tool": "getSalinity", "args": {"location": location or gov}})
            if _is_rainfall_question(user_message) and (gov or location):
                plan.append({"tool": "getRainfall", "args": {"region": gov or location}})

        if needs.get("prediction"):
            if intent == "risk_prediction" and gov:
                plan.append({"tool": "predictDaysToCritical", "args": {"governorate_name": gov}})
                plan.append({"tool": "predictGovernorateRisk", "args": {"governorate_name": gov, "horizon_days": horizon}})
            elif gov:
                plan.append({"tool": "predictGovernorateRisk", "args": {"governorate_name": gov, "horizon_days": horizon}})

        if needs.get("simulation"):
            text = (user_message or "").lower()
            if "rain" in text or "مطر" in user_message or "أمطار" in user_message:
                if percent is not None:
                    plan.append({"tool": "runRainfallDecreaseScenario", "args": {"rainfall_change_percent": percent}})
                else:
                    plan.append({"tool": "runCustomWaterScenario", "args": {}})
            elif "demand" in text or "consumption" in text or "استهلاك" in user_message:
                if percent is not None:
                    plan.append({"tool": "runConsumptionIncreaseScenario", "args": {"demand_change_percent": percent}})
                else:
                    plan.append({"tool": "runCustomWaterScenario", "args": {}})
            elif percent is not None:
                plan.append({"tool": "runInflowReductionScenario", "args": {"river": river, "reduction_percent": abs(percent)}})
            else:
                plan.append({"tool": "runCustomWaterScenario", "args": {}})

        if needs.get("expert_knowledge"):
            plan.append({
                "tool": "searchExpertKnowledge",
                "args": {
                    "query": (entities.get("topics") or [None])[0] or gov or river or "",
                    "filters": {"governorate": gov, "river": river},
                },
            })

        if needs.get("expert_capture"):
            plan.append({
                "tool": "savePendingExpertKnowledge",
                "args": {
                    "payload": {
                        "content": user_message,
                        "entities": {
                            "governorate": gov,
                            "river": river,
                            "dam": dam,
                        },
                    }
                },
            })

        if needs.get("geography_context"):
            plan.append({
                "tool": "getGeographyContext",
                "args": {"entity": gov, "river": river},
            })

        return plan

    # ---------------- Execution ----------------

    async def _execute_plan(
        self, plan: list[dict[str, Any]], rejected: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for call in plan:
            ok, warnings = tool_registry.validate_call(call["tool"], call.get("args"))
            if not ok:
                rejected.append({"tool": call["tool"], "args": call.get("args"), "warnings": warnings})
                results.append({
                    "tool": call["tool"],
                    "args": call.get("args") or {},
                    "result": {
                        "status": "error",
                        "source": "tool_registry",
                        "reason": warnings[0] if warnings else "Invalid tool call",
                    },
                })
                continue
            payload = await tool_registry.execute(call["tool"], call.get("args") or {})
            results.append({
                "tool": call["tool"],
                "args": call.get("args") or {},
                "result": payload,
            })
            # Fire-and-forget: ping n8n so a human reviewer gets notified of the
            # freshly-captured pending entry. Never blocks or breaks the turn.
            if (
                call["tool"] == "savePendingExpertKnowledge"
                and isinstance(payload, dict)
                and payload.get("status") == "ok"
                and payload.get("id")
            ):
                asyncio.create_task(notify_pending_capture(payload["id"]))
        return results

    # ---------------- Answer generation ----------------

    async def _generate_answer(
        self,
        user_message: str,
        history: list[dict[str, Any]],
        classification: dict[str, Any],
        tool_results: list[dict[str, Any]],
    ) -> dict[str, Any]:
        messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]

        for turn in history[-AI_CHAT_HISTORY_TURNS:]:
            role = turn.get("role")
            content = (turn.get("content") or "").strip()
            if role not in {"user", "assistant"} or not content:
                continue
            messages.append({"role": role, "content": content})

        if tool_results:
            messages.append({"role": "system", "content": self._format_tool_context(classification, tool_results)})

        messages.append({"role": "user", "content": user_message})

        return await self.client.chat(messages, temperature=0.5, max_tokens=AI_CHAT_ANSWER_MAX_TOKENS)

    @staticmethod
    def _format_tool_context(
        classification: dict[str, Any], tool_results: list[dict[str, Any]]
    ) -> str:
        intent = classification.get("intent")
        needs = classification.get("needs") or {}
        lines = [
            "Nahrain AI internal context (not visible to the user).",
            f"Classified intent: {intent}",
            f"Needs flags: {json.dumps(needs)}",
            "Tool results follow as JSON. Use them to ground your answer. "
            "If status is 'unavailable' or 'error', do NOT invent a value — say so naturally.",
            "Distinguish source categories (platform_data / prediction / simulation / "
            "expert_knowledge / geography / weather) but do NOT force rigid headers unless "
            "the user asked for a structured report.",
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

    @staticmethod
    def _unconfigured_answer(
        classification: dict[str, Any],
        tool_results: list[dict[str, Any]],
        error: Optional[str] = None,
    ) -> dict[str, Any]:
        msg = (
            "OpenRouter is not configured on this backend, so I can't generate a natural "
            "language answer yet. Set OPENROUTER_API_KEY to enable the AI orchestrator."
        )
        if error:
            msg += f"\n\nLast LLM error: {error}"
        if tool_results:
            msg += "\n\nTool results captured (raw):\n"
            msg += json.dumps(tool_results, ensure_ascii=False, indent=2, default=str)[:2000]
        return {"content": msg, "model": None, "fallback_used": False}


# ---- helpers ----

def _first(values: Any) -> Optional[Any]:
    if not values:
        return None
    if isinstance(values, list):
        return values[0] if values else None
    return values


def _is_rainfall_question(user_message: str) -> bool:
    text = (user_message or "").lower()
    return any(k in text for k in ("rain", "rainfall", "precipit", "مطر", "أمطار", "هطول"))


def _should_force_expert_capture(user_message: str, classification: dict[str, Any]) -> bool:
    """Force an expert-knowledge capture for clearly experiential statements, even
    when the LLM classifier fails to flag it (it's unreliable about this)."""
    if classification.get("needs", {}).get("expert_capture"):
        return True
    if classification.get("intent") == "expert_knowledge_capture":
        return True
    text = user_message or ""
    low = text.lower()
    return any(t in low or t in text for t in EXPERT_CAPTURE_TRIGGERS)


def _should_force_geography(user_message: str, classification: dict[str, Any]) -> bool:
    """Whenever a positional trigger appears in the user's message, force geography."""
    text = user_message or ""
    if classification.get("needs", {}).get("geography_context"):
        return True
    if any(t in text.lower() or t in text for t in GEOGRAPHY_TRIGGER_TOKENS):
        return True
    # Scenario / risk / expert-capture with a named gov or river benefits from it.
    if classification.get("intent") in {"expert_knowledge_capture", "comparison", "scenario_simulation", "risk_prediction"}:
        ents = classification.get("entities") or {}
        if ents.get("governorates") or ents.get("rivers"):
            return True
    return False


def _build_sources(tool_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compact list of which sources informed the answer. Safe to ship to the UI."""
    out: list[dict[str, Any]] = []
    for tr in tool_results:
        result = tr.get("result") or {}
        if result.get("status") != "ok":
            continue
        spec = tool_registry.get_tool(tr["tool"]) or {}
        category = spec.get("category", "tool")
        summary = _short_source_summary(category, tr["tool"], tr.get("args") or {}, result)
        out.append({
            "kind": category,
            "tool": tr["tool"],
            "args": tr.get("args") or {},
            "summary": summary,
        })
    return out


def _short_source_summary(
    category: str, tool: str, args: dict[str, Any], result: dict[str, Any]
) -> str:
    """One-sentence summary describing this source for a 'Show sources' UI panel."""
    if category == "platform_data":
        if tool == "getGovernorateStatus":
            return f"Baseline status data for governorate {args.get('governorate_name')!r}."
        if tool == "getRiverStatus":
            return f"Baseline metadata for river {args.get('river_name')!r}."
        if tool == "getDamStatus":
            return f"Baseline metadata for dam {args.get('dam_name')!r}."
        if tool == "getWaterQuality":
            return f"Composite water-quality index for {args.get('location')!r}."
        if tool == "getConsumption":
            return f"Annual demand/supply/deficit baseline for {args.get('governorate_name')!r}."
        if tool == "getSystemOverview":
            return "Country-wide baseline counts and stored status breakdown."
        return f"Platform baseline data via {tool}."
    if category == "weather":
        return f"Live WeatherAPI reading for {args.get('region')!r} (cached)."
    if category == "geography":
        what = []
        if args.get("entity"):
            what.append(f"position of {args.get('entity')}")
        if args.get("river"):
            what.append(f"flow order of {args.get('river')}")
        return "Geography reference: " + ", ".join(what or ["river/governorate context"])
    if category == "prediction":
        if tool in {"predictGovernorateRisk", "predictDaysToCritical"}:
            return f"ML prediction for {args.get('governorate_name')!r}."
        if tool == "predictRiskAllGovernorates":
            return f"Risk classifier across {result.get('count')} governorates."
        if tool == "detectAnomalies":
            return f"Anomaly scan flagged {result.get('count')} governorate(s)."
        if tool == "forecastRiverFlow":
            return f"Prophet flow forecast for {args.get('river_name')!r}."
        return f"ML prediction via {tool}."
    if category == "simulation":
        sc = result.get("scenario") or {}
        return f"Hypothetical scenario: {sc.get('type', 'custom')} ({tool})."
    if category == "expert_knowledge":
        if tool == "searchExpertKnowledge":
            n = result.get("results_count", 0)
            return f"Approved expert knowledge: {n} match(es)."
        if tool == "savePendingExpertKnowledge":
            return "User input captured as pending expert knowledge (awaiting review)."
        if tool == "listPendingExpertKnowledge":
            return f"Pending expert-knowledge queue: {len(result.get('pending') or [])} entries."
        if tool == "getSimilarCases":
            return f"Similar approved cases: {result.get('count', 0)}."
    return f"{category} source via {tool}."


def _build_meta(
    classification: dict[str, Any], tool_results: list[dict[str, Any]]
) -> dict[str, Any]:
    """Internal metadata: confidence, limitations, scenario/expert-knowledge flags.

    Intended for source-display UIs and dashboards. NOT user-facing prose.
    """
    is_scenario = False
    expert_knowledge_used = False
    data_quality_notes: list[str] = []
    model_confidences: list[dict[str, Any]] = []
    limitations: list[str] = []
    unavailable_tools: list[str] = []
    live_data = False

    for tr in tool_results:
        tool = tr["tool"]
        result = tr.get("result") or {}
        status = result.get("status")
        spec = tool_registry.get_tool(tool) or {}
        category = spec.get("category", "tool")

        if status == "unavailable":
            unavailable_tools.append(tool)
            reason = result.get("reason") or spec.get("unavailable_message")
            if reason:
                limitations.append(f"{tool}: {reason}")
            continue
        if status != "ok":
            continue

        if category == "simulation":
            is_scenario = True
            limitations.append(f"{tool}: hypothetical scenario, not a current fact.")
        if category == "weather":
            live_data = True
        if category == "platform_data":
            note = result.get("data_quality_note") or result.get("note")
            if note:
                data_quality_notes.append(f"{tool}: {note}")
        if category == "prediction":
            if "confidence" in result:
                model_confidences.append({
                    "tool": tool,
                    "confidence": result.get("confidence"),
                    "model": result.get("model"),
                })
            note = result.get("interpretation_note") or result.get("horizon_note") or result.get("note")
            if note:
                data_quality_notes.append(f"{tool}: {note}")
        if category == "expert_knowledge":
            if tool in {"searchExpertKnowledge", "getSimilarCases"} and (result.get("results_count") or result.get("count") or 0) > 0:
                expert_knowledge_used = True
            if tool == "savePendingExpertKnowledge":
                limitations.append("Expert knowledge capture is pending review; not yet trusted.")

    return {
        "is_scenario": is_scenario,
        "expert_knowledge_used": expert_knowledge_used,
        "live_data_used": live_data,
        "classifier_confidence": classification.get("confidence"),
        "classifier_source": classification.get("source"),
        "model_confidences": model_confidences,
        "data_quality_notes": data_quality_notes,
        "limitations": limitations,
        "unavailable_tools": unavailable_tools,
    }


async def run_stream(
    user_message: str,
    history: Optional[list[dict[str, Any]]] = None,
    *,
    conversation_id: Optional[str] = None,
    persist: bool = True,
    expert_id: Optional[str] = None,
):
    """Async generator emitting SSE-shaped events for a chat turn.

    Events yielded:
      {"type": "meta",  "conversation_id", "sources", "meta", "classification_intent"}
      {"type": "delta", "text": "..."}        (zero or more)
      {"type": "done",  "model", "fallback_used", "latency_ms"}
      {"type": "error", "error": "..."}       (any point — terminal)

    Mirrors Orchestrator.run() for conversation/tools/persistence/metrics,
    but streams the answer LLM's chunks instead of waiting for the full reply.
    """
    import time as _t
    start = _t.perf_counter()
    orch = orchestrator  # module-level instance

    if conversation_id:
        conv = ai_store.get_conversation(conversation_id)
        if conv is None:
            conv = ai_store.create_conversation()
            conversation_id = conv["id"]
        db_history = ai_store.get_history(conversation_id, limit=20)
        history = [{"role": h["role"], "content": h["content"]} for h in db_history]
    elif persist:
        conv = ai_store.create_conversation()
        conversation_id = conv["id"]
        history = history or []
    else:
        history = history or []

    try:
        classification = await classify_intent(user_message, history=history, client=orch.client)
        if _should_force_geography(user_message, classification):
            classification["needs"]["geography_context"] = True
        if _should_force_expert_capture(user_message, classification):
            classification["needs"]["expert_capture"] = True
        rejected_plan: list[dict[str, Any]] = []
        plan = orch._build_plan(classification, user_message, rejected_plan, expert_id=expert_id)
        tool_results = await orch._execute_plan(plan, rejected_plan)
    except Exception as e:
        logger.exception("Streaming pre-LLM failure")
        yield {"type": "error", "error": f"pre-llm: {e}"}
        return

    sources = _build_sources(tool_results)
    meta = _build_meta(classification, tool_results)

    yield {
        "type": "meta",
        "conversation_id": conversation_id,
        "sources": sources,
        "meta": meta,
        "classification_intent": classification.get("intent"),
    }

    full_text_parts: list[str] = []
    final_model: Optional[str] = None
    fallback_used = False

    if not orch.client.is_configured:
        stub = orch._unconfigured_answer(classification, tool_results)
        full_text_parts.append(stub["content"])
        yield {"type": "delta", "text": stub["content"]}
    else:
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        for turn in (history or [])[-AI_CHAT_HISTORY_TURNS:]:
            role = turn.get("role")
            content = (turn.get("content") or "").strip()
            if role in {"user", "assistant"} and content:
                messages.append({"role": role, "content": content})
        if tool_results:
            messages.append({
                "role": "system",
                "content": orch._format_tool_context(classification, tool_results),
            })
        messages.append({"role": "user", "content": user_message})

        try:
            async for evt in orch.client.chat_stream(
                messages,
                temperature=0.5,
                max_tokens=AI_CHAT_ANSWER_MAX_TOKENS,
            ):
                t = evt.get("type")
                if t == "delta":
                    text = evt.get("text") or ""
                    if text:
                        full_text_parts.append(text)
                        yield {"type": "delta", "text": text}
                elif t == "done":
                    final_model = evt.get("model")
                    fallback_used = bool(evt.get("fallback_used"))
                elif t == "error":
                    yield {"type": "error", "error": evt.get("error") or "stream error"}
        except Exception as e:
            logger.exception("Streaming answer failed")
            yield {"type": "error", "error": str(e)}

    elapsed_ms = round((_t.perf_counter() - start) * 1000, 1)
    full_text = "".join(full_text_parts)

    tool_call_summary = [
        {
            "tool": t["tool"],
            "args": t["args"],
            "status": (t.get("result") or {}).get("status", "error"),
            "latency_ms": (t.get("result") or {}).get("_tool_meta", {}).get("latency_ms"),
            "warnings": (t.get("result") or {}).get("_tool_meta", {}).get("warnings") or [],
        }
        for t in tool_results
    ]

    if persist and conversation_id and full_text:
        try:
            ai_store.append_message(conversation_id, "user", user_message)
            ai_store.append_message(
                conversation_id,
                "assistant",
                full_text,
                model=final_model,
                fallback_used=fallback_used,
                latency_ms=elapsed_ms,
                classification=classification,
                tool_calls=tool_call_summary,
            )
        except Exception:
            logger.exception("Failed to persist streamed conversation %s", conversation_id)

    try:
        sim_count = sum(1 for tc in tool_call_summary if (tool_registry.get_tool(tc["tool"]) or {}).get("category") == "simulation")
        pred_count = sum(1 for tc in tool_call_summary if (tool_registry.get_tool(tc["tool"]) or {}).get("category") == "prediction")
        ai_store.record_metric(
            conversation_id=conversation_id,
            message_id=None,
            intent=classification.get("intent"),
            language=classification.get("language"),
            classifier_source=classification.get("source"),
            classifier_confidence=classification.get("confidence"),
            model=final_model,
            fallback_used=fallback_used,
            latency_ms=elapsed_ms,
            tool_count=len(tool_call_summary),
            simulation_count=sim_count,
            prediction_count=pred_count,
            is_scenario=meta.get("is_scenario", False),
            live_data_used=meta.get("live_data_used", False),
            expert_knowledge_used=meta.get("expert_knowledge_used", False),
            rejected_count=len(rejected_plan),
        )
    except Exception:
        logger.exception("Failed to record streaming metric")

    yield {
        "type": "done",
        "model": final_model,
        "fallback_used": fallback_used,
        "latency_ms": elapsed_ms,
    }


orchestrator = Orchestrator()
