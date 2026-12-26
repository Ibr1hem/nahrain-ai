"""ML inference tests — gracefully skip if models aren't trained yet."""
import pytest

from services.data_loader import data_loader
from services.ml_predictor import ml_predictor


def setup_module(module):
    data_loader.load_all()
    ml_predictor.load()


def test_predictor_singleton():
    a = ml_predictor
    from services.ml_predictor import ml_predictor as b
    assert a is b


def test_risk_prediction_for_basra():
    if ml_predictor.risk_model is None:
        pytest.skip("Classifier not trained — run `python -m ml.train_classification`")
    gov = data_loader.get_governorate("basra")
    conditions = {
        "region": "delta",
        "season": 3,
        "tigris_flow_m3s": 2500,
        "euphrates_flow_m3s": 700,
        "dam_fill_percent": 70,
        "rainfall_mm": 250,
        "turkey_import_reduction_pct": 0,
        "iran_import_reduction_pct": 0,
        "demand_mcm": gov["estimated_demand_mcm_year"],
        "supply_mcm": gov["estimated_supply_mcm_year"],
        "deficit_pct": 28,
        "water_quality_index": gov["water_quality_index_0_100"],
        "depends_on_tigris": True,
        "depends_on_euphrates": True,
        "depends_on_iran": True,
    }
    result = ml_predictor.predict_risk("basra", conditions)
    assert "risk_level" in result
    assert result["risk_level"] in {"safe", "warning", "danger"}
    assert 0 <= result["confidence"] <= 1


def test_flow_forecast_tigris():
    if "tigris" not in ml_predictor.flow_models:
        pytest.skip("Prophet model not trained — run `python -m ml.train_prophet`")
    out = ml_predictor.forecast_flow("tigris", days=7)
    assert out["river"] == "tigris"
    assert len(out["forecast"]) == 7


def test_anomaly_detector():
    if ml_predictor.anomaly_data is None:
        pytest.skip("Anomaly model not trained — run `python -m ml.train_anomaly`")
    state = {
        "tigris_flow_m3s": 50,  # absurdly low
        "euphrates_flow_m3s": 50,
        "dam_fill_percent": 5,
        "rainfall_mm": 0,
        "demand_mcm": 5000,
        "supply_mcm": 100,
        "deficit_pct": 95,
        "water_quality_index": 5,
    }
    result = ml_predictor.detect_anomalies(state)
    assert "is_anomaly" in result
    assert "anomaly_score" in result


# ---------- v2 secondary models ----------

def _basra_crisis_conditions():
    gov = data_loader.get_governorate("basra")
    demand = gov["estimated_demand_mcm_year"]
    return {
        "region": "delta", "season": 3,
        "tigris_flow_m3s": 1800, "euphrates_flow_m3s": 400,
        "dam_fill_percent": 35, "rainfall_mm": 90,
        "turkey_import_reduction_pct": 45, "iran_import_reduction_pct": 30,
        "demand_mcm": demand, "supply_mcm": demand * 0.6,
        "water_quality_index": gov["water_quality_index_0_100"],
        "depends_on_tigris": True, "depends_on_euphrates": True, "depends_on_iran": True,
    }


def test_v2_demand_forecast():
    if not ml_predictor.demand_regressors and ml_predictor.demand_pressure_clf is None:
        pytest.skip("Demand model not trained — run `python -m ml.train_demand`")
    r = ml_predictor.predict_demand("basra", _basra_crisis_conditions())
    assert "model_metadata" in r and r["model_metadata"]["validated_on_real_world_data"] is False
    if "predicted_demand_mcm" in r:
        assert r["predicted_demand_mcm"]["horizon_30d"] > 0
        assert r["predicted_demand_mcm"]["horizon_90d"] > 0
    if "demand_pressure_level_30d" in r:
        assert r["demand_pressure_level_30d"] in {"low", "medium", "high", "critical"}


def test_v2_quality():
    if not ml_predictor.quality_regressors and ml_predictor.quality_salinity_clf is None:
        pytest.skip("Quality model not trained — run `python -m ml.train_quality`")
    r = ml_predictor.predict_quality("basra", _basra_crisis_conditions())
    assert "model_metadata" in r
    if "salinity_risk_level" in r:
        assert r["salinity_risk_level"] in {"low", "medium", "high", "critical"}


def test_v2_drought():
    if ml_predictor.drought_regressor is None and ml_predictor.drought_classifier is None:
        pytest.skip("Drought model not trained — run `python -m ml.train_drought`")
    r = ml_predictor.predict_drought("basra", _basra_crisis_conditions())
    assert "model_metadata" in r
    if "drought_level" in r:
        assert r["drought_level"] in {"normal", "moderate", "severe", "extreme"}
    if "drought_index" in r:
        assert 0.0 <= r["drought_index"] <= 1.0


def test_v2_recommend_actions():
    if ml_predictor.action_recommender is None:
        pytest.skip("Recommender not trained — run `python -m ml.train_recommendations`")
    r = ml_predictor.recommend_actions("basra", _basra_crisis_conditions(), top_k=3)
    assert len(r["ranked_actions"]) == 3
    # Top action should beat (or at least equal) bottom action
    assert r["ranked_actions"][0]["predicted_criticality_reduction"] >= r["ranked_actions"][-1]["predicted_criticality_reduction"]
    assert "model_metadata" in r


def test_v2_cluster():
    if ml_predictor.cluster_bundle is None:
        pytest.skip("Clusterer not trained — run `python -m ml.train_clustering`")
    r = ml_predictor.cluster_scenario("basra", _basra_crisis_conditions())
    assert isinstance(r["cluster_id"], int)
    assert r["dominant_risk_level"] in {"safe", "warning", "danger"} or r["dominant_risk_level"] is None
    assert "model_metadata" in r


def test_v2_anomaly_v2():
    if ml_predictor.anomaly_v2 is None:
        pytest.skip("Anomaly v2 not trained — run `python -m ml.train_anomaly_v2`")
    r = ml_predictor.detect_anomalies_v2("basra", _basra_crisis_conditions())
    assert "is_anomaly" in r
    assert isinstance(r["flagged_by"], list)
    for entry in r["feature_contributions"]:
        assert {"feature", "value", "z_score"} <= entry.keys()
