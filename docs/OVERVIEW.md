# Nahrain AI — Complete Project Overview

A digital-twin water-management system for Iraq. It models the country's
water situation across 18 governorates, 11 dams, the Tigris/Euphrates and
their tributaries, the lakes and southern marshes, and the upstream
dependencies on Turkey/Iran/Syria — and exposes that model through:

1. A FastAPI backend that runs a physics simulator + 13 ML models +
   an LLM-driven AI assistant.
2. A React Native (Expo) mobile app in Arabic-first RTL that visualizes
   the state, runs what-if scenarios live over WebSocket, and chats
   with the AI assistant.

The whole thing is one monorepo:

```
nahrain-ai/
├── nahrain-backend/   # FastAPI + ML + AI orchestrator
├── mobile/            # Expo / React Native UI (RTL Arabic)
├── n8n/               # Optional expert-review workflow (Telegram)
└── docs/              # Project documentation
```

---

## 1. What the system does (in plain terms)

Iraq sits at the tail of two transboundary rivers (Tigris, Euphrates) whose
headwaters are in Turkey and whose major tributaries (Diyala, Karkheh,
Karun) come from Iran. About 71% of Iraq's surface water is externally
sourced. Climate stress + upstream dam construction + salinity intrusion
into the southern delta are the dominant pressures.

Nahrain AI builds a **digital twin** of that system. The twin is:

- **Static reference data** for every governorate, dam, river, lake, marsh,
  and external water source (FAO / ESCWA / USGS / 2026 ministerial
  statements baseline).
- **A physics engine** (`services/water_balance.py`) that computes per-
  governorate supply, demand, deficit, and risk under any combination of
  inflow reduction, rainfall change, demand change, and dam-fill state.
- **A live weather layer** (WeatherAPI.com per governorate) that can
  replace the simulator's national `rainfall_change` knob with per-gov
  real measurements when the client opts in.
- **13 ML models** that approximate, classify, forecast, cluster, and
  recommend on top of 20 000 synthetic scenarios produced by the physics
  engine — explicitly NOT validated on real-world data.
- **An LLM-driven orchestrator** that classifies a user's intent, plans
  which tools to call (platform data, ML, simulator, weather, expert
  knowledge, geography), runs them, and synthesizes a grounded Arabic
  or English answer with sources and uncertainty metadata.

---

## 2. Tech stack

### Backend — Python 3.11+

| Layer            | Library / version                            |
|------------------|----------------------------------------------|
| HTTP framework   | FastAPI 0.115.0 + Uvicorn 0.32 (standard)    |
| Validation       | Pydantic 2.9                                 |
| WebSocket        | `websockets` 13.1 (FastAPI native)           |
| Data wrangling   | pandas 2.2.3 + numpy 2.1                     |
| Classical ML     | scikit-learn 1.5.2 (IsolationForest, LOF, KMeans, isotonic calibration) |
| Gradient boost   | XGBoost 2.1.1 (5 regressors + classifier + demand/quality/drought) |
| Time-series      | Prophet 1.1.6 (Tigris + Euphrates flow forecaster) |
| Model serdes     | joblib 1.4.2                                  |
| Storage          | SQLite (stdlib) — `data/ai.sqlite3` for AI conversations, messages, metrics, and expert knowledge |
| LLM gateway      | OpenRouter (chat completion + SSE streaming) |
| ASR (voice)      | Any OpenAI-compatible `/audio/transcriptions` (Whisper default) |
| External weather | WeatherAPI.com (cached per governorate)      |
| Testing          | pytest 8.3.3 + httpx 0.27                    |
| Env              | python-dotenv                                |

### Mobile — Expo 54 / React Native 0.81

| Layer          | Library                                     |
|----------------|---------------------------------------------|
| Runtime        | Expo SDK 54 (`expo ~54.0.33`), React 19.1   |
| Navigation     | `@react-navigation/native` 7 + native-stack 7 |
| RTL            | `I18nManager.forceRTL(true)` at boot        |
| Fonts          | IBM Plex Sans Arabic (400/500/600/700), Inter (500/600/700), JetBrains Mono 500 — all via `@expo-google-fonts/*` |
| SVG            | `react-native-svg` 15.12.1 (charts, map, icons drawn inline) |
| Sliders        | `@react-native-community/slider` 5.0.1      |
| Effects        | `expo-blur` 15 (frosted overlays)           |
| Safe areas     | `react-native-safe-area-context` 5.6        |
| State          | React Context — `LiveProvider`, `SimProvider`, `NavCtx` |
| Transport      | `fetch` + XHR (for SSE — RN has no ReadableStream), WebSocket for the simulator |

### LLM models used through OpenRouter

Defined in [config.py](../nahrain-backend/config.py):

| Role            | Default model                          | Notes |
|-----------------|----------------------------------------|-------|
| Main answer     | `qwen/qwen3-max`                       | Long Arabic context, strong RTL output |
| Fallback answer | `google/gemini-2.5-flash`              | Used if main times out / errors |
| Classifier      | `google/gemini-2.0-flash-001`          | JSON-only intent classifier — small and fast |
| ASR (optional)  | `whisper-1` (configurable)             | Off by default; needs `AI_ASR_PROVIDER_API_KEY` |

All overridable via env (`OPENROUTER_MAIN_MODEL`,
`OPENROUTER_FALLBACK_MODEL`, `OPENROUTER_CLASSIFIER_MODEL`, `AI_ASR_*`).

---

## 3. Backend architecture

Entry point [main.py](../nahrain-backend/main.py) wires routers, runs the
async `lifespan`:

1. `data_loader.load_all()` — loads JSON datasets into memory dicts.
2. `refresh_expert_index()` — builds the legacy expert-knowledge index.
3. `ml_predictor.load()` — joblib-loads every `.pkl` in
   `ml/trained_models/` (28 artifacts) and exposes them on a single object.
4. `ai_entity_registry.load()` — builds the AI orchestrator's authoritative
   entity registry (governorates, rivers, dams, topics).
5. `openrouter_client.open_session()` — async httpx client with retries.

CORS is wide-open by default for dev, locked via `CORS_ORIGINS` in prod.

### 3.1 Routers (REST surface)

Mounted at `/api/*` (and `/ws/*` for the simulator):

| Prefix | File | What it exposes |
|--------|------|-----------------|
| `/api/dams` | [routers/dams.py](../nahrain-backend/routers/dams.py) | All 11 dams, by id, by river, by governorate |
| `/api/rivers` | [routers/rivers.py](../nahrain-backend/routers/rivers.py) | Rivers + tributaries, current flow figures |
| `/api/governorates` | [routers/governorates.py](../nahrain-backend/routers/governorates.py) | All 18 governorates, per-id risk, dependency upstream dams + rivers |
| `/api/lakes` + `/api/marshes` | [routers/lakes.py](../nahrain-backend/routers/lakes.py) | Tharthar/Habbaniyah/Razzaza + UNESCO southern marshes |
| `/api/water-sources` | [routers/water_sources.py](../nahrain-backend/routers/water_sources.py) | External (Turkey/Iran/Syria) dependency split |
| `/api/stats` | [routers/stats.py](../nahrain-backend/routers/stats.py) | KPI dashboard, alerts, by-region aggregates, history ring-buffer (~24h @ 10s poll) |
| `/api/predict` | [routers/predictions.py](../nahrain-backend/routers/predictions.py) | All ML model endpoints (see §4) |
| `/api/weather` | [routers/weather.py](../nahrain-backend/routers/weather.py) | Cached WeatherAPI per governorate (+forecast) |
| `/api/scenarios` | [routers/scenarios.py](../nahrain-backend/routers/scenarios.py) | Persist / load user-saved scenario snapshots |
| `/api/expert` | [routers/expert.py](../nahrain-backend/routers/expert.py) | Legacy rule-based expert chat (kept as fallback) |
| `/api/ai` | [routers/ai.py](../nahrain-backend/routers/ai.py) | New AI orchestrator (chat, chat/stream, reports, voice, analytics, expert-knowledge approval) |
| `/ws/simulate` | [routers/simulation.py](../nahrain-backend/routers/simulation.py) | Live what-if WebSocket — `update` and `load_scenario` messages |

### 3.2 Services (domain logic)

[services/](../nahrain-backend/services/):

- **data_loader.py** — loads the bundled JSON datasets into in-memory dicts
  keyed by id. Single source of truth for static facts.
- **water_balance.py** — the **physics engine**. `calculate_governorate_balance`,
  `calculate_river_flows`, `calculate_dam_states`, `simulate_scenario`,
  and derived projections (demand, water quality, salinity tier, drought
  signals). Risk tiers are derived from a composite **criticality_score**,
  not from rule-of-thumb thresholds.
- **consequences.py** — turns a simulation result into a human-legible
  consequence narrative + timeline (`compute_consequences`,
  `_build_timeline`).
- **recommendation.py** — synthesizes Arabic recommendations from a
  simulation snapshot (irrigation cuts, dam-release schedules, etc.).
- **ml_predictor.py** — the unified ML inference façade. Projects the
  legacy `conditions` dict into the v2 scenario schema, runs every model,
  and embeds a `model_metadata` block per response
  (`validated_on_real_world_data: false`, `ground_truth_source`,
  `training_data_type`, model name + version).
- **anomaly_detector.py** — v1 IsolationForest country-wide sweep
  (legacy; kept for `/api/predict/anomalies`).
- **baseline_conditions.py** — turns a governorate record into the
  17-field scenario dict that the ML pipeline expects.
- **weather.py** — WeatherAPI client + per-gov rainfall-deviation
  computation (`rainfall_change_pct_for_gov`) and TTL cache.
- **scenarios.py** — preset scenarios (`drought_2025`, `iran_cuts_diyala`,
  `normal_year`) + saved-scenario persistence.
- **expert/** — legacy expert-chat (rule-based intent + retrieval + canned
  generator + feedback ratings/corrections), kept as a fallback.
- **ai/** — the new **AI orchestrator** (see §5).

### 3.3 ML pipeline

[nahrain-backend/ml/](../nahrain-backend/ml/) contains:

- **scenario_generator.py** — synthesizes 20 000 scenarios across 7
  archetypes + 5 stress groups (boundary, combined_crisis, extreme_drought,
  low_dam_storage, normal, southern_salinity, stress_extreme_low_rain_high_demand,
  stress_high_demand_low_dam, stress_high_salinity_low_flow,
  stress_sudden_upstream_shock, stress_unseen_combined_crisis,
  upstream_shock). 17 input fields per scenario.
- **pipeline.py / targets.py** — feature engineering (32-feature vector),
  per-model target derivations (demand pressure tier, drought level,
  salinity risk tier).
- **dataset.py** — train/val/test split + 12 holdout groups
  (one per archetype + stress family).
- **actions.py** — mitigation-action catalog: 10 physical levers
  (demand cut 10/25%, agriculture pressure cut, dam release, diplomatic
  recovery of Turkey/Iran cuts, salinity treatment, groundwater boost,
  WQI upgrade, no-action). Each is a deterministic transform of the
  scenario dict.
- **train_*.py** — one trainer per model:
  - `train_regression.py` — 5 XGBoost regressors
    (deficit_pct_30d, deficit_pct_90d, unmet_demand_mcm,
    storage_stress_index, criticality_score) + split-conformal prediction
    intervals (80/90/95%).
  - `train_classification.py` — XGBoost risk-tier classifier + isotonic
    calibration.
  - `train_demand.py` — demand 30d + 90d regressors + 4-class pressure
    classifier.
  - `train_quality.py` — WQI 30d + water-quality stress regressor +
    4-class salinity tier classifier.
  - `train_drought.py` — drought_index regressor + 4-class drought_level.
  - `train_recommendations.py` — action ranker (trained on 200 000
    scenario × action re-simulations).
  - `train_clustering.py` — KMeans k=6 risk-profile clusters with
    auto-generated names from z-scores.
  - `train_anomaly_v2.py` — IsolationForest + LOF combiner (union rule
    + per-feature contribution score).
  - `train_prophet.py` — Tigris + Euphrates flow forecasters.
  - `train_anomaly.py` — legacy v1 IsolationForest for the country-wide
    sweep.
- **leakage_audit.py** — drops leaky features per target, writes
  `leakage_audit.json`.
- **model_cards.py** — generates 13 JSON model cards under
  `trained_models/model_cards/` with per-class performance, scenario-holdout
  breakdown, calibration ECE, conformal-interval quantiles, intended use,
  known limitations, and an explicit
  *"not_intended_for_real_world_operational_prediction"* disclaimer.
- **trained_models/** — 28 `.pkl` artifacts + `metrics.json` +
  `holdout_report.json` + `leakage_audit.json` + `model_cards/`.

Training takes ~5–10 min total; ML tests skip when artifacts are missing.

---

## 4. The 13 ML models — what each one does

All v2 models are trained on **synthetic scenarios** with simulator-
generated ground truth. Every response carries `validated_on_real_world_data: false`.

| # | Model | Purpose | Output | Endpoint |
|---|-------|---------|--------|----------|
| 1 | **Risk classifier** (XGBoost + isotonic calibration) | Discrete water-risk tier from 32-feature scenario vector | `safe / warning / danger` + calibrated probs (test acc 98.7%, balanced 98.0%, ECE 0.0047) | `GET /api/predict/risk/{gov}` |
| 2 | **Deficit pct 30d regressor** | 30-day deficit % point estimate | float + 80/90% conformal PI | bundled into risk response |
| 3 | **Deficit pct 90d regressor** | 90-day deficit % point estimate | float + conformal PI | bundled |
| 4 | **Unmet demand MCM regressor** | Absolute unmet demand in MCM | float + conformal PI | bundled |
| 5 | **Storage stress index regressor** | Dimensionless storage stress | float + conformal PI | bundled |
| 6 | **Criticality score regressor** | The composite that drives risk binning | float + conformal PI | bundled |
| 7 | **Demand 30d / 90d regressors + pressure classifier** | Forecast demand_mcm at 30d/90d + 4-tier pressure (low/medium/high/critical) | dict | `GET /api/predict/demand/{gov}` |
| 8 | **Water quality model** (regressors + salinity classifier) | predicted_wqi_30d + water_quality_stress_index + salinity_risk_level (low/medium/high/critical) | dict | `GET /api/predict/quality/{gov}` |
| 9 | **Drought model** (drought_index regressor + drought_level classifier) | drought_index (0..1) + normal/moderate/severe/extreme | dict | `GET /api/predict/drought/{gov}` |
| 10 | **Action recommender** | Rank the 10 mitigation actions by expected reduction in criticality_score | top-k actions, each with predicted Δ | `GET /api/predict/recommendations/{gov}?top_k=N` |
| 11 | **Scenario clusterer** (KMeans k=6) | Which auto-discovered risk-profile a governorate's current state matches | cluster_id + dominant drivers (z-score named) | `GET /api/predict/cluster/{gov}` |
| 12 | **Anomaly v2** (IsolationForest ∪ LOF) | Is this governorate's current state unusual? | flag + which detector(s) fired + per-feature contribution | `GET /api/predict/anomaly-v2/{gov}` |
| 13 | **Prophet flow forecaster** | Tigris + Euphrates flow N days ahead | yhat + yhat_lower/upper time series | `GET /api/predict/flow/{tigris\|euphrates}?days=30` |

Plus the **legacy v1 IsolationForest** for the country-wide sweep:
`GET /api/predict/anomalies`.

The pipeline also writes a `metrics.json` summary, per-target leakage
audit, and a 12-group scenario-holdout report after each training pass.
Conformal calibration quantiles (q50/q80/q90/q95) are saved alongside
each regressor for honest prediction-interval reporting.

---

## 5. The AI orchestrator (Phase 6 — registry-driven)

[services/ai/](../nahrain-backend/services/ai/) — the most complex part of
the backend. The orchestrator's job per chat turn:

1. **Load history** — from SQLite if a `conversation_id` was passed,
   else from the request payload.
2. **Classify** ([intent_classifier.py](../nahrain-backend/services/ai/intent_classifier.py))
   — LLM-first classification (`OPENROUTER_CLASSIFIER_MODEL`), then a
   validator coerces the JSON against the **entity registry** (canonical
   governorate / river / dam / topic names + Arabic + English aliases),
   the **intent registry**, the **tool registry**, and the **geography
   registry**. Output: `intent`, `entities`, `needs` flags, optional
   LLM-proposed `tool_plan`, confidence, source, warnings.
3. **Plan** ([orchestrator.py:174](../nahrain-backend/services/ai/orchestrator.py#L174))
   — start with any LLM-proposed tools, augment from intent + `needs`
   defaults, canonical-dedup (folds aliasing, sign of `reduction`, numeric
   precision), apply per-category caps (default: 8 total tool calls,
   2 simulations, 4 ML calls per request — env-configurable).
4. **Execute** — call every tool through the registry. Each tool is a
   dotted import path resolved lazily; handlers may be sync or async.
   Latency + warnings are recorded; failures degrade to
   `status: error / unavailable` without crashing the turn.
5. **Generate answer** — main answer model
   (`OPENROUTER_MAIN_MODEL=qwen/qwen3-max`); on failure, falls back to
   `OPENROUTER_FALLBACK_MODEL=google/gemini-2.5-flash`. System prompt
   forbids inventing numbers when tools returned `unavailable`. Last
   `AI_CHAT_HISTORY_TURNS=6` turns + a synthetic tool-context message
   are passed in. Cap is `AI_CHAT_ANSWER_MAX_TOKENS=512` per turn
   (long reports use a separate, larger budget via `/api/ai/reports/generate`).
6. **Persist + emit metrics** — append user + assistant messages to
   `ai_messages`, record a row in `ai_metrics` (intent, language,
   classifier source/confidence, latency, tool counts, scenario flag,
   live-data flag, expert-knowledge flag, rejected count).
7. **Return** a `ChatResponse`: `answer`, `conversation_id`, `model`,
   `fallback_used`, `latency_ms`, `sources[]` (per-tool one-line summary),
   `meta{}` (is_scenario, expert_knowledge_used, live_data_used,
   classifier_confidence/source, model_confidences[], data_quality_notes[],
   limitations[], unavailable_tools[]). With `debug=true`, also returns
   the raw classification, classification warnings, unresolved entities,
   tool calls, rejected tools, and tool results.

### 5.1 Streaming variant

`POST /api/ai/chat/stream` — same pipeline but the answer LLM is consumed
as SSE: emits `meta` → `delta`* → `done` (or `error`). The mobile app
parses these with XHR + buffer scanning because React Native's `fetch`
doesn't expose `ReadableStream`. See
[mobile/src/api/client.js:160](../mobile/src/api/client.js#L160).

### 5.2 Tool registry (the "skills" the AI has)

[services/ai/registry/tools.py](../nahrain-backend/services/ai/registry/tools.py)
defines 32 tools in 5 categories. Each has `required_args`,
`optional_args`, `implemented`, `handler`, `safety_notes`,
`unavailable_message`, and `example_usage`.

**Platform data (8):** `getGovernorateStatus`, `getRiverStatus`,
`getDamStatus`, `getWaterQuality`, `getSalinity`, `getRainfall`,
`getConsumption`, `getSystemOverview`.

**Geography (1):** `getGeographyContext` — authoritative upstream/
downstream/tributary reference; forced on whenever a positional trigger
(upstream, downstream, before, after, شمال, جنوب, …) appears in the
user message.

**Prediction (12):** `predictGovernorateRisk`, `predictDaysToCritical`,
`forecastWaterDeficit`, `predictWaterQualityImpact`, `forecastDemand`,
`predictDroughtSeverity`, `recommendMitigationActions`,
`clusterRiskProfile`, `detectAnomaliesV2`, `forecastRiverFlow`,
`predictRiskAllGovernorates`, `detectAnomalies`.

**Simulation (8):** `runInflowReductionScenario`,
`runRainfallDecreaseScenario`, `runConsumptionIncreaseScenario`,
`runWaterQualityDeteriorationScenario`, `runCustomWaterScenario`,
`listScenarioPresets`, `runScenarioPreset`, `listSavedScenarios`,
`saveScenarioResult`.

**Expert knowledge (4):** `searchExpertKnowledge`,
`savePendingExpertKnowledge`, `listPendingExpertKnowledge`,
`getSimilarCases` — backed by SQLite tables; admin endpoints approve /
reject pending entries.

### 5.3 AI sub-modules

| File | Role |
|------|------|
| [auth.py](../nahrain-backend/services/ai/auth.py) | `require_admin` dep — gates `/registry`, `/expert-knowledge`, `/compare-models`, `/analytics/*` behind `AI_ADMIN_TOKEN` |
| [compare.py](../nahrain-backend/services/ai/compare.py) | Admin eval tool: run the same prompt against N OpenRouter models in parallel |
| [reports.py](../nahrain-backend/services/ai/reports.py) | Generate a structured Nahrain AI report as typed JSON (`POST /api/ai/reports/generate`) |
| [voice.py](../nahrain-backend/services/ai/voice.py) | OpenAI-compatible ASR client (Whisper default); returns 503 if `AI_ASR_PROVIDER_API_KEY` is unset |
| [store.py](../nahrain-backend/services/ai/store.py) | SQLite layer: conversations, messages, expert_knowledge, metrics |
| [provider/openrouter.py](../nahrain-backend/services/ai/provider/openrouter.py) | Async httpx client w/ retries, timeouts, SSE streaming |
| [prompts/system.py](../nahrain-backend/services/ai/prompts/system.py) | Answer-model system prompt (grounding, no-invention rule, Arabic-first) |
| [prompts/classifier.py](../nahrain-backend/services/ai/prompts/classifier.py) | Classifier system prompt — built dynamically from registry snapshots |
| [registry/entities.py](../nahrain-backend/services/ai/registry/entities.py) | Canonical entity catalog (governorates/rivers/dams/topics + aliases) |
| [registry/intents.py](../nahrain-backend/services/ai/registry/intents.py) | Intent catalog (river_analysis, dam_analysis, governorate_analysis, scenario_simulation, risk_prediction, water_quality_question, salinity_question, expert_knowledge_capture, comparison, decision_recommendation, report_request, current_status_question, …) |
| [registry/geography.py](../nahrain-backend/services/ai/registry/geography.py) | River flow order, tributaries, region tiers |
| [registry/normalizer.py](../nahrain-backend/services/ai/registry/normalizer.py) | Folds Arabic + English aliases to canonical ids |
| [registry/arg_canon.py](../nahrain-backend/services/ai/registry/arg_canon.py) | Canonical-key dedup for plan items |
| [registry/validator.py](../nahrain-backend/services/ai/registry/validator.py) | Coerces classifier JSON against the registries |
| [tools/](../nahrain-backend/services/ai/tools/) | Tool implementations: `platform_data.py`, `geography.py`, `ml.py`, `simulation.py`, `expert_knowledge.py` |

### 5.4 AI endpoint surface (mounted at `/api/ai`)

| Endpoint | Method | What it does |
|----------|--------|--------------|
| `/chat` | POST | One-turn synchronous chat → `ChatResponse` |
| `/chat/stream` | POST | Same as above but SSE-streamed |
| `/conversations` | GET | List recent conversations |
| `/conversations/{id}` | GET | Conversation + 200 most recent messages |
| `/conversations/{id}` | DELETE | Delete a conversation |
| `/health` | GET | Reports whether OpenRouter is configured + which models are wired |
| `/expert-knowledge` | GET (admin) | List entries, with status counts |
| `/expert-knowledge/pending` | GET (admin) | Pending queue |
| `/expert-knowledge/{id}` | GET (admin) | One entry |
| `/expert-knowledge/{id}/approve` | POST (admin) | Approve a pending entry |
| `/expert-knowledge/{id}/reject` | POST (admin) | Reject a pending entry |
| `/voice/transcribe` | POST | Multipart audio upload → text (503 if ASR not configured) |
| `/voice/health` | GET | Reports whether ASR is configured |
| `/reports/generate` | POST | Long-form structured Nahrain AI report (typed JSON) |
| `/compare-models` | POST (admin) | Run the same prompt against N models in parallel |
| `/analytics/summary` | GET (admin) | Intent distribution, fallback rate, latency percentiles |
| `/analytics/recent` | GET (admin) | Recent metric rows |
| `/registry` | GET (admin) | Snapshot of what the classifier sees |

---

## 6. The WebSocket simulator

`WS /ws/simulate` ([routers/simulation.py](../nahrain-backend/routers/simulation.py))
accepts two message types:

```json
{ "type": "update", "params": {
    "turkey_reduction": 30,      // % cut on Tigris/Euphrates inflow from Turkey
    "iran_reduction": 15,        // % cut on Iranian tributaries
    "rainfall_change": -25,      // % vs reference (1.5 mm/day climatology)
    "demand_change": 10,         // % vs baseline
    "quality_change": -5,        // WQI points
    "dam_fill_initial": 65,      // %
    "season": 3,                 // 1=winter, 2=spring, 3=summer, 4=fall
    "use_real_weather": false    // if true, overrides rainfall per-gov from WeatherAPI
}}
```

```json
{ "type": "load_scenario", "scenario_id": "drought_2025" }
```

Presets: `normal_year`, `drought_2025` (Turkey -35%, Iran -25%, rain -45%),
`iran_cuts_diyala` (Iran -50%).

The response is a single `simulation_result` event with per-governorate,
per-river, per-dam state, a top-level `summary` (BCM totals + counts in
each tier), `recommendations[]`, and `consequences{}` (a generated
narrative + timeline). Target latency < 500 ms; computation runs on a
thread via `asyncio.to_thread`.

Per-governorate weather override is computed from
`rainfall_change_pct_for_gov` against the configured climatology
(`RAINFALL_REFERENCE_MM_PER_DAY=1.5`, tuned so a wet northern winter is
≈ +20% and a dry southern summer ≈ -40%).

---

## 7. Mobile app — every screen, every feature

[mobile/](../mobile/) is an Expo SDK 54 app. Entry point
[App.js](../mobile/App.js) forces RTL at boot, loads IBM Plex Sans Arabic
as the default font for every `Text` / `TextInput`, wraps the navigator
in `LiveProvider` + `SimProvider`, and uses
`createNativeStackNavigator` with all 11 screens. Headers hidden;
animation: fade 180 ms.

### 7.1 Providers (state)

- **LiveProvider** ([contexts/LiveProvider.js](../mobile/src/contexts/LiveProvider.js))
  — polls `/api/stats/dashboard` and `/api/stats/history` every ~10 s;
  exposes `total`, `flow`, `fill`, `riskCount`, `topRisks`, `alerts`,
  `history` to any consumer.
- **SimProvider** ([contexts/SimProvider.js](../mobile/src/contexts/SimProvider.js))
  — manages the WebSocket simulator: parameter state + live results +
  reconnect.
- **NavCtx** ([contexts/NavCtx.js](../mobile/src/contexts/NavCtx.js))
  — `useNav().go('ScreenName')` helper used everywhere instead of the
  raw navigator.

### 7.2 API client

[mobile/src/api/client.js](../mobile/src/api/client.js) — resolves the
backend base URL from `EXPO_PUBLIC_API_URL`, then `window.location.hostname`
(web), then the Metro bundle URL host (native), then `localhost:8000`.
Logs the resolved URL on boot.

- `api.*` — typed wrappers around every REST endpoint.
- `aiChatStream(...)` — SSE consumer (XHR + buffer parsing).
- `openSimulation({...})` — WebSocket helper returning `{ update,
  loadScenario, close, isOpen }`.

There are also focused hooks:
[useIntelligence.js](../mobile/src/api/useIntelligence.js),
[useSimulation.js](../mobile/src/api/useSimulation.js),
[useWeather.js](../mobile/src/api/useWeather.js).

### 7.3 Theme

[theme.js](../mobile/src/theme.js) — design tokens (mirror `:root` CSS).
Palette is a calm blue/cyan + slate scale, with traffic-light accent
colors (green/amber/red) and a purple accent reserved for AI output.
Three shadow tiers (`sm/md/lg`) and a common `card` style. Three font
families: Arabic (IBM Plex), numeric (Inter), monospace (JetBrains
Mono).

### 7.4 Components

[mobile/src/components/](../mobile/src/components/):

| Component | Role |
|-----------|------|
| `Logo.js` | The Nahrain mark (SVG) |
| `ScreenHeader.js` | Top bar |
| `BottomNav.js` + `NavIcon.js` | Persistent 5-tab bottom nav |
| `Button.js` | Primary + `IconButton` |
| `Pill.js` | Tag + `StatusDot` + `ConfidenceBadge` |
| `AnimNumber.js` | Smooth number-roll for KPIs |
| `BarTrack.js` | 18-cell risk-distribution bar |
| `Charts.js` | `Sparkline` + `AreaChart` (inline SVG, no chart library) |
| `IraqMap.js` | Custom inline-SVG map of Iraq with 18 governorate paths |
| `WeatherOverlay.js` | Frosted weather snippet over the map |
| `IntelligencePanel.js` | Renders ML-prediction blocks (risk/demand/drought/quality/recommendations/cluster/anomaly) |
| `ConsequencesPanel.js` | Renders `compute_consequences` output |
| `ScenariosModal.js` | Picker for presets + saved scenarios |
| `GovDetailModal.js` + `GovDetailBody.js` | Tap a gov → drawer with full breakdown |
| `Skeleton.js` | Loading placeholders |

### 7.5 Screens

All 11 screens (registered in [App.js](../mobile/App.js)):

| Screen | LOC | What it shows |
|--------|-----|---------------|
| **HomeScreen** ([screens/HomeScreen.js](../mobile/src/screens/HomeScreen.js)) | 449 | Dashboard. 4 hero KPIs (total BCM, flow, dam fill, governorates in danger) with sparklines, a 12-pt forecast curve driven by the worst top-risk's deficit %, the 18-cell risk bar, top-3 risks, top recommendation, bottom nav |
| **MapScreen** ([screens/MapScreen.js](../mobile/src/screens/MapScreen.js)) | 360 | Iraq map colored by per-gov risk tier, weather overlay, tap a governorate → opens the detail modal |
| **GovernorateScreen** ([screens/GovernorateScreen.js](../mobile/src/screens/GovernorateScreen.js)) | 83 | Hosts `GovDetailBody`; deep-link from the map or alerts |
| **SimulationScreen** ([screens/SimulationScreen.js](../mobile/src/screens/SimulationScreen.js)) | 783 | Live what-if sandbox. Sliders for the 7 levers (`turkey_reduction`, `iran_reduction`, `rainfall_change`, `demand_change`, `quality_change`, `dam_fill_initial`, `season`), preset chips. The sliders start at today's conditions. WebSocket pushes a fresh result on every slider release. |
| **ResultsScreen** ([screens/ResultsScreen.js](../mobile/src/screens/ResultsScreen.js)) | 356 | Detailed breakdown of the most recent simulation: governorate cards, dam states, river flows, consequence narrative + timeline |
| **ForecastScreen** ([screens/ForecastScreen.js](../mobile/src/screens/ForecastScreen.js)) | 454 | Prophet flow forecasts (Tigris / Euphrates), 30–180 day horizons, drought forecast, days-to-risk per governorate |
| **DamsScreen** ([screens/DamsScreen.js](../mobile/src/screens/DamsScreen.js)) | 185 | All 11 dams, fill % bars, river/governorate they belong to |
| **SourcesScreen** ([screens/SourcesScreen.js](../mobile/src/screens/SourcesScreen.js)) | 251 | External (Turkey/Iran/Syria) dependency, rivers, lakes, marshes, water sources |
| **ExpertScreen** ([screens/ExpertScreen.js](../mobile/src/screens/ExpertScreen.js)) | 715 | The **AI chat**. SSE streaming with a blinking cursor, **bold** highlight rendering, RTL-aware bidi, mic button (voice → `/api/ai/voice/transcribe` → text → `/api/ai/chat`), sources panel, meta footer (intent + confidence + limitations + scenario flag), feature flags for the new orchestrator vs. legacy fallback (`USE_NEW_AI_CHAT`, `ENABLE_LEGACY_FALLBACK`, `SHOW_META_FOOTER`). |
| **ChatHistoryScreen** ([screens/ChatHistoryScreen.js](../mobile/src/screens/ChatHistoryScreen.js)) | 358 | Browse / resume / delete past conversations (backed by `/api/ai/conversations`) |
| **CredibilityScreen** ([screens/CredibilityScreen.js](../mobile/src/screens/CredibilityScreen.js)) | 125 | Data-quality + model-credibility disclosure. Explains the `real / estimated / simulated` tagging and that all v2 ML is synthetic-twin only. |

### 7.6 Notable mobile patterns

- **RTL throughout** — `I18nManager.forceRTL(true)` is called once at
  boot in [App.js:39](../mobile/App.js#L39). All `Text` and `TextInput`
  default to IBM Plex Sans Arabic via a `Comp.render`/`defaultProps`
  monkey-patch so font + color are inherited for free.
- **Bidi-safe rendering** — `RichText` in `ExpertScreen` renders mixed
  Arabic + numbers as a single `<Text>` with `writingDirection` set per
  message language.
- **Cold-boot fallbacks** — `HomeScreen` synthesizes a smooth curve
  ending at the current live value when the backend history ring buffer
  has fewer than 2 points, so charts are never blank but never lie about
  the current number.

---

## 8. Datasets (the static facts)

Bundled JSON files (top-level and copied into `nahrain-backend/data/`):

| File | Contents |
|------|----------|
| `governorates.json` (+ `iraq_governorates_full.geojson`) | 18 governorates: id, Arabic + English names, region tier, baseline demand/supply/deficit MCM/year, water-quality index, salinity tier, days_to_risk_estimated, dependencies |
| `dams.json` | 11 dams + barrages: river, governorate, capacity, estimated fill %, function, real/estimated tags |
| `rivers.json` | Tigris, Euphrates, tributaries (Diyala, Karkheh, Karun, Greater/Lesser Zab, Adhaim) with current flow figures |
| `lakes_and_marshes.json` | Tharthar, Habbaniyah, Razzaza + the UNESCO southern marshes (Hammar, Central, Hawizeh) |
| `water_sources.json` | External dependency split (Turkey/Iran/Syria) + dependency_summary |
| `scenarios.json` | User-saved scenario snapshots (mutable) |
| `expert_sessions.json` | Legacy expert-chat session log |
| `ai.sqlite3` | AI conversations / messages / metrics / expert knowledge |

Plus the **20 000-row training CSV** produced by `ml.dataset`, written
to `nahrain-backend/ml/data/`. The top-level
`nahrain_ml_training_data.csv` is the legacy v1 anomaly training set.

Every payload that contains a measurement carries a `data_quality` tag:

- **real** — from FAO / ESCWA / USGS / 2026 ministerial statements
- **estimated** — derived from real inputs
- **simulated** — produced by the physics engine

---

## 9. Configuration & secrets

All overridable via env (see [config.py](../nahrain-backend/config.py) and
[.env.example](../nahrain-backend/.env.example)):

| Var | Default | Notes |
|-----|---------|-------|
| `HOST` / `PORT` | `0.0.0.0` / `8000` | uvicorn bind |
| `CORS_ORIGINS` | `*` | Comma-separated; lock to mobile origin in prod |
| `LOG_LEVEL` | `info` | |
| `WEATHER_API_KEY` | (dev key bundled) | WeatherAPI.com |
| `WEATHER_CACHE_TTL_SECONDS` | `600` | 10 min |
| `RAINFALL_REFERENCE_MM_PER_DAY` | `1.5` | Climatology baseline |
| `OPENROUTER_API_KEY` | (empty) | Required for live chat |
| `OPENROUTER_MAIN_MODEL` | `qwen/qwen3-max` | |
| `OPENROUTER_FALLBACK_MODEL` | `google/gemini-2.5-flash` | |
| `OPENROUTER_CLASSIFIER_MODEL` | `google/gemini-2.0-flash-001` | |
| `AI_CHAT_ANSWER_MAX_TOKENS` | `512` | Per-turn cap |
| `AI_CHAT_HISTORY_TURNS` | `6` | History fed to answer model |
| `AI_MAX_TOOL_CALLS_PER_REQUEST` | `8` | |
| `AI_MAX_SIMULATION_CALLS_PER_REQUEST` | `2` | |
| `AI_MAX_ML_CALLS_PER_REQUEST` | `4` | |
| `AI_REQUIRE_ADMIN_AUTH` | `false` | Off in dev |
| `AI_ADMIN_TOKEN` | (empty) | Required if admin auth is on |
| `AI_ASR_PROVIDER_BASE_URL` | `https://api.openai.com/v1` | |
| `AI_ASR_PROVIDER_API_KEY` | (empty) | Empty disables voice |
| `AI_ASR_MODEL` | `whisper-1` | |

---

## 10. Run book

```bash
# --- backend ---
cd nahrain-backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Train the v2 pipeline (~5–10 min total).
python -m ml.dataset                  # 20k synthetic scenarios + 12 holdout groups
python -m ml.train_regression         # 5 XGBoost regressors + split-conformal PIs
python -m ml.train_classification     # XGBoost classifier + isotonic calibrator
python -m ml.train_demand             # demand 30d/90d + pressure tier
python -m ml.train_quality            # WQI + salinity-risk tier
python -m ml.train_drought            # drought_index + drought_level
python -m ml.train_recommendations    # action ranker (200k re-simulations)
python -m ml.train_clustering         # KMeans (k=6) risk profiles
python -m ml.train_anomaly_v2         # IsolationForest + LOF combiner
python -m ml.leakage_audit            # per-target leakage audit
python -m ml.model_cards              # 13 JSON model cards
python -m ml.train_prophet            # legacy v1
python -m ml.train_anomaly            # legacy v1

uvicorn main:app --reload
# Swagger: http://localhost:8000/docs

# --- mobile ---
cd mobile
npm install
npm start                # or: npm run android / ios / web
# Set EXPO_PUBLIC_API_URL when running on a real device.
```

Tests:

```bash
cd nahrain-backend && pytest -q
# ML tests auto-skip if their .pkl artifacts aren't present.
```

---

## 11. Project status

The datasets, physics engine, ML pipeline with model cards, AI orchestrator and
expert-review workflow are in place. It is a research prototype, not a live
national system.

---

## 12. Honest limitations

The project is upfront about what it is and isn't, and surfaces this
through both the API and the **CredibilityScreen** in the app:

- **No v2 ML model has been validated on real-world data.** Every
  response carries `model_metadata.validated_on_real_world_data: false`,
  `training_data_type: synthetic_scenarios`,
  `ground_truth_source: water_balance_simulation`, and a
  `not_intended_for_real_world_operational_prediction` clause. The
  simulator's own approximations propagate into every model.
- **The classifier is trained on a composite criticality_score**, not on
  the original `classify_risk` thresholds. On normal/baseline holdouts
  it dramatically out-performs the heuristic baseline (98% vs 43%).
  The harsh stress holdouts are almost all `danger`, so high scores there say
  little. Class counts are in the holdout report.
- **Snapshot-only predictions.** No temporal modelling beyond the
  `season` feature for the v2 models. Prophet handles the time-series
  case for Tigris / Euphrates only.
- **Split-conformal intervals are marginal**, not conditional on
  governorate or scenario type.
- **External weather is best-effort.** WeatherAPI failures fall back to
  the national `rainfall_change` knob; the response stays valid.
- **The AI orchestrator never invents values.** When a tool returns
  `unavailable` or `error`, the system prompt forbids fabrication and
  the meta block lists the unavailable tools and limitations explicitly.
