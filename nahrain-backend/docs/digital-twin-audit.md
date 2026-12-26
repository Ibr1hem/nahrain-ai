# Nahrain AI digital twin — accuracy & completeness audit

**Audit date:** 2026-05-27
**Scope:** the whole digital twin — data, physics, ML, AI orchestrator, and what users see.
**Use this as:** a working backlog. Each gap has a checkbox, status, problem, and concrete steps.

---

## TL;DR

The engine is a credible **digital twin for scenario analysis and decision support**, not a real-time operational system. Three data sources back every number on screen:

1. **Baseline data** from FAO / ESCWA / academic refs (most numbers — labeled `estimated`, not `live`).
2. **Physics simulation** (`services/water_balance.py`) running scenario "what-ifs".
3. **WeatherAPI** — the only live external feed (rainfall + air conditions per governorate).

The XGBoost risk model used to report a "99.5% accuracy" number. That number was misleading — it described agreement with the rule-based `classify_risk()` it was trained against. The v2 pipeline replaces it. We now report **synthetic digital-twin validation accuracy** alongside per-archetype scenario-holdout accuracy, balanced accuracy, weighted F1, calibration error, and per-class precision/recall. We do **not** display these as real-world accuracy — the model has never been validated against live Iraqi field measurements.

---

## 1. What is accurate and grounded — no fix needed

Awareness only. These are the load-bearing facts of the system.

| Item | Notes |
|---|---|
| Geography (river flow order, governorate position, basins) | Sourced and encoded in [config/ai/geography.json](../config/ai/geography.json). Verified against AI tests. |
| Dam capacities + locations for the 7 main dams (Mosul, Haditha, Dokan, Darbandikhan, Hamrin, Adhaim, Duhok) | `data_quality.capacity = real` in [data/dams.json](../data/dams.json). |
| Tigris annual flow (21.3 BCM at entry) | FAO AQUASTAT. |
| Population estimates per governorate | Public census-derived. |
| External-dependency math (71% from neighbors) | ESCWA / FAO. |
| Physics engine math | Physically plausible composition of supply/demand/vulnerability/season. Good for relative impact analysis. |
| WeatherAPI integration | Real live data with 10-min cache. |
| Consequence translations (hectares, MW, $) | Iraq-specific approximations explicitly labeled "if this held, here's the impact." |

---

## 2. Hard data gaps (external sources / sensors needed)

These can't be fixed by code alone.

### 2.1 Live dam fill
- [ ] **Status:** PARTIAL — `fill_percentage_estimated` is a static hand-set value per dam. `data_quality.current_storage` is correctly marked `estimated`, but the API doesn't surface that label.
- **Problem:** Decision-makers see "Mosul Dam: 85%" as if it were a real reading.
- **Steps:**
  1. Pull MoWR (Iraq Ministry of Water Resources) daily storage bulletins (they publish PDFs / press releases).
  2. Build a small ETL job (Python script + cron) that parses the daily file and writes to a new table `dam_storage_daily(dam_id, date, fill_pct, source)`.
  3. Update `get_dam_status` tool to read the latest row instead of the static JSON value.
  4. Add `last_updated` to the response so the AI tells the user the reading is from yesterday/today.
- **Effort:** Medium — depends on bulletin format stability.

### 2.2 Live river flow
- [ ] **Status:** NOT DONE — Tigris flow is a static `BASE_TIGRIS_FLOW_M3S = 2500` constant in [config.py](../config.py).
- **Problem:** Every scenario starts from the same baseline regardless of current hydrology.
- **Steps:**
  1. Identify candidate sources: MoWR gauging stations (Mosul, Kut, Nasiriyah), USGS partners, or satellite altimetry (Sentinel-3 / Sentinel-6).
  2. For each river_id, store time-series in a new table `river_flow_daily(river_id, date, discharge_m3s, source)`.
  3. Update `get_river_status` to return the most recent reading + a 7-day rolling average.
  4. Wire `_run_simulation` to use today's measured baseline instead of the static constant.
- **Effort:** High — requires sourcing real feeds; medium once sources are picked.

### 2.3 Live salinity
- [ ] **Status:** NOT DONE — `getSalinity` returns `unavailable` for every location.
- **Problem:** Basra salinity is one of the platform's headline topics, but the system can never answer "what is it right now?"
- **Steps:**
  1. Pilot 10 field sensors: 4 in Basra (Shatt al-Arab + canals), 3 in Dhi Qar, 3 in Maysan. Cheap TDS / EC sensors via LoRaWAN gateways.
  2. Backend: new table `salinity_readings(station_id, lat, lng, timestamp, tds_ppm, ec_ms_cm)`.
  3. Implement `get_salinity` tool: aggregate to gov-level (mean + max in last 24h) + return the station readings.
  4. Update the registry: flip `getSalinity.implemented` from false to true.
- **Effort:** High — requires hardware procurement + field deployment + telemetry. **Highest user-visible payoff.**

### 2.4 Real water-quality readings
- [ ] **Status:** PARTIAL — composite WQI per governorate is a stored baseline, not measured.
- **Problem:** Same misleading-confidence issue as dam fill.
- **Steps:**
  1. Either ingest MoWR water-quality lab data (turbidity, DO, BOD, nitrates), or use remote sensing for turbidity proxy (Sentinel-2 surface reflectance).
  2. New table `water_quality_readings(gov_id, date, parameter, value, source)`.
  3. Recompute WQI on a schedule from the raw measurements; preserve the historical series.
  4. Surface `last_updated` in the API.
- **Effort:** Medium-High.

### 2.5 Groundwater
- [ ] **Status:** NOT DONE — not modeled at all. Governorates list it as a `main_water_source` but the system has no numbers.
- **Problem:** 30%+ of Iraqi domestic + agri use in the south is groundwater. Ignoring it makes the deficit math optimistic.
- **Steps:**
  1. Add `groundwater_yield_mcm` to governorate schema.
  2. Seed from Iraq Geological Survey wells and FAO AQUASTAT (annual aquifer recharge).
  3. Optional: ingest GRACE / GRACE-FO satellite anomaly data for trend.
  4. Update `water_balance.calculate_governorate_balance()` to include a groundwater supply term.
- **Effort:** Medium.

### 2.6 Real-time consumption
- [ ] **Status:** PARTIAL — only annual estimates exist.
- **Problem:** Can't show "current usage trending high vs last week."
- **Steps:**
  1. Partner with utility operators (Baghdad Water Authority, Basra utility) for SCADA / metered flow feeds.
  2. Or: install bulk-supply meters at major distribution nodes.
  3. New table `consumption_daily(gov_id, date, sector, mcm)`.
  4. Update `get_consumption` tool to read the latest aggregate.
- **Effort:** High (depends on partnerships).

### 2.7 Drinking-water priority schema
- [ ] **Status:** NOT DONE — field doesn't exist in any data file.
- **Problem:** The spec calls out drinking-water priority as a focus area; the system has no representation of it.
- **Steps:**
  1. Add `drinking_water_priority_weight` (0-1) per governorate.
  2. Add `population_served_drinking_mcm_year` and a separate drinking-supply track.
  3. Update `classify_risk()` to use drinking-water as a hard floor (e.g. "if drinking supply < threshold, force `danger`").
  4. Wire a new tool `getDrinkingWaterStatus(governorate_name)` that returns priority weight + current drinking deficit.
- **Effort:** Medium — schema + physics changes are mechanical, but choosing the right policy weights requires expert input.

### 2.8 Soil moisture / agricultural pressure
- [ ] **Status:** NOT DONE.
- **Problem:** Can't differentiate "low flow with healthy soil" from "low flow + parched fields."
- **Steps:**
  1. SMAP satellite (free, NASA) for soil moisture, ground-station-validated where possible.
  2. Optional: NDVI from Sentinel-2 as a vegetation-stress proxy.
  3. New table + tool `get_soil_moisture(gov_id)`.
- **Effort:** Medium — Google Earth Engine makes the satellite pull cheap.

### 2.9 Sub-governorate granularity
- [ ] **Status:** NOT DONE — entire system is governorate-level.
- **Problem:** Basra's headline WQI masks 6+ districts with very different conditions.
- **Steps:**
  1. Add `data/districts.json` keyed by district id, with parent gov, population, water sources.
  2. Migrate water_balance + risk_calculator to operate at district level, aggregate up.
  3. Update mobile screens to support drill-down (post-Phase-6).
- **Effort:** High — touches schema, physics, ML, and UI. Defer until after the live-data items.

### 2.10 Border inflow truth
- [ ] **Status:** PARTIAL — Turkey/Iran releases are scenario knobs (`turkey_reduction`, `iran_reduction`), not measured.
- **Problem:** Scenarios are useful, but the "current" state always assumes 0% reduction.
- **Steps:**
  1. Compare modeled vs satellite-derived inflows at Ilisu (Tigris) and Birecik (Euphrates). Sentinel-3 radar altimetry over reservoirs.
  2. Add `border_inflow_daily(border_point, river_id, date, m3s, source)`.
  3. Wire into the baseline as today's truth (separate from the user-controlled scenario % reduction).
- **Effort:** Medium-High (mostly a remote-sensing pipeline).

---

## 3. Software gaps (fixable in-repo, no new data needed)

These you can do with the team you have today.

### 3.1 Synthetic training data is misleading — *resolved in v2*
- [x] **Status:** ADDRESSED in v2 of the ML pipeline ([ml/train_classification.py](../ml/train_classification.py), [ml/train_regression.py](../ml/train_regression.py), [ml/scenario_generator.py](../ml/scenario_generator.py)).
- **What changed:**
  - Labels are derived from a composite `criticality_score` produced by [services/water_balance.py:simulate_scenario](../services/water_balance.py) — **not** from `classify_risk()`. `classify_risk()` is retained only as a side-by-side baseline accuracy column in the holdout report.
  - Holdout evaluation is per-archetype (`normal`, `extreme_drought`, `upstream_shock`, `low_dam_storage`, `southern_salinity`, `combined_crisis`, `boundary`) **plus** five operator-defined stress groups (unseen combined crisis, extreme low-rain + high demand, sudden upstream shock, high salinity + low flow, high demand + low dam fill).
  - Each report now carries balanced accuracy, weighted F1, macro F1, per-class precision/recall, class distribution, confusion matrix, and calibration error (ECE) before and after isotonic calibration. Regressors carry split-conformal 80%/90% prediction intervals.
  - Every prediction response includes a `model_metadata` block with `validated_on_real_world_data: false`, `validation_method: scenario_holdout`, and `scenario_scope: synthetic_digital_twin`.
- **Dashboard wording rule:** any UI surface that previously showed a single "real-world accuracy" or "99.5% accurate" claim must now display **synthetic digital-twin validation accuracy** with the scenario-holdout breakdown, and must not assert real-world predictive accuracy.
- **Still outstanding (longer term):** ingest 30 years of monthly FAO Tigris/Euphrates flow + historical drought records + ICARDA reports to enable a real time-series label set. Until then, the v2 metrics describe in-twin performance only.

### 3.2 Risk classifier has no horizon
- [ ] **Status:** PARTIAL — `predict_days_to_critical` returns `gov.days_to_risk_estimated`, which comes from the closed-form heuristic in [services/risk_calculator.py:44](../services/risk_calculator.py#L44).
- **Problem:** Calling it a "prediction" implies a model exists.
- **Steps:**
  1. AI orchestrator now (Phase 5+) correctly carries the `interpretation_note` ("heuristic baseline, not a precise countdown") in `meta.data_quality_notes` — keep that.
  2. Long term: once you have 3.1 Option C (real time series), replace with a survival or regression model on observed time-to-critical.
- **Effort:** Tied to 3.1 Option C.

### 3.3 Anomaly detector has no baseline drift
- [ ] **Status:** STATIC — the IsolationForest was trained once and never refreshed.
- **Problem:** As the climate baseline shifts, what counts as "anomalous" changes too.
- **Steps:**
  1. Add a daily/weekly scheduled retrain job (use APScheduler or a cron + python script).
  2. Train on a rolling 365-day window of governorate states.
  3. Version the model file so you can compare today's anomalies against last month's.
- **Effort:** Small — extend `ml/train_anomaly.py`, add scheduler config.

### 3.4 No cross-source validation
- [ ] **Status:** NOT DONE.
- **Problem:** If `governorates.json` deficit_pct says 23.5% and the simulation under the same params says 27%, nothing reconciles them. Users could see contradictory numbers across different screens.
- **Steps:**
  1. New service `services/data_validator.py` with `validate_consistency()` that takes a gov_id and a simulation result, returns a list of fields where stored vs computed differ by > 5%.
  2. Run nightly. Write findings to `data_validation_alerts(date, gov_id, field, stored, computed, delta_pct)`.
  3. Expose admin endpoint `GET /api/admin/data-validation` (auth-protected).
- **Effort:** Small — well-scoped.

### 3.5 No data freshness signal
- [ ] **Status:** NOT DONE — governorate / dam / river JSON files have no per-field `last_updated`.
- **Problem:** Users can't tell if a number was sourced in 2024 or 2026.
- **Steps:**
  1. Add `_meta` block per record:
     ```json
     "_meta": {
       "estimated_demand_mcm_year": {"updated": "2024-08-15", "source": "FAO AQUASTAT 2024"},
       "fill_percentage_estimated":   {"updated": "2026-04-01", "source": "MoWR press release"}
     }
     ```
  2. Update tools to return the `_meta` info per field.
  3. Update AI system prompt to surface freshness when the user asks for "current" numbers older than 90 days.
- **Effort:** Small — schema extension + tool wiring.
- **Recommended first task.** Biggest credibility win for least work.

### 3.6 No uncertainty bands on simulation
- [ ] **Status:** NOT DONE — simulation returns point estimates.
- **Problem:** Reports like "Basra deficit: 27%" sound exact; reality has noise.
- **Steps:**
  1. In `_run_simulation`, optionally run the same scenario with ±10% on key inputs (rainfall, dam fill, demand) — 5-10 Monte Carlo draws.
  2. Return `{value, p10, p50, p90}` triples for the top metrics.
  3. Add a `confidence_band` field in the consequence summary.
- **Effort:** Small-Medium — physics engine extension, cache results.

### 3.7 Sector-demand percentages are static
- [ ] **Status:** PARTIAL — each governorate has `sector_demand_percent` (agriculture/drinking/industry), but the simulation never adjusts the split under deficit.
- **Problem:** In a real water crisis, agriculture is cut first to protect drinking water. The current sim doesn't reflect that.
- **Steps:**
  1. Add a triage function in `water_balance.py`: when `deficit > 0`, allocate the available supply in priority order (drinking > industry > agriculture).
  2. Return adjusted `sector_demand_percent` per governorate in the sim result.
  3. Recommendation engine can then say "agricultural cut implied: 25% in Basra."
- **Effort:** Small.

### 3.8 Marshes have no dynamics
- [ ] **Status:** PARTIAL — 3 marsh records exist with descriptive `current_role` text.
- **Problem:** Marsh extent is the iconic Iraq water indicator; the system doesn't model it.
- **Steps:**
  1. Link marsh area to upstream flow + dam releases: `marsh_area = f(tigris_downstream_flow, hammar_release, season)`.
  2. Ground-truth monthly with Sentinel-1 SAR (free, weekly cadence, cuts through clouds).
  3. New tool `get_marsh_extent(marsh_id, date)`.
- **Effort:** Medium.

### 3.9 No drought index
- [ ] **Status:** NOT DONE.
- **Problem:** Can't say "this is a 1-in-30-year drought."
- **Steps:**
  1. Compute SPI (Standardized Precipitation Index) on a rolling window from the rainfall data the platform already pulls via WeatherAPI.
  2. Need historical baseline — start by ingesting NOAA / ERA5 monthly Iraq rainfall (free, public).
  3. New tool `get_drought_index(governorate_name, window_days=90)` returning SPI value + severity label.
- **Effort:** Small (with ERA5) — pure software, free data.

### 3.10 Recommendations are hard-coded templates
- [ ] **Status:** PARTIAL — `generate_recommendations()` in [services/recommendation.py](../services/recommendation.py) just picks top-3 danger govs and emits Arabic strings like "reduce agricultural consumption by N% in {gov}".
- **Problem:** Not actual optimization; just rule-based suggestions. AI now correctly hedges them, but the API still returns them as strings without that framing.
- **Steps:**
  1. Add a `recommendation_type` field per recommendation: `triage` | `policy` | `infrastructure` | `diplomatic`.
  2. Long term: replace with a constraint-satisfaction optimizer (`pulp` or `scipy.optimize.linprog`) that takes supply/demand by sector and emits a Pareto-optimal allocation.
- **Effort:** Small to add the type field. Large to add an actual optimizer.

---

## 4. Trust / UX risks (system says X with too much confidence)

### 4.1 Confidence number on the risk classifier
- [ ] **Status:** EXISTS — `predictGovernorateRisk` returns `confidence: 0.99` because the synthetic-trained model is over-fitted.
- **Steps:**
  1. Cap displayed confidence at 0.85 when the prediction reflects rule-based labeling (which it always does today).
  2. Add an internal `methodology` field: `rule_based` | `model_based`. The mobile chip changes from "ML confidence" to "rule-based score" accordingly.
- **Effort:** Trivial.

### 4.2 "Days to critical" sounds like a model
- [ ] **Status:** AI now correctly hedges; raw API doesn't.
- **Steps:**
  1. Rename internal field from `days_to_risk_estimated` to `days_to_risk_heuristic` so any direct API consumer can't miss it.
  2. Add `methodology` to `predict_days_to_critical` tool output.
- **Effort:** Trivial.

### 4.3 Recommendations look authoritative
- [ ] **Status:** AI orchestrator hedges; raw API doesn't.
- **Steps:**
  1. Wrap each recommendation in `{text, type, confidence, source: "rule_based_template"}`.
  2. Update mobile UI to show the badge.
- **Effort:** Trivial.

### 4.4 Dam fill confidence
- [ ] **Status:** `data_quality.current_storage = estimated` exists per-dam but isn't surfaced in `getDamStatus` tool response.
- **Steps:** see 3.5 (data freshness signal). Same fix.
- **Effort:** Trivial once 3.5 is done.

---

## 5. Priority roadmap

Items ordered by ROI (impact / effort). Pick the next phase from the top.

### Phase 8 — software-only credibility (1-2 weeks)
- [ ] 3.5  Data freshness signal (`_meta` per field + AI surface)  ← **start here**
- [ ] 4.1  Cap confidence on rule-based risk
- [ ] 4.2  Rename "days_to_risk" → "days_to_risk_heuristic" in API
- [ ] 4.3  Tag recommendations with `type` + `source`
- [ ] 3.1  Decide: drop / re-frame / replace ML risk model
- [ ] 3.4  Cross-source validation service + admin endpoint
- [ ] 3.7  Sector-demand triage under deficit
- [ ] 3.6  Uncertainty bands on simulation (Monte Carlo)

### Phase 9 — free data feeds (2-4 weeks)
- [ ] 3.9  SPI drought index from ERA5 + live WeatherAPI
- [ ] 3.3  Anomaly detector rolling retrain
- [ ] 2.10 Sentinel-3 altimetry for border inflows
- [ ] 3.8  Sentinel-1 SAR for marsh extent
- [ ] 2.8  SMAP soil moisture per governorate

### Phase 10 — partnerships + sensors (months)
- [ ] 2.1  MoWR daily dam-storage bulletin ingest
- [ ] 2.2  USGS / MoWR live river-flow ingest
- [ ] 2.7  Drinking-water priority schema + tool
- [ ] 2.4  Real water-quality readings (MoWR labs or Sentinel-2)
- [ ] 2.5  Groundwater modeling (IGS wells + GRACE)
- [ ] 2.3  Salinity sensor pilot (Basra/Dhi Qar/Maysan)  ← **biggest user-visible upgrade**

### Phase 11 — operational depth (months)
- [ ] 2.6  Real-time consumption via utility partnerships
- [ ] 2.9  Sub-governorate (district-level) granularity
- [ ] 3.10 Replace recommendations with constraint optimizer
- [ ] 3.1  Option C — train risk model on real historical data

---

## 6. Notes for the next maintainer

- The data files in [data/](../data/) carry a `data_quality` field per record. **Read it before believing any number.** The system has been careful to mark `estimated` vs `real` everywhere except the user-facing API response — that's the leak point fixed in 3.5.
- The simulation engine ([services/water_balance.py](../services/water_balance.py)) is intentionally a relative-impact tool, not an absolute predictor. Don't add forecast capabilities to it; build forecasting in a separate ML module.
- The AI orchestrator (Phase 3) now correctly distinguishes the source categories (`platform_data`, `prediction`, `simulation`, `expert_knowledge`, `geography`, `weather`) and hedges accordingly. New tools should declare a category in [services/ai/registry/tools.py](../services/ai/registry/tools.py) so the orchestrator can categorize them.
- The training-data CSV ([nahrain_ml_training_data.csv](../ml/data/nahrain_ml_training_data.csv)) has no generator script in the repo. Either commit the generator, or replace the file as part of 3.1 Option C.

---

## 7. Specific files this audit touched

For your reference when starting any item above:

| Concern | File |
|---|---|
| Physics engine | [services/water_balance.py](../services/water_balance.py) |
| Risk rules | [services/risk_calculator.py](../services/risk_calculator.py) |
| Consequences | [services/consequences.py](../services/consequences.py) |
| Recommendations | [services/recommendation.py](../services/recommendation.py) |
| Anomaly model | [services/anomaly_detector.py](../services/anomaly_detector.py), [ml/train_anomaly.py](../ml/train_anomaly.py) |
| Risk model | [services/ml_predictor.py](../services/ml_predictor.py), [ml/train_classification.py](../ml/train_classification.py) |
| Flow model | [ml/train_prophet.py](../ml/train_prophet.py) |
| Data: governorates | [data/governorates.json](../data/governorates.json) |
| Data: dams | [data/dams.json](../data/dams.json) |
| Data: rivers | [data/rivers.json](../data/rivers.json) |
| Data: lakes/marshes | [data/lakes_and_marshes.json](../data/lakes_and_marshes.json) |
| External-dep model | [data/water_sources.json](../data/water_sources.json) |
| AI tool registry | [services/ai/registry/tools.py](../services/ai/registry/tools.py) |
| AI geography ref | [config/ai/geography.json](../config/ai/geography.json) |
