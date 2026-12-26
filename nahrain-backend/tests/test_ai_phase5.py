"""Regression tests for Phase 5 (analytics, reports, voice, model comparison).

All tests bypass the live LLM by stubbing the OpenRouter client to look
unconfigured. The deterministic fallback paths are exercised.
"""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def stubbed_client(monkeypatch):
    from main import app
    from services.ai.provider import openrouter as op_mod

    monkeypatch.setattr(op_mod.openrouter_client, "api_key", "")
    with TestClient(app) as c:
        yield c


# ---------- 5A. Analytics ----------

def test_analytics_summary_endpoint_exists_and_returns_shape(stubbed_client):
    # Fire a chat first so there's at least one metric row.
    stubbed_client.post("/api/ai/chat", json={"message": "What is salinity?"})
    r = stubbed_client.get("/api/ai/analytics/summary")
    assert r.status_code == 200, r.text
    body = r.json()
    for key in (
        "total_requests", "error_count", "fallback_used", "scenario_count",
        "live_data_count", "expert_knowledge_count", "rejected_total",
        "avg_tool_count", "avg_simulation_count", "avg_prediction_count",
        "avg_classifier_confidence", "latency_ms",
        "by_intent", "by_model", "by_language",
    ):
        assert key in body, f"summary missing {key}"
    assert body["total_requests"] >= 1
    lat = body["latency_ms"]
    for k in ("p50", "p90", "p95", "p99", "min", "max", "samples"):
        assert k in lat


def test_analytics_recent_returns_rows(stubbed_client):
    stubbed_client.post("/api/ai/chat", json={"message": "Status of Nasiriyah?"})
    r = stubbed_client.get("/api/ai/analytics/recent?limit=10")
    assert r.status_code == 200
    body = r.json()
    assert "rows" in body
    assert len(body["rows"]) >= 1
    sample = body["rows"][0]
    for key in ("id", "request_at", "intent", "latency_ms"):
        assert key in sample


def test_analytics_protected_when_required(monkeypatch):
    import config as cfg
    from main import app
    from services.ai.provider import openrouter as op_mod
    from services.ai import auth as auth_mod

    monkeypatch.setattr(op_mod.openrouter_client, "api_key", "")
    monkeypatch.setattr(cfg, "AI_REQUIRE_ADMIN_AUTH", True)
    monkeypatch.setattr(cfg, "AI_ADMIN_TOKEN", "secret-x")
    monkeypatch.setattr(auth_mod, "AI_REQUIRE_ADMIN_AUTH", True)
    monkeypatch.setattr(auth_mod, "AI_ADMIN_TOKEN", "secret-x")

    with TestClient(app) as c:
        r = c.get("/api/ai/analytics/summary")
        assert r.status_code == 401
        r = c.get("/api/ai/analytics/recent")
        assert r.status_code == 401
        r = c.get("/api/ai/analytics/summary", headers={"X-Admin-Token": "secret-x"})
        assert r.status_code == 200


# ---------- 5B. Reports ----------

def test_reports_generate_returns_structured_shape(stubbed_client):
    r = stubbed_client.post(
        "/api/ai/reports/generate",
        json={"topic": "water quality", "governorate": "basra"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    for key in ("report", "sources", "meta", "latency_ms"):
        assert key in body
    rep = body["report"]
    for key in ("title", "scope", "language", "summary", "sections", "key_numbers", "limitations", "recommendations"):
        assert key in rep, f"report missing {key}"
    assert rep["scope"]["governorate"] == "basra"
    # With no LLM configured the fallback should still produce at least one section.
    assert len(rep["sections"]) >= 1


def test_reports_generate_scenario_scoped(stubbed_client):
    r = stubbed_client.post(
        "/api/ai/reports/generate",
        json={"topic": "drought impact", "scenario_id": "drought_2025"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["report"]["scope"]["scenario"] == "drought_2025"
    tools = [s["tool"] for s in body["sources"]]
    assert "runScenarioPreset" in tools


# ---------- 5C. Voice / ASR ----------

def test_voice_health_when_unconfigured(stubbed_client, monkeypatch):
    monkeypatch.setenv("AI_ASR_PROVIDER_API_KEY", "")
    import config as cfg
    monkeypatch.setattr(cfg, "AI_ASR_PROVIDER_API_KEY", "")
    r = stubbed_client.get("/api/ai/voice/health")
    assert r.status_code == 200
    body = r.json()
    assert body["configured"] is False
    assert body["model"] is None


def test_voice_transcribe_503_when_unconfigured(stubbed_client, monkeypatch):
    import config as cfg
    monkeypatch.setattr(cfg, "AI_ASR_PROVIDER_API_KEY", "")
    from services.ai import voice as voice_mod
    monkeypatch.setattr(voice_mod, "AI_ASR_PROVIDER_API_KEY", "")
    r = stubbed_client.post(
        "/api/ai/voice/transcribe",
        files={"audio": ("test.webm", b"fake-audio-bytes", "audio/webm")},
    )
    assert r.status_code == 503, r.text


def test_voice_transcribe_rejects_oversize(stubbed_client, monkeypatch):
    import config as cfg
    from services.ai import voice as voice_mod
    monkeypatch.setattr(cfg, "AI_ASR_PROVIDER_API_KEY", "fake")
    monkeypatch.setattr(voice_mod, "AI_ASR_PROVIDER_API_KEY", "fake")
    monkeypatch.setattr(voice_mod, "AI_ASR_MAX_AUDIO_BYTES", 10)
    r = stubbed_client.post(
        "/api/ai/voice/transcribe",
        files={"audio": ("big.webm", b"a" * 100, "audio/webm")},
    )
    assert r.status_code == 502, r.text
    assert "exceeds" in r.json()["detail"]["error"]


# ---------- 5D. Model comparison ----------

def test_compare_models_503_when_unconfigured(stubbed_client):
    r = stubbed_client.post(
        "/api/ai/compare-models",
        json={"message": "hello", "models": ["a/x", "b/y"]},
    )
    # Either 401 (auth required) — no; auth is off by default — or 503 (unconfigured).
    assert r.status_code in (503,), r.text


def test_compare_models_admin_protected(monkeypatch):
    import config as cfg
    from main import app
    from services.ai.provider import openrouter as op_mod
    from services.ai import auth as auth_mod

    monkeypatch.setattr(op_mod.openrouter_client, "api_key", "")
    monkeypatch.setattr(cfg, "AI_REQUIRE_ADMIN_AUTH", True)
    monkeypatch.setattr(cfg, "AI_ADMIN_TOKEN", "secret-y")
    monkeypatch.setattr(auth_mod, "AI_REQUIRE_ADMIN_AUTH", True)
    monkeypatch.setattr(auth_mod, "AI_ADMIN_TOKEN", "secret-y")

    with TestClient(app) as c:
        r = c.post("/api/ai/compare-models", json={"message": "x", "models": ["a/b"]})
        assert r.status_code == 401


def test_compare_models_validates_input(stubbed_client):
    r = stubbed_client.post("/api/ai/compare-models", json={"message": "hi", "models": []})
    assert r.status_code == 422  # min_length on models
