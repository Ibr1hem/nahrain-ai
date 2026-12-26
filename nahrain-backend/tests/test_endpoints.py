"""Smoke tests for REST endpoints."""
from fastapi.testclient import TestClient

from main import app
from services.data_loader import data_loader
from services.ml_predictor import ml_predictor


client = TestClient(app)


def setup_module(module):
    data_loader.load_all()
    ml_predictor.load()


def test_root():
    r = client.get("/")
    assert r.status_code == 200
    assert r.json()["name"] == "Nahrain AI Backend"


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_list_dams():
    r = client.get("/api/dams")
    assert r.status_code == 200
    body = r.json()
    assert len(body["dams"]) >= 11


def test_get_dam_mosul():
    r = client.get("/api/dams/mosul")
    assert r.status_code == 200
    assert r.json()["name_en"] == "Mosul Dam"


def test_get_dam_404():
    r = client.get("/api/dams/notarealdam")
    assert r.status_code == 404


def test_dams_by_river():
    r = client.get("/api/dams/by-river/tigris")
    assert r.status_code == 200
    assert r.json()["count"] >= 1


def test_list_governorates():
    r = client.get("/api/governorates")
    body = r.json()
    assert len(body["governorates"]) == 18


def test_governorate_risk():
    r = client.get("/api/governorates/basra/risk")
    assert r.status_code == 200
    assert r.json()["status"] == "danger"


def test_dashboard():
    r = client.get("/api/stats/dashboard")
    assert r.status_code == 200
    kpis = r.json()["kpis"]
    in_danger, in_warning = kpis["governorates_in_danger"], kpis["governorates_in_warning"]
    assert in_danger + in_warning + kpis["governorates_safe"] == 18
    # The split depends on the trained model, but the baseline is never all safe.
    assert in_danger + in_warning >= 1


def test_alerts():
    r = client.get("/api/stats/alerts")
    assert r.status_code == 200
    assert r.json()["count"] >= 1


def test_water_source_dependencies():
    r = client.get("/api/water-sources/dependencies")
    assert r.status_code == 200
    body = r.json()
    assert "Turkey" in body["by_country"]


# ---------- v2 secondary-model REST endpoints ----------

def _require_v2_models():
    """Skip if the v2 models aren't trained on this checkout."""
    import pytest

    missing = []
    if not ml_predictor.demand_regressors:
        missing.append("demand")
    if not ml_predictor.quality_regressors:
        missing.append("quality")
    if ml_predictor.drought_regressor is None:
        missing.append("drought")
    if ml_predictor.action_recommender is None:
        missing.append("recommender")
    if ml_predictor.cluster_bundle is None:
        missing.append("clusters")
    if ml_predictor.anomaly_v2 is None:
        missing.append("anomaly_v2")
    if missing:
        pytest.skip(f"v2 models not trained: {missing}")


def test_predict_demand_endpoint():
    _require_v2_models()
    r = client.get("/api/predict/demand/basra")
    assert r.status_code == 200
    body = r.json()
    assert body["governorate_id"] == "basra"
    assert body["model_metadata"]["validated_on_real_world_data"] is False
    assert body["demand_pressure_level_30d"] in {"low", "medium", "high", "critical"}
    assert body["predicted_demand_mcm"]["horizon_30d"] > 0


def test_predict_quality_endpoint():
    _require_v2_models()
    r = client.get("/api/predict/quality/basra")
    assert r.status_code == 200
    body = r.json()
    assert body["salinity_risk_level"] in {"low", "medium", "high", "critical"}
    assert 0 <= body["water_quality_stress_index"] <= 1


def test_predict_drought_endpoint():
    _require_v2_models()
    r = client.get("/api/predict/drought/anbar")
    assert r.status_code == 200
    body = r.json()
    assert body["drought_level"] in {"normal", "moderate", "severe", "extreme"}
    assert 0 <= body["drought_index"] <= 1
    assert "physics_signals" in body


def test_recommend_actions_endpoint():
    _require_v2_models()
    r = client.get("/api/predict/recommendations/basra?top_k=4")
    assert r.status_code == 200
    body = r.json()
    assert len(body["ranked_actions"]) == 4
    # Sorted descending by predicted reduction
    deltas = [a["predicted_criticality_reduction"] for a in body["ranked_actions"]]
    assert deltas == sorted(deltas, reverse=True)


def test_cluster_endpoint():
    _require_v2_models()
    r = client.get("/api/predict/cluster/basra")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body["cluster_id"], int)
    assert isinstance(body["dominant_drivers"], list)


def test_anomaly_v2_endpoint():
    _require_v2_models()
    r = client.get("/api/predict/anomaly-v2/basra")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body["is_anomaly"], bool)
    assert isinstance(body["flagged_by"], list)
    assert "reason" in body


def test_v2_endpoint_404_for_unknown_gov():
    r = client.get("/api/predict/demand/notarealgov")
    assert r.status_code == 404


def test_dashboard_flags_unvalidated_confidence():
    kpis = client.get("/api/stats/dashboard").json()["kpis"]
    assert kpis["model_validated_on_real_world_data"] is False


def test_transit_country_has_no_none_percentage():
    from services.expert.generator import _current_flow_handler, _water_sources_handler

    facts = {"external_sources": {"by_country": {"Syria": {"annual_inflow_bcm": 30.0}}}}
    for handler in (_current_flow_handler, _water_sources_handler):
        text = handler({"country": ["Syria"]}, facts, [])["text"]
        assert "None" not in text
        assert "عبور" in text


def test_weather_answer_without_data_reports_no_numbers():
    from services.expert.generator import _weather_query_handler

    facts = {"weather": {"summary": {"available": 0, "national_rainfall_change_pct": 0.0}, "by_governorate": {}}}
    text = _weather_query_handler({}, facts, [])["text"]
    assert text == "لا توجد بيانات طقس حالياً."
