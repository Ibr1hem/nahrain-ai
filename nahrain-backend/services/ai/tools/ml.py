"""ML prediction tools — wrap ml_predictor without inventing data."""
from typing import Any, Optional

from services.anomaly_detector import scan_all_governorates
from services.data_loader import data_loader
from services.ml_predictor import ml_predictor

from ._resolve import resolve_governorate_id, resolve_river_id


def _unavailable(reason: str) -> dict[str, Any]:
    return {"status": "unavailable", "reason": reason}


from services.baseline_conditions import baseline_conditions_for as _conditions_for  # noqa: E402


def predict_governorate_risk(
    governorate_name: Optional[str] = None, horizon_days: Optional[int] = None
) -> dict[str, Any]:
    gov_id = resolve_governorate_id(governorate_name)
    if gov_id is None:
        return _unavailable(f"Unknown governorate: {governorate_name!r}")
    gov = data_loader.get_governorate(gov_id)
    if gov is None:
        return _unavailable(f"Governorate {gov_id!r} not loaded")
    if ml_predictor.risk_model is None:
        return _unavailable("Risk classifier model is not loaded on this backend")

    result = ml_predictor.predict_risk(gov_id, _conditions_for(gov))
    if "error" in result:
        return _unavailable(result["error"])
    result["status"] = "ok"
    result["horizon_days_requested"] = horizon_days
    result["horizon_note"] = (
        "Current model returns a risk class for present conditions; horizon-conditioned "
        "prediction is not yet supported."
    )
    return result


def predict_days_to_critical(governorate_name: Optional[str] = None) -> dict[str, Any]:
    gov_id = resolve_governorate_id(governorate_name)
    if gov_id is None:
        return _unavailable(f"Unknown governorate: {governorate_name!r}")
    gov = data_loader.get_governorate(gov_id)
    if gov is None:
        return _unavailable(f"Governorate {gov_id!r} not loaded")

    stored = gov.get("days_to_risk_estimated")
    risk = None
    if ml_predictor.risk_model is not None:
        prediction = ml_predictor.predict_risk(gov_id, _conditions_for(gov))
        if "error" not in prediction:
            risk = prediction.get("risk_level")

    if stored is None and risk is None:
        return _unavailable(
            f"No stored estimate and no risk-model output for {gov_id!r}"
        )

    return {
        "status": "ok",
        "governorate_id": gov_id,
        "stored_days_to_risk_estimated": stored,
        "current_risk_class": risk,
        "interpretation_note": (
            "Stored estimate is a heuristic baseline (not a live model prediction). "
            "Use it as guidance, not as a precise countdown."
        ),
    }


def forecast_water_deficit(
    region: Optional[str] = None, horizon_days: Optional[int] = None
) -> dict[str, Any]:
    """Forecast deficit_pct over a horizon for a governorate.

    Uses the v2 risk pipeline's deficit regressors (30d + 90d), which both
    include split-conformal prediction intervals. If `horizon_days` is
    omitted, both horizons are returned. `region` accepts a governorate
    name (preferred) or an Arabic/English alias the resolver knows.
    """
    gov_id = resolve_governorate_id(region)
    if gov_id is None:
        return _unavailable(f"Unknown governorate / region: {region!r}")
    gov = data_loader.get_governorate(gov_id)
    if gov is None:
        return _unavailable(f"Governorate {gov_id!r} not loaded")
    if ml_predictor.risk_model is None or not ml_predictor.regressors:
        return _unavailable("Deficit regressors are not loaded on this backend")

    full = ml_predictor.predict_risk(gov_id, _conditions_for(gov))
    if "error" in full:
        return _unavailable(full["error"])

    outcomes = full.get("predicted_outcomes", {})
    intervals = full.get("prediction_intervals", {})
    # Pick which horizon to return based on user's request
    h = horizon_days or 0
    if h and h <= 45:
        horizon_key, target = "30d", "deficit_pct_30d"
    elif h and h > 45:
        horizon_key, target = "90d", "deficit_pct_90d"
    else:
        horizon_key, target = "both", None

    result = {
        "status": "ok",
        "governorate_id": gov_id,
        "horizon_days_requested": horizon_days,
        "model": full.get("model_metadata", {}).get("model_name"),
        "scope": "synthetic_digital_twin",
    }
    if horizon_key == "both":
        result["deficit_pct_30d"] = {
            "point": outcomes.get("deficit_pct_30d"),
            "interval_90": intervals.get("deficit_pct_30d", {}),
        }
        result["deficit_pct_90d"] = {
            "point": outcomes.get("deficit_pct_90d"),
            "interval_90": intervals.get("deficit_pct_90d", {}),
        }
    else:
        result[f"deficit_pct_{horizon_key}"] = {
            "point": outcomes.get(target),
            "interval_90": intervals.get(target, {}),
        }
    return result


def predict_risk_all_governorates() -> dict[str, Any]:
    """Run the XGBoost risk classifier across every governorate from baseline conditions."""
    if ml_predictor.risk_model is None:
        return _unavailable("Risk classifier model is not loaded on this backend")
    results: list[dict[str, Any]] = []
    for gid, gov in data_loader.governorates_by_id.items():
        out = ml_predictor.predict_risk(gid, _conditions_for(gov))
        if "error" in out:
            continue
        results.append({
            "governorate_id": gid,
            "name_en": gov.get("name_en"),
            "name_ar": gov.get("name_ar"),
            "risk_level": out.get("risk_level"),
            "confidence": out.get("confidence"),
        })
    results.sort(
        key=lambda r: (
            {"danger": 0, "warning": 1, "safe": 2}.get(r["risk_level"], 3),
            -(r.get("confidence") or 0.0),
        )
    )
    return {
        "status": "ok",
        "count": len(results),
        "predictions": results,
        "note": "Current-conditions risk class per governorate. Sorted danger first.",
    }


def detect_anomalies_now() -> dict[str, Any]:
    """Scan all governorates for current-state anomalies via the isolation-forest model."""
    if ml_predictor.anomaly_data is None:
        return _unavailable("Anomaly detection model is not loaded on this backend")
    anomalies = scan_all_governorates()
    return {
        "status": "ok",
        "count": len(anomalies),
        "anomalies": anomalies,
        "model": "IsolationForest",
        "note": "Anomalies are flagged on baseline conditions; investigate with a follow-up tool call.",
    }


def forecast_river_flow(river_name: Optional[str] = None, days: int = 30) -> dict[str, Any]:
    """Bonus tool: wraps the Prophet flow model (tigris/euphrates only)."""
    river_id = resolve_river_id(river_name)
    if river_id not in {"tigris", "euphrates"}:
        return _unavailable(
            f"Flow forecasting only available for tigris/euphrates (got {river_name!r})"
        )
    if river_id not in ml_predictor.flow_models:
        return _unavailable(f"{river_id} flow model not loaded")
    out = ml_predictor.forecast_flow(river_id, days=days)
    if "error" in out:
        return _unavailable(out["error"])
    out["status"] = "ok"
    return out


# ============= v2 secondary models — compact tool wrappers ===============
# Each wrapper trims the full ml_predictor response to the fields useful for
# LLM reasoning; full payloads are still available via REST.

def _resolve_or_fail(governorate_name: Optional[str]) -> tuple[Optional[str], Optional[dict], Optional[dict]]:
    gov_id = resolve_governorate_id(governorate_name)
    if gov_id is None:
        return None, None, _unavailable(f"Unknown governorate: {governorate_name!r}")
    gov = data_loader.get_governorate(gov_id)
    if gov is None:
        return None, None, _unavailable(f"Governorate {gov_id!r} not loaded")
    return gov_id, gov, None


def predict_governorate_demand(governorate_name: Optional[str] = None) -> dict[str, Any]:
    """Compact 30d/90d demand forecast + pressure tier."""
    gov_id, gov, err = _resolve_or_fail(governorate_name)
    if err:
        return err
    if not ml_predictor.demand_regressors and ml_predictor.demand_pressure_clf is None:
        return _unavailable("Demand forecaster not loaded")
    r = ml_predictor.predict_demand(gov_id, _conditions_for(gov))
    if "error" in r:
        return _unavailable(r["error"])
    out = {
        "status": "ok",
        "governorate_id": gov_id,
        "predicted_demand_mcm": r.get("predicted_demand_mcm"),
        "demand_pressure_level_30d": r.get("demand_pressure_level_30d"),
        "model": r.get("model_metadata", {}).get("model_name"),
    }
    return out


def predict_governorate_water_quality(governorate_name: Optional[str] = None) -> dict[str, Any]:
    """Compact 30d WQI + salinity-risk tier."""
    gov_id, gov, err = _resolve_or_fail(governorate_name)
    if err:
        return err
    if not ml_predictor.quality_regressors and ml_predictor.quality_salinity_clf is None:
        return _unavailable("Water-quality model not loaded")
    r = ml_predictor.predict_quality(gov_id, _conditions_for(gov))
    if "error" in r:
        return _unavailable(r["error"])
    return {
        "status": "ok",
        "governorate_id": gov_id,
        "predicted_wqi_30d": r.get("predicted_wqi_30d"),
        "water_quality_stress_index": r.get("water_quality_stress_index"),
        "salinity_risk_level": r.get("salinity_risk_level"),
        "model": r.get("model_metadata", {}).get("model_name"),
    }


def predict_governorate_drought(governorate_name: Optional[str] = None) -> dict[str, Any]:
    """Compact drought index + severity level."""
    gov_id, gov, err = _resolve_or_fail(governorate_name)
    if err:
        return err
    if ml_predictor.drought_regressor is None and ml_predictor.drought_classifier is None:
        return _unavailable("Drought model not loaded")
    r = ml_predictor.predict_drought(gov_id, _conditions_for(gov))
    if "error" in r:
        return _unavailable(r["error"])
    return {
        "status": "ok",
        "governorate_id": gov_id,
        "drought_index": r.get("drought_index"),
        "drought_level": r.get("drought_level"),
        "model": r.get("model_metadata", {}).get("model_name"),
    }


def recommend_governorate_actions(
    governorate_name: Optional[str] = None, top_k: int = 3
) -> dict[str, Any]:
    """Top-K mitigation actions ranked by expected criticality reduction."""
    gov_id, gov, err = _resolve_or_fail(governorate_name)
    if err:
        return err
    if ml_predictor.action_recommender is None:
        return _unavailable("Recommender not loaded")
    r = ml_predictor.recommend_actions(gov_id, _conditions_for(gov), top_k=top_k)
    if "error" in r:
        return _unavailable(r["error"])
    return {
        "status": "ok",
        "governorate_id": gov_id,
        "top_actions": r["ranked_actions"],
        "model": r.get("model_metadata", {}).get("model_name"),
    }


def cluster_governorate_profile(governorate_name: Optional[str] = None) -> dict[str, Any]:
    """Find the risk-profile cluster this governorate currently belongs to."""
    gov_id, gov, err = _resolve_or_fail(governorate_name)
    if err:
        return err
    if ml_predictor.cluster_bundle is None:
        return _unavailable("Clusterer not loaded")
    r = ml_predictor.cluster_scenario(gov_id, _conditions_for(gov))
    if "error" in r:
        return _unavailable(r["error"])
    return {
        "status": "ok",
        "governorate_id": gov_id,
        "cluster_id": r.get("cluster_id"),
        "cluster_name": r.get("cluster_name"),
        "dominant_risk_level": r.get("dominant_risk_level"),
        "dominant_drivers": [d["feature"] for d in (r.get("dominant_drivers") or [])[:3]],
        "model": r.get("model_metadata", {}).get("model_name"),
    }


def detect_governorate_anomaly_v2(governorate_name: Optional[str] = None) -> dict[str, Any]:
    """IsolationForest + LOF anomaly check; compact `flagged_by` + reason."""
    gov_id, gov, err = _resolve_or_fail(governorate_name)
    if err:
        return err
    if ml_predictor.anomaly_v2 is None:
        return _unavailable("Anomaly v2 not loaded")
    r = ml_predictor.detect_anomalies_v2(gov_id, _conditions_for(gov))
    if "error" in r:
        return _unavailable(r["error"])
    return {
        "status": "ok",
        "governorate_id": gov_id,
        "is_anomaly": r.get("is_anomaly"),
        "flagged_by": r.get("flagged_by"),
        "both_detectors_agree": r.get("both_detectors_agree"),
        "reason": r.get("reason"),
        "top_features": [c["feature"] for c in (r.get("feature_contributions") or [])[:3]],
        "model": r.get("model_metadata", {}).get("model_name"),
    }
