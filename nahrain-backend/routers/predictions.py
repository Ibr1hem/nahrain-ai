"""ML prediction endpoints."""
from fastapi import APIRouter, HTTPException, Query
from services.baseline_conditions import baseline_conditions_for as _conditions_for
from services.data_loader import data_loader
from services.ml_predictor import ml_predictor
from services.anomaly_detector import scan_all_governorates

router = APIRouter()


@router.get("/risk/all")
def predict_risk_all():
    """Risk prediction for all governorates."""
    results = []
    for gid, gov in data_loader.governorates_by_id.items():
        conditions = _conditions_for(gov)
        results.append(ml_predictor.predict_risk(gid, conditions))
    return {"count": len(results), "predictions": results}


@router.get("/risk/{gov_id}")
def predict_risk(gov_id: str):
    gov = data_loader.get_governorate(gov_id)
    if gov is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "Governorate not found",
                "error_ar": "المحافظة غير موجودة",
                "code": "GOV_NOT_FOUND",
                "details": {"requested_id": gov_id},
            },
        )
    return ml_predictor.predict_risk(gov_id, _conditions_for(gov))


@router.get("/flow/{river_id}")
def predict_flow(river_id: str, days: int = Query(30, ge=1, le=180)):
    if river_id not in ("tigris", "euphrates"):
        raise HTTPException(
            status_code=400,
            detail={
                "error": "Forecast only supported for tigris/euphrates",
                "error_ar": "التنبؤ متاح فقط لدجلة والفرات",
            },
        )
    return ml_predictor.forecast_flow(river_id, days=days)


@router.get("/days-to-risk/{gov_id}")
def days_to_risk(gov_id: str):
    gov = data_loader.get_governorate(gov_id)
    if gov is None:
        raise HTTPException(
            status_code=404, detail={"error": "Governorate not found"}
        )
    prediction = ml_predictor.predict_risk(gov_id, _conditions_for(gov))
    return {
        "governorate_id": gov_id,
        "name_ar": gov["name_ar"],
        "current_status": gov["status"],
        "predicted_risk": prediction.get("risk_level"),
        "confidence": prediction.get("confidence"),
        "stored_days_to_risk": gov.get("days_to_risk_estimated"),
    }


@router.get("/anomalies")
def predict_anomalies():
    """Run anomaly detection across all governorates."""
    anomalies = scan_all_governorates()
    return {"count": len(anomalies), "anomalies": anomalies}


# ---------- v2 secondary models -------------------------------------------

def _resolve_gov(gov_id: str) -> dict:
    gov = data_loader.get_governorate(gov_id)
    if gov is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "Governorate not found",
                "error_ar": "المحافظة غير موجودة",
                "code": "GOV_NOT_FOUND",
                "details": {"requested_id": gov_id},
            },
        )
    return gov


@router.get("/demand/{gov_id}")
def predict_demand(gov_id: str):
    """30-day / 90-day demand forecast + pressure-tier classifier."""
    return ml_predictor.predict_demand(gov_id, _conditions_for(_resolve_gov(gov_id)))


@router.get("/quality/{gov_id}")
def predict_quality(gov_id: str):
    """30-day WQI projection + water-quality stress + salinity-risk tier."""
    return ml_predictor.predict_quality(gov_id, _conditions_for(_resolve_gov(gov_id)))


@router.get("/drought/{gov_id}")
def predict_drought(gov_id: str):
    """Drought index + severity level (normal/moderate/severe/extreme)."""
    return ml_predictor.predict_drought(gov_id, _conditions_for(_resolve_gov(gov_id)))


@router.get("/recommendations/{gov_id}")
def recommend_actions(gov_id: str, top_k: int = Query(5, ge=1, le=10)):
    """Ranked mitigation actions by expected criticality reduction."""
    return ml_predictor.recommend_actions(
        gov_id, _conditions_for(_resolve_gov(gov_id)), top_k=top_k
    )


@router.get("/cluster/{gov_id}")
def cluster_scenario(gov_id: str):
    """Find which risk-profile cluster this governorate's current state matches."""
    return ml_predictor.cluster_scenario(gov_id, _conditions_for(_resolve_gov(gov_id)))


@router.get("/anomaly-v2/{gov_id}")
def anomaly_v2(gov_id: str):
    """IsolationForest + LocalOutlierFactor anomaly check with feature contributions."""
    return ml_predictor.detect_anomalies_v2(gov_id, _conditions_for(_resolve_gov(gov_id)))
