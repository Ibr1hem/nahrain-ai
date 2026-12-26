# Nahrain AI — Backend

FastAPI backend + ML brain for the Nahrain AI Digital Twin water management system for Iraq.
The React Native UI lives in [`../mobile/`](../mobile/) and consumes this API.

## Quick start

```bash
cd nahrain-backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Train everything in one go:
python -m ml.train_all

# Or run the steps one by one.
# Each step writes into ml/trained_models/ and merges into metrics.json.
python -m ml.dataset                  # 20k synthetic scenarios + 12 holdout groups
python -m ml.train_regression         # 5 XGBoost regressors + split-conformal PIs
python -m ml.train_classification     # XGBoost classifier + isotonic calibrator
python -m ml.train_demand             # demand 30d/90d + pressure tier
python -m ml.train_quality            # WQI + salinity-risk tier
python -m ml.train_drought            # drought_index + drought_level
python -m ml.train_recommendations    # action ranker (200k re-simulations)
python -m ml.train_clustering         # KMeans (k=6) risk profiles
python -m ml.train_anomaly_v2         # IsolationForest + LOF combiner
python -m ml.evaluate_holdouts        # holdout report (writes JSON)
python -m ml.leakage_audit            # per-target leakage audit (writes JSON)
python -m ml.model_cards              # generate 13 model cards
# Legacy v1 still loaded by `/api/predict/anomalies` & Prophet endpoints:
python -m ml.train_prophet
python -m ml.train_anomaly

# Run server
uvicorn main:app --reload
```

Open `http://localhost:8000/docs` for the Swagger UI.

## Layout

```
nahrain-backend/
├── main.py                 # FastAPI app entry
├── config.py               # constants & env
├── data/                   # bundled JSON datasets
├── models/                 # Pydantic schemas
├── routers/                # REST + WebSocket route handlers
├── services/               # data loader, water balance, ML predictor, recommendations
├── ml/                     # training scripts + saved artifacts
│   ├── scenario_generator.py       # 17-field synthetic scenarios, 7 archetypes + 5 stress
│   ├── pipeline.py / targets.py    # feature engineering + per-model targets
│   ├── actions.py                  # mitigation-action catalog (recommender)
│   ├── dataset.py / eval_utils.py  # train/holdout build + shared metrics
│   ├── train_*.py                  # one trainer per model
│   ├── leakage_audit.py / model_cards.py
│   ├── data/               # generated scenarios_*.csv + legacy CSV (v1 anomaly only)
│   └── trained_models/     # *.pkl + metrics.json + holdout_report.json
│                           # + leakage_audit.json + model_cards/
├── utils/                  # caching, validators
└── tests/                  # pytest suite
```

## Endpoints (summary)

| Path | What it returns |
|---|---|
| `GET /` | Meta + model load status |
| `GET /api/health` | Health check |
| `GET /api/dams` | All 11 dams |
| `GET /api/dams/{id}` | One dam |
| `GET /api/dams/by-river/{river_id}` | Dams on a river |
| `GET /api/dams/by-governorate/{gov_id}` | Dams in a governorate |
| `GET /api/rivers` | All rivers + tributaries |
| `GET /api/rivers/{id}/flow` | Live flow figures |
| `GET /api/governorates` | All 18 governorates |
| `GET /api/governorates/{id}/risk` | Current risk for one governorate |
| `GET /api/governorates/{id}/dependencies` | Upstream dams + rivers |
| `GET /api/lakes` | Lakes (Tharthar, Habbaniyah, Razzaza) |
| `GET /api/marshes` | UNESCO marshes |
| `GET /api/water-sources/dependencies` | External (Turkey/Iran/Syria) split |
| `GET /api/stats/dashboard` | KPIs + top risks |
| `GET /api/stats/alerts` | Active alerts |
| `GET /api/stats/by-region` | Aggregated by upstream/midstream/downstream/delta |
| `GET /api/predict/risk/{gov_id}` | XGBoost risk classification (v2: calibrated probs + conformal PIs + model metadata) |
| `GET /api/predict/risk/all` | Risk for all governorates |
| `GET /api/predict/flow/{river_id}?days=30` | Prophet forecast |
| `GET /api/predict/days-to-risk/{gov_id}` | Days-to-danger |
| `GET /api/predict/anomalies` | Isolation-forest anomalies (v1, country-wide sweep) |
| **v2 secondary models — synthetic digital-twin only:** | |
| `GET /api/predict/demand/{gov_id}` | 30d/90d demand + pressure tier |
| `GET /api/predict/quality/{gov_id}` | WQI 30d + stress index + salinity tier |
| `GET /api/predict/drought/{gov_id}` | drought_index + drought_level (+ physics signals) |
| `GET /api/predict/recommendations/{gov_id}?top_k=N` | ranked mitigation actions by criticality reduction |
| `GET /api/predict/cluster/{gov_id}` | auto-discovered risk-profile cluster |
| `GET /api/predict/anomaly-v2/{gov_id}` | IsolationForest + LOF union; per-feature contribution |
| `WS /ws/simulate` | Live what-if simulation |

Every v2 response includes a `model_metadata` block with
`validated_on_real_world_data: false`, `ground_truth_source`,
`training_data_type`, and the model name/version. Cards for every model are
served as JSON under [ml/trained_models/model_cards/](ml/trained_models/model_cards/).

## WebSocket simulation

Connect to `ws://localhost:8000/ws/simulate`, then send:

```json
{
  "type": "update",
  "params": {
    "turkey_reduction": 30,
    "iran_reduction": 15,
    "rainfall_change": -25,
    "demand_change": 10,
    "quality_change": -5,
    "dam_fill_initial": 65,
    "season": 3
  }
}
```

Or load a preset:

```json
{ "type": "load_scenario", "scenario_id": "drought_2025" }
```

Available presets: `normal_year`, `drought_2025`, `iran_cuts_diyala`.

Response is a `simulation_result` event with per-governorate, per-river, and per-dam
state plus a `recommendations` array. Target latency < 500 ms.

## Data quality

Every payload that contains measurements carries a `data_quality` field tagged as
`real` (sourced from FAO / ESCWA / USGS / 2026 ministerial statements),
`estimated` (derived from real inputs), or `simulated` (from the physics engine).

## Tests

```bash
pytest -q
```

ML tests automatically skip if the corresponding `.pkl` artifacts are missing.

## Configuration

Copy `.env.example` → `.env` and adjust:

```env
HOST=0.0.0.0
PORT=8000
CORS_ORIGINS=*
LOG_LEVEL=info
```

In production set `CORS_ORIGINS` to the mobile app's specific origin(s).
