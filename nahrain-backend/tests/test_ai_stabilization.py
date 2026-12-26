"""Regression tests for the stabilization pass.

These tests bypass the live LLM by:
  (a) testing pure helpers directly (canonical_key, _apply_call_caps), and
  (b) stubbing the orchestrator's classifier / OpenRouter client so the rest
      of the pipeline (planner, dedup, guardrails, tool execution, sources/meta
      assembly, response shape) runs deterministically without network calls.
"""
import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient


# ---------- canonical key: unit ----------

def test_canonical_key_collapses_sign_for_reduction_scenarios():
    from services.ai.registry.arg_canon import canonical_key

    k_pos = canonical_key("runInflowReductionScenario", {"river": "tigris", "reduction_percent": 20})
    k_neg = canonical_key("runInflowReductionScenario", {"river": "tigris", "reduction_percent": -20})
    assert k_pos == k_neg


def test_canonical_key_collapses_string_vs_number_and_entity_aliases():
    from services.ai.registry.arg_canon import canonical_key

    k_str = canonical_key("runInflowReductionScenario", {"river": "Tigris", "reduction_percent": "20"})
    k_num = canonical_key("runInflowReductionScenario", {"river": "tigris", "reduction_percent": 20.0})
    assert k_str == k_num


def test_canonical_key_collapses_governorate_aliases():
    from services.ai.registry.arg_canon import canonical_key
    from services.ai.registry.entities import entity_registry

    entity_registry.load()
    k1 = canonical_key("getGovernorateStatus", {"governorate_name": "Nasiriyah"})
    k2 = canonical_key("getGovernorateStatus", {"governorate_name": "ذي قار"})
    k3 = canonical_key("getGovernorateStatus", {"governorate_name": "dhi_qar"})
    assert k1 == k2 == k3


def test_canonical_key_distinguishes_different_intents():
    from services.ai.registry.arg_canon import canonical_key

    k_inflow = canonical_key("runInflowReductionScenario", {"river": "tigris", "reduction_percent": 20})
    k_rain = canonical_key("runRainfallDecreaseScenario", {"rainfall_change_percent": -20})
    assert k_inflow != k_rain


def test_canonical_key_rainfall_decrease_sign_is_canonical_negative():
    from services.ai.registry.arg_canon import canonical_key

    k_pos = canonical_key("runRainfallDecreaseScenario", {"rainfall_change_percent": 30})
    k_neg = canonical_key("runRainfallDecreaseScenario", {"rainfall_change_percent": -30})
    assert k_pos == k_neg


# ---------- planner: dedup and guardrails ----------

def _stub_classification(
    *,
    intent: str = "scenario_simulation",
    needs: dict[str, bool] | None = None,
    entities: dict[str, Any] | None = None,
    tool_plan: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    from services.ai.registry.validator import EMPTY_ENTITIES, EMPTY_NEEDS

    return {
        "intent": intent,
        "confidence": 1.0,
        "language": "en",
        "entities": {**EMPTY_ENTITIES, **(entities or {})},
        "needs": {**EMPTY_NEEDS, **(needs or {})},
        "tool_plan": tool_plan or [],
        "source": "test_stub",
        "warnings": [],
    }


def test_build_plan_collapses_tigris_20pct_duplicate():
    """The Tigris 20% issue: positive + negative reduction_percent should fold."""
    from services.ai.orchestrator import Orchestrator

    orch = Orchestrator()
    classification = _stub_classification(
        intent="scenario_simulation",
        needs={"simulation": True},
        entities={"rivers": ["tigris"], "percentages": [-20.0]},
        tool_plan=[
            # LLM-proposed call with negative sign (treats -20 as "drop by 20")
            {"tool": "runInflowReductionScenario", "args": {"river": "tigris", "reduction_percent": -20}},
        ],
    )
    rejected: list[dict[str, Any]] = []
    plan = orch._build_plan(classification, "What if Tigris inflow drops by 20%?", rejected)

    sim_calls = [p for p in plan if p["tool"] == "runInflowReductionScenario"]
    assert len(sim_calls) == 1, f"Expected dedup to leave 1 call, got {len(sim_calls)}: {sim_calls}"
    # And the rejected list should record the duplicate.
    assert any(
        r["tool"] == "runInflowReductionScenario" and "duplicate" in r["reason"]
        for r in rejected
    )


def test_build_plan_enforces_total_cap():
    from services.ai.orchestrator import Orchestrator
    from config import AI_MAX_TOOL_CALLS_PER_REQUEST

    orch = Orchestrator()
    plan_items = [
        {"tool": "getGovernorateStatus", "args": {"governorate_name": gov}}
        for gov in [
            "basra", "baghdad", "wasit", "maysan", "muthanna",
            "diwaniyah", "najaf", "karbala", "babil", "kirkuk",
        ]
    ]
    classification = _stub_classification(
        intent="comparison",
        needs={"platform_data": True},
        tool_plan=plan_items,
    )
    rejected: list[dict[str, Any]] = []
    plan = orch._build_plan(classification, "compare lots of governorates", rejected)
    assert len(plan) <= AI_MAX_TOOL_CALLS_PER_REQUEST
    assert any("max total tool calls" in r["reason"] for r in rejected)


def test_build_plan_enforces_simulation_cap():
    from services.ai.orchestrator import Orchestrator
    from config import AI_MAX_SIMULATION_CALLS_PER_REQUEST

    orch = Orchestrator()
    classification = _stub_classification(
        intent="scenario_simulation",
        needs={"simulation": True},
        tool_plan=[
            {"tool": "runRainfallDecreaseScenario", "args": {"rainfall_change_percent": -10}},
            {"tool": "runConsumptionIncreaseScenario", "args": {"demand_change_percent": 15}},
            {"tool": "runWaterQualityDeteriorationScenario", "args": {"quality_change": -5}},
            {"tool": "runCustomWaterScenario", "args": {"turkey_reduction": 10}},
        ],
    )
    rejected: list[dict[str, Any]] = []
    plan = orch._build_plan(classification, "lots of scenarios", rejected)
    sims = [p for p in plan if p["tool"].startswith("run")]
    assert len(sims) <= AI_MAX_SIMULATION_CALLS_PER_REQUEST
    assert any("max simulation calls" in r["reason"] for r in rejected)


# ---------- response shape via TestClient (LLM stubbed) ----------

@pytest.fixture
def stubbed_client(monkeypatch):
    """TestClient that does not hit the network. Classifier returns a fixed
    rule-based classification; OpenRouter is marked unconfigured so the
    answer takes the unconfigured-stub path. Tools still execute for real.
    """
    from main import app
    from services.ai.provider import openrouter as op_mod

    # Force client to look unconfigured -> orchestrator skips the LLM call.
    monkeypatch.setattr(op_mod.openrouter_client, "api_key", "")
    with TestClient(app) as c:
        yield c


def test_chat_response_lean_shape(stubbed_client):
    r = stubbed_client.post("/api/ai/chat", json={"message": "What is salinity?"})
    assert r.status_code == 200, r.text
    body = r.json()
    for key in ("answer", "conversation_id", "model", "fallback_used", "latency_ms", "sources", "meta"):
        assert key in body, f"missing key {key}"
    assert isinstance(body["sources"], list)
    assert isinstance(body["meta"], dict)
    # debug=false: no debug payload
    assert body.get("debug") is None


def test_chat_response_debug_false_hides_classifier_internals(stubbed_client):
    r = stubbed_client.post("/api/ai/chat", json={"message": "Status of Nasiriyah?", "debug": False})
    body = r.json()
    assert body.get("debug") is None
    # meta should NOT contain raw classifier output even outside debug
    assert "raw_classifier_output" not in body
    assert "tool_results" not in body


def test_chat_response_debug_true_exposes_internals(stubbed_client):
    r = stubbed_client.post("/api/ai/chat", json={"message": "Status of Nasiriyah?", "debug": True})
    body = r.json()
    assert body["debug"] is not None
    for key in (
        "classification", "raw_classifier_output", "classification_warnings",
        "unresolved_entities", "tool_calls", "rejected_tools", "tool_results",
    ):
        assert key in body["debug"], f"missing debug key {key}"


def test_meta_block_has_required_keys(stubbed_client):
    r = stubbed_client.post("/api/ai/chat", json={"message": "What if Tigris drops by 20%?"})
    meta = r.json()["meta"]
    for key in (
        "is_scenario", "expert_knowledge_used", "live_data_used",
        "classifier_confidence", "classifier_source",
        "model_confidences", "data_quality_notes", "limitations", "unavailable_tools",
    ):
        assert key in meta, f"meta missing {key}"


# ---------- admin auth ----------

def test_admin_endpoints_open_by_default(stubbed_client):
    """With AI_REQUIRE_ADMIN_AUTH=false (default), admin endpoints respond normally."""
    for path in ("/api/ai/expert-knowledge", "/api/ai/expert-knowledge/pending", "/api/ai/registry"):
        r = stubbed_client.get(path)
        assert r.status_code == 200, f"{path} returned {r.status_code}: {r.text}"


def test_admin_endpoints_protected_when_required(monkeypatch):
    """Force require-admin on. Endpoints should reject without the header."""
    import config as cfg
    from main import app
    from services.ai.provider import openrouter as op_mod
    from services.ai import auth as auth_mod

    monkeypatch.setattr(op_mod.openrouter_client, "api_key", "")
    monkeypatch.setattr(cfg, "AI_REQUIRE_ADMIN_AUTH", True)
    monkeypatch.setattr(cfg, "AI_ADMIN_TOKEN", "secret-token-123")
    monkeypatch.setattr(auth_mod, "AI_REQUIRE_ADMIN_AUTH", True)
    monkeypatch.setattr(auth_mod, "AI_ADMIN_TOKEN", "secret-token-123")

    with TestClient(app) as c:
        # Without header → 401
        r = c.get("/api/ai/expert-knowledge")
        assert r.status_code == 401, r.text
        r = c.get("/api/ai/registry")
        assert r.status_code == 401
        r = c.post("/api/ai/expert-knowledge/fake-id/approve", json={"approver": "x"})
        assert r.status_code == 401

        # With wrong token → 401
        r = c.get("/api/ai/expert-knowledge", headers={"X-Admin-Token": "wrong"})
        assert r.status_code == 401

        # With right token → not 401 (may be 404 if id missing, that's fine)
        r = c.get("/api/ai/expert-knowledge", headers={"X-Admin-Token": "secret-token-123"})
        assert r.status_code == 200
        r = c.get("/api/ai/registry", headers={"X-Admin-Token": "secret-token-123"})
        assert r.status_code == 200


def test_admin_misconfigured_fails_closed(monkeypatch):
    """Require-admin on but no token configured → 503, not silently open."""
    import config as cfg
    from main import app
    from services.ai.provider import openrouter as op_mod
    from services.ai import auth as auth_mod

    monkeypatch.setattr(op_mod.openrouter_client, "api_key", "")
    monkeypatch.setattr(cfg, "AI_REQUIRE_ADMIN_AUTH", True)
    monkeypatch.setattr(cfg, "AI_ADMIN_TOKEN", "")
    monkeypatch.setattr(auth_mod, "AI_REQUIRE_ADMIN_AUTH", True)
    monkeypatch.setattr(auth_mod, "AI_ADMIN_TOKEN", "")

    with TestClient(app) as c:
        r = c.get("/api/ai/registry", headers={"X-Admin-Token": "anything"})
        assert r.status_code == 503
