"""Dashboard & stats endpoints."""
from collections import deque
from datetime import datetime, timezone
from fastapi import APIRouter
from services.data_loader import data_loader
from services.baseline_conditions import baseline_conditions_for
from services.ml_predictor import ml_predictor

router = APIRouter()


def _ml_risk_by_gov():
    """Per-governorate risk from the ML model — the SAME source the map and
    forecast screens use, so every surface agrees instead of reading the
    hardcoded `status` field in the data file."""
    out = {}
    for gid, gov in data_loader.governorates_by_id.items():
        try:
            prediction = ml_predictor.predict_risk(gid, baseline_conditions_for(gov))
        except Exception:
            prediction = {}
        if "risk_level" not in prediction:
            # No model result (for example, models not trained yet): use the
            # dataset's own estimate, so missing results never look like no risk.
            prediction = {"risk_level": gov.get("status", "warning"), "predicted_outcomes": {}}
        out[gid] = prediction
    return out


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# In-memory ring buffer of recent dashboard snapshots. Used by
# /api/stats/history to drive frontend sparklines without spinning up a
# time-series DB. ~24h coverage at the mobile app's 10-second poll cadence.
_HISTORY_MAX = 360
_history: deque = deque(maxlen=_HISTORY_MAX)


def _record_snapshot(payload: dict) -> None:
    """Push a slim version of the dashboard payload into the ring buffer."""
    kpis = payload.get("kpis", {}) or {}
    _history.append({
        "ts": payload.get("timestamp") or _iso_now(),
        "total_water_available_bcm": kpis.get("total_water_available_bcm"),
        "avg_dam_fill_pct": kpis.get("avg_dam_fill_pct"),
        "governorates_in_danger": kpis.get("governorates_in_danger"),
        "governorates_in_warning": kpis.get("governorates_in_warning"),
        "governorates_safe": kpis.get("governorates_safe"),
        "external_dependency_pct": kpis.get("external_dependency_pct"),
        "active_alerts_count": kpis.get("active_alerts_count"),
    })


@router.get("/dashboard")
def dashboard():
    govs = list(data_loader.governorates_by_id.values())
    dams = list(data_loader.dams_by_id.values())
    summary = data_loader.governorates_raw.get("summary", {})

    # Risk levels from the ML model (single source of truth across all screens).
    risk = _ml_risk_by_gov()
    in_danger = sum(1 for p in risk.values() if p.get("risk_level") == "danger")
    in_warning = sum(1 for p in risk.values() if p.get("risk_level") == "warning")
    safe = sum(1 for p in risk.values() if p.get("risk_level") == "safe")

    dam_fills = [d["fill_percentage_estimated"] for d in dams if "fill_percentage_estimated" in d]
    avg_dam_fill = sum(dam_fills) / len(dam_fills) if dam_fills else 0.0

    total_supply_bcm = (
        sum(g["estimated_supply_mcm_year"] for g in govs) / 1000
    )

    # Top risks: danger first, then warning, ranked by real supply/demand deficit.
    def _deficit_pct(g):
        demand = g["estimated_demand_mcm_year"]
        return (g["estimated_deficit_mcm_year"] / demand * 100) if demand else 0

    flagged = [
        data_loader.governorates_by_id[gid]
        for gid, p in risk.items()
        if p.get("risk_level") in ("danger", "warning")
    ]
    flagged.sort(
        key=lambda g: (risk[g["id"]]["risk_level"] == "danger", _deficit_pct(g)),
        reverse=True,
    )

    top_risks = []
    for g in flagged[:3]:
        top_risks.append(
            {
                "governorate": g["id"],
                "name_ar": g["name_ar"],
                "name_en": g["name_en"],
                "risk_level": risk[g["id"]]["risk_level"],
                "deficit_pct": round(_deficit_pct(g), 1),
                "days_to_risk": g.get("days_to_risk_estimated"),
            }
        )

    external_pct = (
        data_loader.water_sources_raw.get("dependency_summary", {})
        .get("external_dependency_percent", 71)
    )

    # Real river discharge (m³/s) — the home screen used to hardcode these.
    def _discharge(river_id, field):
        d = (data_loader.rivers_by_id.get(river_id, {}) or {}).get(field)
        return d.get("current_2026") if isinstance(d, dict) else d

    tigris_flow = _discharge("tigris", "average_discharge_at_entry_m3s")
    euph_flow = _discharge("euphrates", "average_discharge_at_syrian_border_m3s")

    qualities = [g.get("water_quality_index_0_100") for g in govs if g.get("water_quality_index_0_100") is not None]
    avg_quality = round(sum(qualities) / len(qualities), 1) if qualities else None

    confs = [p.get("confidence") for p in risk.values() if p.get("confidence") is not None]
    model_conf_pct = round(100 * sum(confs) / len(confs)) if confs else None

    top_recommendation = "تقليل الاستهلاك الزراعي في الجنوب بنسبة 15%"
    if top_risks:
        top_recommendation = (
            f"تقليل الاستهلاك الزراعي في {top_risks[0]['name_ar']} بنسبة "
            f"{max(15, int(top_risks[0]['deficit_pct'] / 2))}%"
        )

    payload = {
        "timestamp": _iso_now(),
        "kpis": {
            "total_water_available_bcm": round(total_supply_bcm, 1),
            "governorates_in_danger": in_danger,
            "governorates_in_warning": in_warning,
            "governorates_safe": safe,
            "avg_dam_fill_pct": round(avg_dam_fill, 1),
            "avg_water_quality_index": avg_quality,
            "model_confidence_pct": model_conf_pct,
            # The confidence above is agreement with synthetic scenarios, not
            # real-world accuracy. Clients must not show it as such.
            "model_validated_on_real_world_data": bool(risk) and all(
                (p.get("model_metadata") or {}).get("validated_on_real_world_data") is True
                for p in risk.values()
            ),
            "active_alerts_count": in_danger * 2 + in_warning,
            "external_dependency_pct": external_pct,
        },
        "rivers": {"tigris_flow_m3s": tigris_flow, "euphrates_flow_m3s": euph_flow},
        "top_risks": top_risks,
        "top_recommendation": top_recommendation,
    }
    _record_snapshot(payload)
    return payload


@router.get("/alerts")
def alerts():
    govs = list(data_loader.governorates_by_id.values())
    risk = _ml_risk_by_gov()
    out = []
    for g in govs:
        level = risk.get(g["id"], {}).get("risk_level", "safe")
        if level == "danger":
            demand = g["estimated_demand_mcm_year"]
            deficit_pct = (g["estimated_deficit_mcm_year"] / demand * 100) if demand else 0
            out.append(
                {
                    "severity": "danger",
                    "governorate_id": g["id"],
                    "title_ar": f"{g['name_ar']}: عجز مائي حرج",
                    "title_en": f"{g['name_en']}: critical water deficit",
                    "deficit_pct": round(deficit_pct, 1),
                    "days_to_risk": g.get("days_to_risk_estimated"),
                }
            )
        elif level == "warning":
            out.append(
                {
                    "severity": "warning",
                    "governorate_id": g["id"],
                    "title_ar": f"{g['name_ar']}: تحذير مائي",
                    "title_en": f"{g['name_en']}: water warning",
                    "deficit_pct": None,
                    "days_to_risk": g.get("days_to_risk_estimated"),
                }
            )

    for d in data_loader.dams_by_id.values():
        fill = d.get("fill_percentage_estimated")
        if fill is not None and fill < 30:
            out.append(
                {
                    "severity": "danger",
                    "governorate_id": None,
                    "title_ar": f"{d['name_ar']}: مستوى التخزين حرج ({fill}%)",
                    "title_en": f"{d['name_en']}: critical storage ({fill}%)",
                    "deficit_pct": None,
                    "days_to_risk": None,
                }
            )

    return {"alerts": out, "count": len(out)}


@router.get("/by-region")
def by_region():
    govs = list(data_loader.governorates_by_id.values())
    risk = _ml_risk_by_gov()
    buckets: dict[str, dict] = {}
    for g in govs:
        raw = g.get("upstream_downstream", "midstream") or "midstream"
        region = raw.split("_")[0]
        b = buckets.setdefault(
            region,
            {
                "region": region,
                "governorates": 0,
                "total_demand_mcm": 0.0,
                "total_supply_mcm": 0.0,
                "total_deficit_mcm": 0.0,
                "in_danger": 0,
                "in_warning": 0,
                "safe": 0,
                "_quality_sum": 0,
            },
        )
        b["governorates"] += 1
        b["total_demand_mcm"] += g["estimated_demand_mcm_year"]
        b["total_supply_mcm"] += g["estimated_supply_mcm_year"]
        b["total_deficit_mcm"] += g["estimated_deficit_mcm_year"]
        b["_quality_sum"] += g["water_quality_index_0_100"]
        level = risk.get(g["id"], {}).get("risk_level", "safe")
        if level == "danger":
            b["in_danger"] += 1
        elif level == "warning":
            b["in_warning"] += 1
        else:
            b["safe"] += 1

    regions = []
    for b in buckets.values():
        b["avg_quality"] = round(b["_quality_sum"] / b["governorates"], 1)
        del b["_quality_sum"]
        regions.append(b)
    return {"regions": regions}


@router.get("/history")
def history(points: int = 12):
    """Last N dashboard snapshots from the in-memory ring buffer.

    The mobile HomeScreen drives its sparklines from this. On a fresh boot
    the buffer is empty until /dashboard has been called; we seed a single
    synthetic point from the current dashboard so the UI is never blank.
    """
    points = max(1, min(_HISTORY_MAX, int(points)))
    items = list(_history)[-points:]
    if not items:
        # Cold start: produce a 1-row history from the current dashboard
        # snapshot. The next /dashboard tick will populate the buffer
        # naturally, so this branch only fires once.
        snap = dashboard()  # also records into _history
        items = [_history[-1]] if _history else [snap]
    return {
        "count": len(items),
        "max_capacity": _HISTORY_MAX,
        "snapshots": items,
    }
