"""WebSocket simulation endpoint."""
import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from config import SCENARIO_PRESETS
from models.simulation import SimulationParams
from services.data_loader import data_loader
from services.water_balance import (
    calculate_governorate_balance,
    calculate_river_flows,
    calculate_dam_states,
)
from services.recommendation import generate_recommendations
from services.weather import weather_service, rainfall_change_pct_for_gov
from services.consequences import compute_consequences

router = APIRouter()
logger = logging.getLogger(__name__)


def _run_simulation(
    raw_params: dict[str, Any],
    weather_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run the full simulation and return a JSON-ready dict.

    If `weather_snapshot` is supplied AND `use_real_weather` is true, the
    `rainfall_change` parameter is replaced per-governorate with the live
    deviation derived from WeatherAPI's `precip_mm`.
    """
    start = time.perf_counter()
    params = SimulationParams(**raw_params).model_dump()
    season = params["season"]
    use_real = bool(params.get("use_real_weather")) and weather_snapshot is not None
    weather_by_gov = (weather_snapshot or {}).get("by_governorate", {}) if use_real else {}

    gov_results: dict[str, dict[str, Any]] = {}
    for gid, gov in data_loader.governorates_by_id.items():
        per_gov_params = dict(params)
        if use_real and gid in weather_by_gov:
            per_gov_params["rainfall_change"] = rainfall_change_pct_for_gov(
                weather_by_gov[gid]
            )
        gov_results[gid] = calculate_governorate_balance(gov, per_gov_params, season=season)

    # Rivers + dams still use the national rainfall_change so the headline
    # numbers stay coherent — individual governorates use the per-gov override.
    rivers = calculate_river_flows(params)
    dams = calculate_dam_states(list(data_loader.dams_by_id.values()), params)

    in_danger = sum(1 for r in gov_results.values() if r["status"] == "danger")
    in_warning = sum(1 for r in gov_results.values() if r["status"] == "warning")
    safe = sum(1 for r in gov_results.values() if r["status"] == "safe")
    total_supply_mcm = sum(r["supply_mcm"] for r in gov_results.values())
    total_demand_mcm = sum(r["demand_mcm"] for r in gov_results.values())
    deficit_mcm = sum(r["deficit_mcm"] for r in gov_results.values())

    summary_obj = {
        "total_supply_bcm": round(total_supply_mcm / 1000, 2),
        "total_demand_bcm": round(total_demand_mcm / 1000, 2),
        "deficit_bcm": round(deficit_mcm / 1000, 2),
        "in_danger": in_danger,
        "in_warning": in_warning,
        "safe": safe,
    }
    recommendations = generate_recommendations(
        gov_results,
        params,
        dams=dams,
        summary=summary_obj,
    )
    # Backward compatibility for older clients expecting a plain string list.
    recommendation_lines = [r.get("detail_ar") or r.get("title_ar") for r in recommendations]
    consequences = compute_consequences(
        {"governorates": gov_results, "dams": dams, "summary": summary_obj},
        data_loader.governorates_by_id,
        data_loader.dams_by_id,
        params=params,
    )

    elapsed_ms = (time.perf_counter() - start) * 1000

    return {
        "type": "simulation_result",
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "computation_time_ms": round(elapsed_ms, 1),
        "governorates": gov_results,
        "rivers": rivers,
        "dams": dams,
        "summary": summary_obj,
        "recommendations": recommendation_lines,
        "recommendations_structured": recommendations,
        "consequences": consequences,
    }


@router.websocket("/ws/simulate")
async def simulate_ws(websocket: WebSocket):
    await websocket.accept()
    logger.info("WebSocket client connected")

    async def snapshot_if_needed(params: dict) -> dict | None:
        """Only pay for a WeatherAPI hit when the client explicitly asks."""
        if not params.get("use_real_weather"):
            return None
        try:
            return await weather_service.fetch_all()
        except Exception as e:
            logger.warning("Live weather fetch failed: %s", e)
            return None

    try:
        while True:
            msg = await websocket.receive_json()
            msg_type = msg.get("type")
            try:
                if msg_type == "update":
                    raw = msg.get("params") or {}
                    snapshot = await snapshot_if_needed(raw)
                    result = await asyncio.to_thread(_run_simulation, raw, snapshot)
                    if snapshot is not None:
                        result["weather"] = snapshot.get("summary")
                    await websocket.send_json(result)
                elif msg_type == "load_scenario":
                    scenario_id = msg.get("scenario_id")
                    preset = SCENARIO_PRESETS.get(scenario_id)
                    if preset is None:
                        await websocket.send_json(
                            {
                                "type": "error",
                                "error": "Unknown scenario",
                                "error_ar": "السيناريو غير معروف",
                                "scenario_id": scenario_id,
                            }
                        )
                        continue
                    snapshot = await snapshot_if_needed(preset)
                    result = await asyncio.to_thread(_run_simulation, preset, snapshot)
                    if snapshot is not None:
                        result["weather"] = snapshot.get("summary")
                    result["scenario_id"] = scenario_id
                    await websocket.send_json(result)
                else:
                    await websocket.send_json(
                        {
                            "type": "error",
                            "error": "Unknown message type",
                            "error_ar": "نوع الرسالة غير معروف",
                            "received_type": msg_type,
                        }
                    )
            except ValidationError as e:
                await websocket.send_json(
                    {
                        "type": "error",
                        "error": "Invalid simulation parameters",
                        "error_ar": "معطيات المحاكاة غير صحيحة",
                        "details": e.errors(),
                    }
                )
            except Exception as e:
                logger.exception("Simulation failure")
                await websocket.send_json(
                    {
                        "type": "error",
                        "error": "Simulation failed",
                        "error_ar": "فشلت المحاكاة",
                        "details": str(e),
                    }
                )
    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected")
