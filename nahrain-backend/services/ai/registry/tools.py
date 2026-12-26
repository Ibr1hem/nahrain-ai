"""Tool registry — single source of truth for what tools exist.

Entries are data-only. Handlers are dotted import paths resolved lazily on
first execution, which avoids circular imports at module load.
"""
import asyncio
import importlib
import inspect
import logging
import time
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)


# A tool may be sync or async. Result must be a dict with at minimum
# {"status": "ok" | "unavailable" | "error", ...}.
ToolEntry = dict[str, Any]


_TOOL_DEFINITIONS: list[ToolEntry] = [
    # ----- platform_data -----
    {
        "name": "getGovernorateStatus",
        "description": "Fetch the latest stored status, demand/supply/deficit, and water-quality index for an Iraqi governorate.",
        "category": "platform_data",
        "required_args": ["governorate_name"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.platform_data.get_governorate_status",
        "safety_notes": "Baseline values, not live sensor readings. Never invent numbers if unavailable.",
        "unavailable_message": "Governorate status data is not available right now.",
        "example_usage": {"governorate_name": "dhi_qar"},
    },
    {
        "name": "getRiverStatus",
        "description": "Fetch baseline metadata and characteristics for a river (Tigris, Euphrates, tributaries).",
        "category": "platform_data",
        "required_args": ["river_name"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.platform_data.get_river_status",
        "safety_notes": "Static reference data. Use for baseline characteristics only.",
        "unavailable_message": "River metadata is not available right now.",
        "example_usage": {"river_name": "tigris"},
    },
    {
        "name": "getDamStatus",
        "description": "Fetch dam or barrage baseline metadata and estimated fill percentage.",
        "category": "platform_data",
        "required_args": ["dam_name"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.platform_data.get_dam_status",
        "safety_notes": "Estimated fill — not a real-time reservoir reading.",
        "unavailable_message": "Dam data is not available right now.",
        "example_usage": {"dam_name": "mosul"},
    },
    {
        "name": "getWaterQuality",
        "description": "Return the stored composite water-quality index (0-100) for a governorate.",
        "category": "platform_data",
        "required_args": ["location"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.platform_data.get_water_quality",
        "safety_notes": "Index is a baseline, not a sensor reading. Higher is better.",
        "unavailable_message": "Water-quality index is not available for this location.",
        "example_usage": {"location": "basra"},
    },
    {
        "name": "getSalinity",
        "description": "Salinity risk tier (low/medium/high/critical) for a governorate, derived from the synthetic-twin water-quality model. No live sensor data.",
        "category": "platform_data",
        "required_args": ["location"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.platform_data.get_salinity",
        "safety_notes": "Synthetic-twin estimate, NOT a live sensor reading. Real-world salinity sensors are not wired into the platform.",
        "unavailable_message": "Water-quality model is not loaded.",
        "example_usage": {"location": "basra"},
    },
    {
        "name": "getRainfall",
        "description": "Live rainfall and current weather for a governorate via WeatherAPI (cached).",
        "category": "weather",
        "required_args": ["region"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.platform_data.get_rainfall",
        "safety_notes": "Live external source. May fail; respect the 'unavailable' status if returned.",
        "unavailable_message": "Live weather fetch is currently unavailable.",
        "example_usage": {"region": "basra"},
    },
    {
        "name": "getConsumption",
        "description": "Annual baseline demand/supply/deficit estimate for a governorate.",
        "category": "platform_data",
        "required_args": ["governorate_name"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.platform_data.get_consumption",
        "safety_notes": "Annual estimate — not real-time meter data.",
        "unavailable_message": "Consumption data is not available for this governorate.",
        "example_usage": {"governorate_name": "baghdad"},
    },
    {
        "name": "getSystemOverview",
        "description": "Country-wide counts and governorate status breakdown from stored baselines.",
        "category": "platform_data",
        "required_args": [],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.platform_data.get_system_overview",
        "safety_notes": "Stored baseline status, not a live simulation result.",
        "unavailable_message": "System overview is not available right now.",
        "example_usage": {},
    },
    # ----- geography -----
    {
        "name": "getGeographyContext",
        "description": "Authoritative geography reference: river flow order, tributaries, region role for a governorate or river.",
        "category": "geography",
        "required_args": [],
        "optional_args": ["entity", "river"],
        "implemented": True,
        "handler": "services.ai.tools.geography.get_geography_context",
        "safety_notes": "Use this to ground any upstream/downstream/position claim. If empty, phrase positions cautiously.",
        "unavailable_message": "No geography reference available for this entity.",
        "example_usage": {"entity": "wasit", "river": "tigris"},
    },
    # ----- prediction -----
    {
        "name": "predictGovernorateRisk",
        "description": "Run the XGBoost risk classifier for a governorate; returns risk class, confidence, and top contributing factors.",
        "category": "prediction",
        "required_args": ["governorate_name"],
        "optional_args": ["horizon_days"],
        "implemented": True,
        "handler": "services.ai.tools.ml.predict_governorate_risk",
        "safety_notes": "Returns a risk class for present conditions. Horizon support is partial.",
        "unavailable_message": "Risk prediction model is not loaded.",
        "example_usage": {"governorate_name": "dhi_qar"},
    },
    {
        "name": "predictDaysToCritical",
        "description": "Estimated days until a governorate reaches a critical risk state. Heuristic baseline + current model class.",
        "category": "prediction",
        "required_args": ["governorate_name"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.ml.predict_days_to_critical",
        "safety_notes": "Heuristic estimate; not a precise countdown.",
        "unavailable_message": "Days-to-critical estimate is not available.",
        "example_usage": {"governorate_name": "dhi_qar"},
    },
    {
        "name": "forecastWaterDeficit",
        "description": "Synthetic-twin deficit_pct forecast for a governorate over 30d / 90d (or both if horizon_days omitted), with 90% split-conformal prediction intervals.",
        "category": "prediction",
        "required_args": ["region"],
        "optional_args": ["horizon_days"],
        "implemented": True,
        "handler": "services.ai.tools.ml.forecast_water_deficit",
        "safety_notes": "Trained on synthetic scenarios. Region must resolve to one governorate; broader regions are ambiguous.",
        "unavailable_message": "Deficit regressors are not loaded.",
        "example_usage": {"region": "basra", "horizon_days": 30},
    },
    {
        "name": "predictWaterQualityImpact",
        "description": "Synthetic-twin water-quality model: returns predicted_wqi_30d, water_quality_stress_index, and salinity_risk_level for a governorate.",
        "category": "prediction",
        "required_args": ["governorate_name"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.ml.predict_governorate_water_quality",
        "safety_notes": "Trained on synthetic digital-twin scenarios — not validated on real Iraqi WQI data.",
        "unavailable_message": "Water-quality model is not loaded.",
        "example_usage": {"governorate_name": "basra"},
    },
    {
        "name": "forecastDemand",
        "description": "Synthetic-twin 30d/90d demand forecast for a governorate, plus a categorical demand-pressure tier (low/medium/high/critical).",
        "category": "prediction",
        "required_args": ["governorate_name"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.ml.predict_governorate_demand",
        "safety_notes": "Trained on synthetic scenarios; horizons are deterministic seasonal projections, not real time-series.",
        "unavailable_message": "Demand forecaster is not loaded.",
        "example_usage": {"governorate_name": "basra"},
    },
    {
        "name": "predictDroughtSeverity",
        "description": "Synthetic-twin drought model: returns drought_index (0..1) and a discrete drought_level (normal/moderate/severe/extreme).",
        "category": "prediction",
        "required_args": ["governorate_name"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.ml.predict_governorate_drought",
        "safety_notes": "Composite of rainfall/flow/temperature/dam deficits — distinct from supply/demand risk_level.",
        "unavailable_message": "Drought model is not loaded.",
        "example_usage": {"governorate_name": "anbar"},
    },
    {
        "name": "recommendMitigationActions",
        "description": "Rank mitigation actions (demand cuts, dam release, diplomatic recovery, salinity treatment, etc.) by expected criticality_score reduction for a governorate.",
        "category": "prediction",
        "required_args": ["governorate_name"],
        "optional_args": ["top_k"],
        "implemented": True,
        "handler": "services.ai.tools.ml.recommend_governorate_actions",
        "safety_notes": "Action effects are modeled through the simulator's apply functions; real cost / feasibility is out of scope.",
        "unavailable_message": "Action recommender is not loaded.",
        "example_usage": {"governorate_name": "basra", "top_k": 3},
    },
    {
        "name": "clusterRiskProfile",
        "description": "Find which auto-discovered risk-profile cluster a governorate's current state belongs to, with the cluster's dominant drivers.",
        "category": "prediction",
        "required_args": ["governorate_name"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.ml.cluster_governorate_profile",
        "safety_notes": "Unsupervised KMeans over synthetic scenarios. Cluster names are auto-generated from z-scores.",
        "unavailable_message": "Clusterer is not loaded.",
        "example_usage": {"governorate_name": "anbar"},
    },
    {
        "name": "detectAnomaliesV2",
        "description": "IsolationForest + LocalOutlierFactor anomaly check for a governorate's current state; returns which detector(s) flagged and a short reason.",
        "category": "prediction",
        "required_args": ["governorate_name"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.ml.detect_governorate_anomaly_v2",
        "safety_notes": "Union rule: flag if either detector fires. Use detectAnomalies for the country-wide v1 IsolationForest sweep.",
        "unavailable_message": "Anomaly v2 is not loaded.",
        "example_usage": {"governorate_name": "basra"},
    },
    {
        "name": "forecastRiverFlow",
        "description": "Prophet flow forecast for Tigris or Euphrates over N days.",
        "category": "prediction",
        "required_args": ["river_name"],
        "optional_args": ["days"],
        "implemented": True,
        "handler": "services.ai.tools.ml.forecast_river_flow",
        "safety_notes": "Available for tigris and euphrates only.",
        "unavailable_message": "Flow forecasting is only available for Tigris and Euphrates.",
        "example_usage": {"river_name": "tigris", "days": 30},
    },
    {
        "name": "predictRiskAllGovernorates",
        "description": "Run the risk classifier for every governorate from baseline conditions; returns ranked danger-first list.",
        "category": "prediction",
        "required_args": [],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.ml.predict_risk_all_governorates",
        "safety_notes": "Bulk view of current-condition risk classes. Heuristic baseline.",
        "unavailable_message": "Risk classifier is not loaded.",
        "example_usage": {},
    },
    {
        "name": "detectAnomalies",
        "description": "Run the isolation-forest anomaly detector across all governorates; flag governorates whose current state looks unusual.",
        "category": "prediction",
        "required_args": [],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.ml.detect_anomalies_now",
        "safety_notes": "Flags unusual current-state patterns. Investigate further; do not present as failure.",
        "unavailable_message": "Anomaly detector is not loaded.",
        "example_usage": {},
    },
    # ----- simulation -----
    {
        "name": "runInflowReductionScenario",
        "description": "Hypothetical: river inflow drops by N percent. Returns top-impacted governorates, dam states, recommendations, consequences.",
        "category": "simulation",
        "required_args": [],
        "optional_args": ["river", "reduction_percent", "iran_reduction_percent"],
        "implemented": True,
        "handler": "services.ai.tools.simulation.run_inflow_reduction_scenario",
        "safety_notes": "Hypothetical scenario — clearly label results as a scenario, not current fact.",
        "unavailable_message": "Inflow reduction scenario could not be run.",
        "example_usage": {"river": "tigris", "reduction_percent": 20},
    },
    {
        "name": "runRainfallDecreaseScenario",
        "description": "Hypothetical: rainfall decreases by N percent across the country.",
        "category": "simulation",
        "required_args": ["rainfall_change_percent"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.simulation.run_rainfall_decrease_scenario",
        "safety_notes": "Hypothetical scenario — present as 'what if' not current fact.",
        "unavailable_message": "Rainfall decrease scenario could not be run.",
        "example_usage": {"rainfall_change_percent": -30},
    },
    {
        "name": "runConsumptionIncreaseScenario",
        "description": "Hypothetical: consumption (demand) increases by N percent.",
        "category": "simulation",
        "required_args": ["demand_change_percent"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.simulation.run_consumption_increase_scenario",
        "safety_notes": "Hypothetical scenario — present as 'what if' not current fact.",
        "unavailable_message": "Consumption increase scenario could not be run.",
        "example_usage": {"demand_change_percent": 15},
    },
    {
        "name": "runWaterQualityDeteriorationScenario",
        "description": "Hypothetical: water-quality index drops by N points across the country.",
        "category": "simulation",
        "required_args": ["quality_change"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.simulation.run_water_quality_deterioration_scenario",
        "safety_notes": "Hypothetical scenario — present as 'what if' not current fact.",
        "unavailable_message": "Water-quality scenario could not be run.",
        "example_usage": {"quality_change": -15},
    },
    {
        "name": "runCustomWaterScenario",
        "description": "Hypothetical: arbitrary combination of inflow/rainfall/demand/quality/dam-fill changes.",
        "category": "simulation",
        "required_args": [],
        "optional_args": [
            "turkey_reduction", "iran_reduction", "rainfall_change",
            "demand_change", "quality_change", "dam_fill_initial", "season",
        ],
        "implemented": True,
        "handler": "services.ai.tools.simulation.run_custom_water_scenario",
        "safety_notes": "Hypothetical scenario. Out-of-range params are clamped before simulation.",
        "unavailable_message": "Custom scenario could not be run.",
        "example_usage": {"turkey_reduction": 10, "rainfall_change": -20},
    },
    {
        "name": "listScenarioPresets",
        "description": "List preset 'what-if' scenarios (e.g. drought_2025, iran_cuts_diyala, normal_year) the user can load.",
        "category": "simulation",
        "required_args": [],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.simulation.list_scenario_presets",
        "safety_notes": "Read-only metadata. Run with runScenarioPreset.",
        "unavailable_message": "Preset list could not be retrieved.",
        "example_usage": {},
    },
    {
        "name": "runScenarioPreset",
        "description": "Run a named preset scenario from the simulation engine and return the full impact analysis.",
        "category": "simulation",
        "required_args": ["preset_id"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.simulation.run_scenario_preset",
        "safety_notes": "Hypothetical scenario — present as 'what if', not current fact.",
        "unavailable_message": "Preset scenario could not be run.",
        "example_usage": {"preset_id": "drought_2025"},
    },
    {
        "name": "listSavedScenarios",
        "description": "List user-saved scenario snapshots (params + summary). Use to re-run a previous experiment.",
        "category": "simulation",
        "required_args": [],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.simulation.list_saved_scenarios",
        "safety_notes": "Read-only listing of past experiments. Not used as truth on its own.",
        "unavailable_message": "Saved scenarios could not be listed.",
        "example_usage": {},
    },
    {
        "name": "saveScenarioResult",
        "description": "Persist a named scenario snapshot (params + summary + optional Arabic headline) for later re-run.",
        "category": "simulation",
        "required_args": ["name", "params"],
        "optional_args": ["summary", "consequences_headline"],
        "implemented": True,
        "handler": "services.ai.tools.simulation.save_scenario_result",
        "safety_notes": "Saves a user-named experiment. Will not run the scenario.",
        "unavailable_message": "Scenario could not be saved.",
        "example_usage": {"name": "drought 2026", "params": {"turkey_reduction": 30, "rainfall_change": -40}},
    },
    # ----- expert_knowledge -----
    {
        "name": "searchExpertKnowledge",
        "description": "Search APPROVED expert knowledge entries by text + optional filters (governorate, river, topic).",
        "category": "expert_knowledge",
        "required_args": [],
        "optional_args": ["query", "filters"],
        "implemented": True,
        "handler": "services.ai.tools.expert_knowledge.search_expert_knowledge",
        "safety_notes": "Only approved entries are returned. Empty results means no approved entry — do not invent.",
        "unavailable_message": "Expert knowledge search is not available right now.",
        "example_usage": {"query": "Tigris drop monitoring", "filters": {"governorate": "wasit"}},
    },
    {
        "name": "savePendingExpertKnowledge",
        "description": "Capture an expert insight as a PENDING knowledge entry (not used until a reviewer approves it).",
        "category": "expert_knowledge",
        "required_args": ["payload"],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.expert_knowledge.save_pending_expert_knowledge",
        "safety_notes": "Pending entries are NOT trusted. Never present pending content as approved expertise.",
        "unavailable_message": "Expert knowledge capture is not available right now.",
        "example_usage": {"payload": {"content": "Sample expert observation", "entities": {"river": "tigris"}}},
    },
    {
        "name": "listPendingExpertKnowledge",
        "description": "List currently-pending expert knowledge entries (for admin review flows).",
        "category": "expert_knowledge",
        "required_args": [],
        "optional_args": [],
        "implemented": True,
        "handler": "services.ai.tools.expert_knowledge.list_pending_expert_knowledge",
        "safety_notes": "Administrative listing only; pending content must not be used as truth.",
        "unavailable_message": "Pending knowledge listing is not available right now.",
        "example_usage": {},
    },
    {
        "name": "getSimilarCases",
        "description": "Find approved expert cases similar to a query and optional location filter.",
        "category": "expert_knowledge",
        "required_args": [],
        "optional_args": ["query", "location"],
        "implemented": True,
        "handler": "services.ai.tools.expert_knowledge.get_similar_cases",
        "safety_notes": "Approved cases only. If empty, do not invent.",
        "unavailable_message": "Similar-case search is not available right now.",
        "example_usage": {"query": "drought", "location": "basra"},
    },
]


# Index built once at module import.
TOOLS: dict[str, ToolEntry] = {t["name"]: dict(t) for t in _TOOL_DEFINITIONS}
_HANDLER_CACHE: dict[str, Callable[..., Any]] = {}


def list_tools(*, category: Optional[str] = None) -> list[ToolEntry]:
    items = list(TOOLS.values())
    if category:
        items = [t for t in items if t["category"] == category]
    return items


def get_tool(name: str) -> Optional[ToolEntry]:
    return TOOLS.get(name)


def categories() -> list[str]:
    return sorted({t["category"] for t in TOOLS.values()})


def _resolve_handler(spec: ToolEntry) -> Callable[..., Any]:
    cached = _HANDLER_CACHE.get(spec["name"])
    if cached is not None:
        return cached
    dotted: str = spec["handler"]
    module_path, _, attr = dotted.rpartition(".")
    if not module_path:
        raise ValueError(f"Invalid handler path {dotted!r} for tool {spec['name']!r}")
    module = importlib.import_module(module_path)
    fn = getattr(module, attr, None)
    if not callable(fn):
        raise ValueError(f"Handler {dotted!r} is not callable")
    _HANDLER_CACHE[spec["name"]] = fn
    return fn


def validate_call(name: str, args: Optional[dict[str, Any]]) -> tuple[bool, list[str]]:
    """Return (ok, warnings). 'ok=False' means do not execute."""
    args = args or {}
    spec = get_tool(name)
    warnings: list[str] = []
    if spec is None:
        return False, [f"Unknown tool {name!r}"]
    missing = [a for a in spec["required_args"] if a not in args]
    if missing:
        return False, [f"Tool {name!r} missing required args: {missing}"]
    allowed = set(spec["required_args"]) | set(spec["optional_args"])
    unexpected = [k for k in args.keys() if k not in allowed]
    if unexpected:
        warnings.append(f"Tool {name!r} got unexpected args (ignored): {unexpected}")
    if not spec["implemented"]:
        warnings.append(f"Tool {name!r} is declared not implemented (will return unavailable)")
    return True, warnings


async def execute(name: str, args: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Validate, resolve handler, call (sync or async), and return a result dict."""
    args = dict(args or {})
    spec = get_tool(name)
    if spec is None:
        return {
            "status": "error",
            "source": "tool_registry",
            "reason": f"Unknown tool {name!r}",
        }
    if not spec["implemented"]:
        return {
            "status": "unavailable",
            "source": "tool_registry",
            "reason": spec.get("unavailable_message") or f"{name} not implemented",
        }

    ok, warnings = validate_call(name, args)
    if not ok:
        return {
            "status": "error",
            "source": "tool_registry",
            "reason": warnings[0] if warnings else "Invalid call",
        }

    # Drop unexpected kwargs so handler signatures stay clean.
    allowed = set(spec["required_args"]) | set(spec["optional_args"])
    filtered = {k: v for k, v in args.items() if k in allowed}

    start = time.perf_counter()
    try:
        fn = _resolve_handler(spec)
        if inspect.iscoroutinefunction(fn):
            payload = await fn(**filtered)
        else:
            payload = await asyncio.to_thread(fn, **filtered)
    except TypeError as e:
        payload = {"status": "error", "source": "tool_registry", "reason": f"Bad args for {name}: {e}"}
    except Exception as e:
        logger.exception("Tool %s crashed", name)
        payload = {"status": "error", "source": "tool_registry", "reason": f"{name} crashed: {e}"}

    latency_ms = round((time.perf_counter() - start) * 1000, 1)
    if isinstance(payload, dict):
        payload.setdefault("_tool_meta", {})
        payload["_tool_meta"]["latency_ms"] = latency_ms
        if warnings:
            payload["_tool_meta"]["warnings"] = warnings
    return payload


def summary_for_prompt() -> list[dict[str, Any]]:
    """Compact summary suitable for embedding into the classifier prompt."""
    summary = []
    for t in TOOLS.values():
        summary.append({
            "name": t["name"],
            "category": t["category"],
            "description": t["description"],
            "required_args": t["required_args"],
            "optional_args": t["optional_args"],
            "implemented": t["implemented"],
        })
    return summary
