"""Anomaly detection service — thin wrapper that scans current governorate state."""
from typing import Any
from services.data_loader import data_loader
from services.ml_predictor import ml_predictor


def scan_all_governorates() -> list[dict[str, Any]]:
    """Run anomaly detection on each governorate's current baseline state."""
    anomalies = []
    for gid, gov in data_loader.governorates_by_id.items():
        demand = gov["estimated_demand_mcm_year"]
        deficit_pct = (
            (gov["estimated_deficit_mcm_year"] / demand * 100) if demand else 0
        )
        state = {
            "tigris_flow_m3s": 2500,
            "euphrates_flow_m3s": 700,
            "dam_fill_percent": 70,
            "rainfall_mm": 250,
            "demand_mcm": demand,
            "supply_mcm": gov["estimated_supply_mcm_year"],
            "deficit_pct": deficit_pct,
            "water_quality_index": gov["water_quality_index_0_100"],
        }
        result = ml_predictor.detect_anomalies(state)
        if result.get("is_anomaly"):
            anomalies.append(
                {
                    "governorate_id": gid,
                    "name_ar": gov["name_ar"],
                    "anomaly_score": result["anomaly_score"],
                    "current_status": gov["status"],
                    "deficit_pct": round(deficit_pct, 1),
                    "water_quality_index": gov["water_quality_index_0_100"],
                }
            )
    return anomalies
