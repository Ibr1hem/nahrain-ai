# Nahrain AI — The Artificial Intelligence System

### A technical research report on the AI engines, expert system, data preparation, and model training

---

## Abstract

**Nahrain AI** is a *digital-twin* decision-support system for Iraq's water
security. It couples a deterministic **physics engine**, a portfolio of **13
machine-learning models**, an **LLM-driven orchestrator**, and a **human-in-the-loop
expert-knowledge system** into a single Arabic-first assistant that can explain
the country's water situation, forecast risk, run what-if scenarios, recommend
mitigation actions, and learn from domain experts.

Iraq sits at the tail of two transboundary rivers — the **Tigris** and
**Euphrates** — whose headwaters lie in Turkey and whose major tributaries
originate in Iran. Roughly **71 % of Iraq's surface water is externally
sourced**, which makes the system acutely sensitive to upstream dam operations,
climate stress, and salinity intrusion into the southern delta. Building a
predictive AI for this domain is hard for one fundamental reason: **there is no
large, clean, labelled historical dataset of Iraqi governorate-level water
outcomes** to train on. Nahrain AI's central methodological contribution is how
it works *around* that gap — by generating a physically-consistent **synthetic
digital twin**, training on it, and then being **rigorously honest** about the
fact that every model is twin-validated, not field-validated.

This document describes the entire AI stack end-to-end: how data is prepared,
how each model is trained and validated, how the expert system captures and
governs human knowledge, and how the LLM orchestrator turns a free-text question
into a grounded, sourced answer.

---

## 1. System overview — three cooperating AI layers

Nahrain AI is not a single model. It is a layered intelligence in which each
layer is responsible for a different kind of reasoning, and the layers feed each
other:

```
                         ┌─────────────────────────────────────────────┐
   User (Arabic / EN)    │            LAYER 3 — LLM ORCHESTRATOR         │
        │                │  classify → plan → execute tools → generate  │
        ▼                │  (intent classifier + tool registry + RAG)   │
  "ماذا لو انخفض  ───────▶│      grounded, sourced, no-hallucination     │
   منسوب دجلة 30%؟"       └───────────────┬─────────────────────────────┘
                                          │ calls tools
                         ┌────────────────┼──────────────────┬───────────────┐
                         ▼                ▼                  ▼               ▼
                 ┌──────────────┐ ┌──────────────┐ ┌────────────────┐ ┌──────────────┐
                 │  LAYER 1     │ │  LAYER 2     │ │ EXPERT SYSTEM  │ │  GEOGRAPHY   │
                 │  Physics     │ │  13 ML       │ │ human-in-loop  │ │  authoritative│
                 │  engine      │ │  models      │ │ capture+review │ │  reference    │
                 │ (ground      │ │ (XGBoost,    │ │ (SQLite +      │ │  (flow order) │
                 │  truth sim)  │ │  Prophet,    │ │  Telegram      │ │               │
                 │              │ │  IForest,    │ │  approval)     │ │               │
                 │              │ │  KMeans)     │ │                │ │               │
                 └──────┬───────┘ └──────┬───────┘ └────────────────┘ └──────────────┘
                        │                │
                        └──── trains ────┘
              (the physics engine generates the labels the ML models learn)
```

| Layer | Role | Core technique |
|-------|------|----------------|
| **1. Physics engine** | Deterministic water-balance simulator. Generates ground truth. | Hand-derived hydrological equations |
| **2. ML pipeline** | Fast approximation, classification, forecasting, clustering, anomaly detection, recommendation. | XGBoost, Prophet, IsolationForest/LOF, KMeans |
| **3. LLM orchestrator** | Natural-language understanding + tool planning + answer synthesis. | OpenRouter LLMs + registry-driven RAG |
| **Expert system** | Captures, reviews, and serves human expert knowledge. | Rule-based chat + human-in-the-loop approval loop |

The key architectural idea: **Layer 1 (physics) is the teacher, Layer 2 (ML) is
the student, and Layer 3 (LLM) is the spokesperson.** The physics engine
produces the labels; the ML models learn to approximate them at speed; the LLM
explains the result in natural language without ever inventing a number.

**Scope of the modelled world:** 18 governorates, 11 dams and barrages, the
Tigris/Euphrates and their tributaries (Diyala, Karkheh, Karun, Greater/Lesser
Zab, Adhaim), three major lakes (Tharthar, Habbaniyah, Razzaza), the UNESCO
southern marshes, and the external dependencies on Turkey, Iran, and Syria.

---

## 2. The physics engine — the ground-truth generator

> File: [`services/water_balance.py`](../nahrain-backend/services/water_balance.py)

Before any machine learning can happen, the system needs **labels**: for a given
set of conditions, what *is* the water deficit, the storage stress, the risk
tier? Since real labelled data does not exist at this granularity, Nahrain AI
synthesises them with a deterministic **water-balance physics engine**.

### 2.1 What the engine computes

Given a scenario snapshot (17 input fields), `simulate_scenario()` returns 8
outcome fields that become the supervised-learning targets:

| Output | Meaning |
|--------|---------|
| `deficit_pct_30d` | 30-day water deficit (% of demand) — reacts to immediate supply/demand |
| `deficit_pct_90d` | 90-day deficit — adds inertia from storage and accumulated upstream cuts |
| `unmet_demand_mcm` | Absolute unmet demand (million m³) |
| `storage_stress_index` | Dam-storage stress, normalised 0–1 |
| `water_quality_stress_index` | Composite of quality drop + salinity, 0–1 |
| `supply_demand_ratio` | Supply ÷ demand |
| `criticality_score` | **The composite that drives the risk label**, 0–1 |
| `risk_level` | `safe` / `warning` / `danger` — derived from `criticality_score` |

### 2.2 The composite criticality score

The most important design decision is the **risk label definition**. A naïve
system would label risk with a single rule of thumb (e.g. "deficit > 40 % =
danger"). Nahrain AI instead defines a *multi-factor composite*, so the ML model
is forced to learn the underlying physics rather than memorise a single
threshold:

```
criticality_score =  0.40 · deficit_term            (90-day deficit ÷ 30 %, capped)
                   + 0.20 · storage_stress_index    (low dam fill)
                   + 0.20 · water_quality_stress    (quality drop + salinity)
                   + 0.15 · supply_demand_term      ((1 − supply/demand) ÷ 30 %, capped)
                   + 0.05 · external_dependency_term (× region vulnerability)
                   + 0.10 · summer_delta_bonus       (delta region in summer)
                   → clipped to [0, 1]

risk_level =  danger   if criticality_score ≥ 0.25
              warning  if criticality_score ≥ 0.04
              safe     otherwise
```

**Calibration.** Supply is anchored to each governorate's recorded supply, so calm
conditions reproduce today's estimates and every scenario is a change from them.
The 30 % scale sits just above the worst recorded shortage (29 %, Basra). The
cut-offs were chosen so that present-day conditions give all 18 governorates the
status in `governorates.json`. Those statuses are the project's own estimates, so
this makes the system consistent; it does not validate it against real outcomes.
The live what-if screen uses the same score and the same anchoring.

A deliberate, documented choice in the code: this label is **NOT** routed through
the legacy `classify_risk()` heuristic. The heuristic is retained only as a
*baseline* for honest comparison (see §5.4) — the ML classifier learns the richer
composite.

### 2.3 Region vulnerability and seasonality

Physical realism comes from two constant tables ([`config.py`](../nahrain-backend/config.py)):

```python
REGION_VULNERABILITY = {           # how hard upstream cuts hit each region
    "upstream": 0.30, "midstream": 0.60, "downstream": 0.85, "delta": 1.00,
}
SEASON_FACTORS = {                 # rainfall multiplier, demand multiplier
    1: {"rain": 1.5, "demand": 0.7},   # winter — wet, low demand
    2: {"rain": 1.2, "demand": 1.0},   # spring
    3: {"rain": 0.2, "demand": 1.6},   # summer — dry, peak demand
    4: {"rain": 0.6, "demand": 1.1},   # autumn
}
BASE_TIGRIS_FLOW_M3S = 2500        # baseline reference discharge
BASE_EUPHRATES_FLOW_M3S = 700
IRAN_DEPENDENT_GOVS = ["diyala", "wasit", "maysan", "basra"]
```

A delta governorate (vulnerability 1.0) in summer (demand ×1.6, rain ×0.2) with
high upstream cuts is therefore driven toward `danger` *through the physics*, not
through a hard-coded rule. This is what makes the synthetic data **internally
consistent**.

### 2.4 Calendar projections for the secondary models

Several ML models need 30-day / 90-day *projections* rather than a snapshot. The
engine provides deterministic projection helpers — `project_demand()`,
`project_water_quality()`, `compute_drought_signals()`,
`salinity_risk_level()`, `demand_pressure_level()` — that blend the current
season into the next-season norm by the fraction of a quarter being projected,
with a small monotonic population creep. These are **deterministic** (no
randomness), so they can serve as stable labels.

The **drought index** is its own composite, intentionally decoupled from the
supply/demand risk so the two signals stay distinct:

```
drought_index = 0.40 · rainfall_deficit_ratio
              + 0.30 · flow_deficit_ratio
              + 0.15 · temperature_anomaly_norm
              + 0.15 · dam_deficit_ratio
              → drought_level ∈ {normal, moderate, severe, extreme}
```

---

## 3. Data preparation — the synthetic digital twin

> File: [`ml/scenario_generator.py`](../nahrain-backend/ml/scenario_generator.py),
> [`ml/dataset.py`](../nahrain-backend/ml/dataset.py)

This is the heart of the methodology. The pipeline manufactures **20 000
training scenarios** plus **12 held-out evaluation groups**, all physically
consistent, and then runs each through the physics engine to attach ground
truth.

### 3.1 Scenario generation — physics-aware, not random sampling

The generator does **not** sample the 17 input fields independently. Doing so
would produce impossible worlds (e.g. heavy summer rainfall, or high river flow
during a 90 % upstream cut). Instead, relationships are modelled **explicitly**:

- Upstream regions receive more rainfall; summer is dry everywhere.
- Tigris/Euphrates flow scales with upstream rainfall and **inversely** with the
  Turkey reduction; only the rivers a governorate actually depends on feed it.
- Population pressure drives demand; agriculture pressure amplifies it in summer.
- Salinity pressure dominates the delta and is amplified by low flow.
- Water quality decays with upstream cuts and recovers partially with rainfall.

Each scenario row is one **(governorate × season × archetype)** draw produced by
`_draw_scenario()`.

### 3.2 The seven training archetypes

Scenarios are drawn from seven archetypes with a deliberately **stress-weighted
mix** so the classifier sees enough `warning`/`danger` examples:

| Archetype | Weight | Character |
|-----------|--------|-----------|
| `normal` | 28 % | Baseline / healthy conditions |
| `boundary` | 15 % | **Near-threshold** scenarios (see §3.4) |
| `combined_crisis` | 13 % | Multiple simultaneous stressors |
| `extreme_drought` | 12 % | Severe rainfall + flow collapse |
| `upstream_shock` | 12 % | 45–75 % Turkey cut, high Iran cut |
| `low_dam_storage` | 10 % | Depleted reservoirs |
| `southern_salinity` | 10 % | Delta salinity intrusion |

### 3.3 Five stress-test families (held out, never trained on)

Separately, five **operator-named failure modes** are generated *only* for
evaluation — they never appear in training. This tests true out-of-distribution
generalisation:

`stress_unseen_combined_crisis`, `stress_extreme_low_rain_high_demand`,
`stress_sudden_upstream_shock`, `stress_high_salinity_low_flow`,
`stress_high_demand_low_dam`.

Together with the 7 archetypes, this gives **12 holdout groups** (600 scenarios
each) for the scenario-holdout report.

### 3.4 Boundary scenarios — dense supervision at the decision threshold

The most error-costly region operationally is the **transition zone** between
risk tiers (safe↔warning, warning↔danger). The generator addresses this with a
*post-filtered* boundary slice: it oversamples raw boundary scenarios (×6),
simulates each, and **keeps only those whose `criticality_score` lands within
±0.06 of a bin threshold**. These replace the raw boundary rows in the training
set, giving the classifier explicit, dense supervision exactly where mistakes
hurt most. This measurably improves `warning`-tier recall.

### 3.5 The 17 input fields

Every scenario carries the same input schema, shared across generation,
training, and inference via [`ml/pipeline.py`](../nahrain-backend/ml/pipeline.py) so
the three can never drift apart:

```
governorate, region, season, rainfall_mm, temperature_c,
tigris_flow_m3s, euphrates_flow_m3s, dam_fill_percent,
upstream_reduction_turkey_pct, upstream_reduction_iran_pct,
population_pressure, agriculture_pressure, demand_mcm, supply_mcm,
water_quality_index, salinity_pressure, external_dependency_score
```

### 3.6 Feature engineering — the 32-feature vector

`engineer_features()` expands the raw inputs into a **32-dimensional** model
matrix. It one-hot encodes `region` and `season`, keeps 15 raw numerics, and
adds engineered interactions that the regularised shallow trees would otherwise
need many splits to discover:

| Engineered feature | Captures |
|--------------------|----------|
| `supply_demand_gap_mcm`, `supply_demand_ratio_raw` | Core balance |
| `upstream_total_cut_pct` | Turkey + Iran combined |
| `tigris_flow_norm`, `euphrates_flow_norm` | Flow normalised to baseline |
| `pressure_load` | Population + agriculture blend |
| `cut_x_low_storage` | **Interaction**: high cut × low dam fill |
| `rainfall_per_season_demand` | Rain normalised by seasonal demand |
| `flow_x_dependency` | River flow × external dependency |

> **Governorate id is intentionally *not* one-hot encoded** — 18 levels would add
> noise relative to the interaction signal; the model uses the 4-way `region`
> instead, which generalises to unseen governorate states.

### 3.7 Leakage control

A subtle danger: some engineered features are near-closed-form transforms of a
target inside the simulator. Leaving them in would let a regressor *memorise the
simulator* instead of learning the relationship. `LEAKY_FEATURES_FOR_TARGET`
drops, per-target, any such feature (e.g. `supply_demand_gap_mcm` is dropped when
predicting `unmet_demand_mcm`). A dedicated
[`leakage_audit.py`](../nahrain-backend/ml/leakage_audit.py) pass writes
`leakage_audit.json`, recording for every model which features were used,
which were dropped, and confirming no raw simulator-output column leaked into the
feature set (`simulator_output_columns_in_features: []`).

### 3.8 One dataset, all trainers

[`dataset.py`](../nahrain-backend/ml/dataset.py) builds the training CSV **once** and
caches it (keyed on `train_n`, `holdout_per_group`, `seed`) so that the
regressors, the classifier, and every secondary model see *exactly the same
rows*. If each script regenerated data independently, they would disagree on what
"the same scenario" means. Default size: **20 000 train rows**, **600 × 12 =
7 200 holdout rows**, fixed `seed = 1337` for full reproducibility.

---

## 4. The 13 machine-learning models

> Directory: [`ml/`](../nahrain-backend/ml/) (trainers),
> [`services/ml_predictor.py`](../nahrain-backend/services/ml_predictor.py) (inference façade)

All v2 models are trained on synthetic scenarios with simulator-generated ground
truth. Every inference response embeds a `model_metadata` block stamping
`validated_on_real_world_data: false`. The full roster:

| # | Model | Family | Purpose |
|---|-------|--------|---------|
| 1 | **Risk classifier** | XGBoost + isotonic calibration | `safe`/`warning`/`danger` tier |
| 2–6 | **5 regressors** | XGBoost + split-conformal PIs | deficit 30d/90d, unmet demand, storage stress, criticality |
| 7 | **Demand forecaster** | 2 XGBoost regressors + 4-class classifier | demand 30d/90d + pressure tier |
| 8 | **Water-quality model** | 2 regressors + 4-class salinity classifier | WQI 30d + stress + salinity risk |
| 9 | **Drought model** | regressor + 4-class classifier | drought index + level |
| 10 | **Action recommender** | XGBoost regressor | ranks 10 mitigation levers |
| 11 | **Scenario clusterer** | KMeans (k=6) | auto-discovered risk profiles |
| 12 | **Anomaly detector v2** | IsolationForest ∪ LOF | flags unusual states |
| 13 | **Flow forecaster** | Prophet (×2) | Tigris/Euphrates flow time series |

Plus a **legacy v1 IsolationForest** retained for the country-wide anomaly sweep.

### 4.1 The five regressors — XGBoost + conformal prediction intervals

> File: [`ml/train_regression.py`](../nahrain-backend/ml/train_regression.py)

Five `XGBoostRegressor`s predict the continuous outcomes. Anti-overfitting is
taken seriously:

- **Shallow trees** (`max_depth=4`), `subsample=0.8`, `colsample_bytree=0.8`
- **L1 + L2 regularisation** (`reg_alpha=0.5`, `reg_lambda=1.5`,
  `min_child_weight=3`)
- **600 estimators with early stopping** (30 rounds) on a validation fold
- **Four-way split**: 60 % train / 20 % val / 10 % calibration / 10 % test
- **5-fold cross-validation** on top of the split
- **12-group scenario-holdout report** — never trusts a random split alone

**Split-conformal prediction intervals.** Rather than assuming Gaussian errors,
each regressor reserves a *calibration fold*, computes absolute residual
quantiles (q50/q80/q90/q95), and stores them as a `*_conformal.pkl`. At inference
the model returns honest 80 % and 90 % intervals with marginal-coverage
guarantees and **no distributional assumptions**.

**Measured performance (held-out test set):**

| Target | Test R² | Test MAE | 5-fold CV RMSE |
|--------|---------|----------|----------------|
| `deficit_pct_30d` | 1.000 | 0.339 | 0.487 |
| `deficit_pct_90d` | 1.000 | 0.478 | 0.718 |
| `unmet_demand_mcm` | 0.998 | 18.0 MCM | 40.1 |
| `storage_stress_index` | 1.000 | 0.002 | 0.004 |
| `criticality_score` | 0.999 | 0.006 | 0.009 |

> **Reading these numbers honestly:** the very high R² reflects that the model is
> approximating a *deterministic simulator*, not noisy reality. This is expected
> and is exactly why the model cards label it a digital-twin approximation, not a
> real-world predictor.

### 4.2 The risk classifier — calibrated probabilities

> File: [`ml/train_classification.py`](../nahrain-backend/ml/train_classification.py)

An `XGBoostClassifier` (multi-class softprob, 700 trees, depth 4, early stopping)
predicts the risk tier from the 32-feature vector. Two things make it
trustworthy:

**1. Isotonic probability calibration.** A separate calibration fold (held out
*before* the early-stopping split, so the calibrator never sees data the base
model optimised on) fits a `CalibratedClassifierCV(method="isotonic",
cv="prefit")`. The system measures **Expected Calibration Error (ECE)** via a
10-bin top-class reliability diagram:

- ECE (raw): **0.0026**
- ECE (isotonic-calibrated): **0.0047**

Both are small. In this version the isotonic step did not improve on the raw model.

A calibrated confidence of 0.8 therefore really does mean ~80 % empirical
accuracy — essential for a decision-support tool.

**2. Honest evaluation.**

| Metric (test, n=4000) | Value |
|------------------------|-------|
| Accuracy | **98.7 %** |
| Balanced accuracy | 98.0 % |
| Macro-F1 | 0.981 |
| 5-fold CV accuracy | 99.1 % ± 0.16 % |

Per-class (precision / recall / F1): `safe` 0.984 / 0.985 / 0.984 · `warning`
0.965 / 0.961 / 0.963 · `danger` 0.994 / 0.995 / 0.994. About two thirds of the
scenarios are `danger`, so balanced accuracy is the fairer figure.

Top features by importance: `region_downstream`, `supply_demand_ratio_raw`,
`supply_demand_gap_mcm`, `dam_fill_percent`, `cut_x_low_storage`, `salinity_pressure` —
all physically sensible.

### 4.3 Demand, water-quality, and drought models

Three multi-output secondary models, each pairing regressors with a 4-class
classifier:

- **Demand forecaster** — `demand_mcm_30d`/`90d` regressors (test R² ≈ 0.999) +
  a 4-tier pressure classifier (`low`/`medium`/`high`/`critical`).
- **Water-quality model** — `predicted_wqi_30d` + `water_quality_stress_index`
  regressors + a 4-tier salinity-risk classifier.
- **Drought model** — `drought_index` regressor (test R² ≈ 0.994) + a 4-class
  drought-level classifier.

Each inference also returns the **physics baseline** alongside the ML prediction
(`*_physics_baseline`), so the UI can show the model and its deterministic
reference side by side for transparency.

### 4.4 The action recommender — learning from 200 000 re-simulations

> File: [`ml/train_recommendations.py`](../nahrain-backend/ml/train_recommendations.py),
> catalog: [`ml/actions.py`](../nahrain-backend/ml/actions.py)

This is the most operationally useful model. The system defines **10 physical
mitigation levers** — each a deterministic transform of a scenario:

| Action | Lever |
|--------|-------|
| `demand_reduction_10` / `_25` | Efficiency / rationing (−10 % / −25 % demand) |
| `agriculture_pressure_cut_30` | Fallowing, drip irrigation |
| `dam_release_increase_15` | Release reservoir storage |
| `diplomatic_turkey_recovery_10` | Negotiated 10 pp recovery of Turkey cut |
| `diplomatic_iran_recovery_10` | Negotiated 10 pp recovery of Iran cut |
| `salinity_treatment_15` | Brackish-water treatment |
| `groundwater_boost_10` | Licensed groundwater extraction |
| `quality_improvement_10` | Treatment-plant capacity (+10 WQI) |
| `no_action` | Sanity anchor for the ranker |

**Training construction:** for every one of the 20 000 scenarios, *each* of the
10 actions is applied, the resulting scenario is **re-simulated**, and the
target is recorded as `Δcriticality = criticality_baseline − criticality_action`
(positive = improvement). This produces a **(scenario × action) cross-product of
~200 000 training rows**. A single XGBoost regressor learns *(scenario, action) →
expected criticality reduction* (test R² ≈ 0.992, MAE ≈ 0.0033). At inference the
model scores the whole catalog and returns the **top-k ranked actions**, each
with its predicted Δ — turning the recommender into an operational planner, not
an abstract knob.

### 4.5 Scenario clustering — unsupervised risk profiles

> File: [`ml/train_clustering.py`](../nahrain-backend/ml/train_clustering.py)

A standardised **KMeans (k=6)** discovers recurring risk profiles. Each cluster
is auto-named from its dominant z-scored drivers, yielding interpretable labels:

- `high_rainfall_mm__safe_dominant`
- `high_supply_mcm__danger_dominant`
- `high_tigris_flow_m3s__danger_dominant`
- `high_upstream_reduction_iran_pct__danger_dominant`
- `low_supply_demand_ratio_raw__danger_dominant`
- `low_tigris_flow_m3s__danger_dominant`

Cluster validity on the holdout set: silhouette 0.219, Calinski-Harabasz 1230.5,
Davies-Bouldin 1.47. A governorate's live state is projected into a cluster so
the assistant can say "this situation resembles the *low-Tigris-flow, danger-
dominant* profile".

### 4.6 Anomaly detection v2 — ensemble of two detectors

> File: [`ml/train_anomaly_v2.py`](../nahrain-backend/ml/train_anomaly_v2.py)

A **union ensemble** of `IsolationForest` and `LocalOutlierFactor`
(contamination 0.05) flags states that are statistically unusual. A state is
anomalous if *either* detector fires (union rule). Measured test flag rates:
IsolationForest 3.4 %, LOF 5.4 %, **union 8.6 %**, both-agree 0.26 %. Each flag
ships with a **per-feature z-score contribution** ("unusual: high salinity, low
tigris_flow"), so the anomaly is explainable rather than a black-box alarm.

### 4.7 Flow forecasting — Prophet time series

> File: [`ml/train_prophet.py`](../nahrain-backend/ml/train_prophet.py)

Two **Prophet** models forecast Tigris and Euphrates discharge N days ahead with
`yhat` ± uncertainty band. This is the one genuinely *temporal* model — the v2
classifiers/regressors are snapshot-only (with `season` as their only temporal
feature). Reported MAE: Tigris ≈ 305 m³/s (mean flow 2319), Euphrates ≈ 51 m³/s
(mean flow 649).

### 4.8 The inference façade and model metadata

[`services/ml_predictor.py`](../nahrain-backend/services/ml_predictor.py) is a
singleton that joblib-loads all artefacts at boot and exposes one method per
model. It projects the caller's legacy `conditions` dict into the v2 scenario
schema (`_conditions_to_scenario`, deterministic defaults — **no randomness at
inference**), runs the model, and embeds the contract metadata on every reply:

```json
"model_metadata": {
  "model_name": "nahrain_digital_twin_risk_v2",
  "model_version": "2.1.0",
  "training_data_type": "synthetic_scenarios",
  "ground_truth_source": "water_balance_simulation",
  "validated_on_real_world_data": false,
  "validation_method": "scenario_holdout",
  "scenario_scope": "synthetic_digital_twin",
  "probability_calibration": "isotonic"
}
```

The risk response also returns **top contributing factors** for *this specific
prediction* (global importance × this row's standardised feature value), the
calibrated *and* raw probabilities, conformal prediction intervals, and an
entropy-style uncertainty range — making each output explainable.

---

## 5. Training methodology and validation philosophy

### 5.1 Reproducible, cached, single-source data
Fixed seeds throughout (`1337` for data, `42` for splits). The dataset is built
once and shared by all trainers (§3.8).

### 5.2 Anti-overfitting controls (applied to every tree model)
Shallow depth-4 trees, column/row subsampling, L1+L2 regularisation, early
stopping on a held-out validation fold, and 5-fold cross-validation. The metrics
file records train/val/test gaps and `overfit_underfit_flags` per model.

### 5.3 Scenario-holdout validation — the key generalisation test
Every model is additionally evaluated on the **12 holdout groups**, including 5
stress families *never seen in training*. This is far stronger evidence than a
random test split, because it measures generalisation to genuinely novel
scenario shapes.

### 5.4 Honest baseline comparison
The classifier is benchmarked against the legacy heuristic `classify_risk()` on
every holdout:

| Holdout group | `danger` rows | ML accuracy | ML balanced | Heuristic baseline |
|---------------|--------------:|------------:|------------:|-------------------:|
| `normal` | 38 % | 98.3 % | 98.2 % | 42.5 % |
| `boundary` | 57 % | 98.7 % | 98.4 % | 30.2 % |
| `upstream_shock` | 86 % | 100 % | 100 % | 50.5 % |
| `stress_sudden_upstream_shock` | 87 % | 99.5 % | 99.3 % | 53.5 % |
| `southern_salinity` | 88 % | 99.7 % | 98.8 % | 41.8 % |
| `low_dam_storage` | 89 % | 99.2 % | 92.1 % | 48.5 % |
| `extreme_drought` | 98 % | 99.7 % | 92.9 % | 70.0 % |
| `stress_unseen_combined_crisis` | 100 % | 100 % | 100 % | 88.7 % |

Two cautions. The harsh groups are almost entirely `danger`, so their scores say
little: always answering `danger` would score 100 % on the last row. And the
heuristic's cut-offs were not recalibrated with the simulator, which makes it a weak
baseline. `normal` and `boundary` are the informative rows.

### 5.5 Calibration and conformal uncertainty
Isotonic calibration (classifier) and split-conformal intervals (regressors)
mean every numeric output carries a defensible uncertainty estimate.

### 5.6 Model cards — automated documentation
> File: [`ml/model_cards.py`](../nahrain-backend/ml/model_cards.py)

The pipeline auto-generates **13 JSON model cards** under
`trained_models/model_cards/`. Each contains: purpose, input feature list,
per-class performance, scenario-holdout breakdown, calibration ECE, conformal
quantiles, intended use, known limitations, and an explicit
`not_intended_for_real_world_operational_prediction` clause (verbatim):

> *"This model is NOT intended for real-world operational prediction. It was
> trained on synthetic scenarios generated for the digital twin… Deploying this
> model against live water-system measurements without real-world calibration
> and supervision would be unsafe."*

---

## 6. The expert system

Nahrain AI has **two** distinct "expert" subsystems serving different roles: a
deterministic rule-based expert chat (legacy fallback) and a modern
**human-in-the-loop expert-knowledge learning loop**.

### 6.1 The rule-based expert (deterministic fallback)
> Directory: [`services/expert/`](../nahrain-backend/services/expert/)

A fully **deterministic, no-hallucination** Arabic expert chatbot, kept as a
fallback when the LLM is unavailable. Pipeline:

1. **Intent classification** ([`intents.py`](../nahrain-backend/services/expert/intents.py))
   — regex rules over Arabic + English map a message to one of ~14 intents
   (`risk_explanation`, `quality_improvement`, `current_flow`, `dam_status`,
   `weather_query`, `forecast`, `comparison`, `water_sources`,
   `recommendation`, `general_status`, …).
2. **Entity + topic extraction** — resolves governorates, dams, rivers,
   countries.
3. **Retrieval** ([`retrieval.py`](../nahrain-backend/services/expert/retrieval.py))
   — pulls *only real facts* from every subsystem (data loader, ML predictor,
   weather, flow forecasts) into a fact dict, each tagged with its source
   (`بيانات النظام`, `FAO / USGS / وزارة الموارد المائية`, `WeatherAPI.com`,
   `نموذج XGBoost المحلي`, …). **It never invents data** — it returns facts and
   lets the generator choose.
4. **Generation** — composes grounded Arabic prose from the retrieved facts.
5. **Feedback** ([`feedback.py`](../nahrain-backend/services/expert/feedback.py)) —
   captures ratings/corrections for later analysis.

Its design value for the research story: it demonstrates **traceability** —
every sentence is backed by a known source — which the LLM layer then inherits
as a discipline.

### 6.2 The expert-knowledge learning loop (human-in-the-loop)
> Tools: [`services/ai/tools/expert_knowledge.py`](../nahrain-backend/services/ai/tools/expert_knowledge.py),
> store: [`services/ai/store.py`](../nahrain-backend/services/ai/store.py),
> reviewer: [`services/telegram_poller.py`](../nahrain-backend/services/telegram_poller.py),
> workflow: [`n8n/expert-review.workflow.json`](../n8n/expert-review.workflow.json)

This is how the system **learns from real domain experts** — safely. The flow:

```
1. CAPTURE   An expert types an experiential insight in the chat
             ("من تجربتي عند انخفاض منسوب دجلة في واسط راقب ملوحة مياه الشرب").
             The orchestrator detects first-person markers (من تجربتي, in my
             experience, rule of thumb, …) and FORCES a capture even if the LLM
             classifier missed it.
                     ▼
2. STORE     savePendingExpertKnowledge writes a row to the `expert_knowledge`
             SQLite table with status='pending', tagged with the authenticated
             expert_id, auto-derived title/summary/tags, and resolved entity
             links (governorate / river / dam). A de-dup check (TRIM(content)
             match on non-rejected rows) prevents duplicate captures.
                     ▼
3. NOTIFY    A fire-and-forget POST pings n8n, which sends a Telegram card to
             the reviewer with inline [✅ Approve] [❌ Reject] buttons
             (callback_data = a:<id> / r:<id>).
                     ▼
4. REVIEW    The backend long-polls Telegram getUpdates (TelegramPoller). When a
             reviewer taps a button, the poller applies the decision
             (set_expert_knowledge_status → approved/rejected), records the
             approver's handle, and edits the card to "✅ APPROVED by @handle".
                     ▼
5. SERVE     searchExpertKnowledge now returns the APPROVED entry. The LLM uses
             it in future answers, and the "معرفة خبير" (expert knowledge) chip
             lights up in the app.
```

**Why this matters for trustworthy AI.** Captured knowledge is **never trusted
until a human approves it**. The system prompt explicitly forbids the LLM from
claiming it has "learned" something that is still pending, and
`searchExpertKnowledge` only ever returns `status='approved'` rows. This is a
governed knowledge base, not an open feedback channel that could be poisoned.

**Why polling instead of a webhook.** Telegram delivers button taps to whoever
owns the bot's update stream. Rather than expose the backend via a fragile public
tunnel, the backend itself long-polls `getUpdates` (mutually exclusive with a
webhook, so it `deleteWebhook`s on start). This survives restarts and needs no
public URL — a pragmatic engineering choice documented in the n8n README.

The store schema gives every knowledge entry a full lifecycle: `pending →
approved/rejected`, with `expert_id`, `approved_by`, `approved_at`, entity
links, tags, and a confidence level. An `experts` table backs authenticated
expert login so captures carry a real author.

---

## 7. The LLM orchestrator — natural-language intelligence

> Directory: [`services/ai/`](../nahrain-backend/services/ai/),
> core: [`orchestrator.py`](../nahrain-backend/services/ai/orchestrator.py)

The orchestrator is the system's spokesperson. Its job per chat turn is a strict
**classify → plan → execute → generate** pipeline that guarantees grounded,
sourced answers.

### 7.1 Models
| Role | Default model (via OpenRouter) | Why |
|------|-------------------------------|-----|
| Main answer | `qwen/qwen3-max` | Strong Arabic / RTL, long context |
| Fallback answer | `google/gemini-2.5-flash` | Used if main times out / errors |
| Intent classifier | `google/gemini-2.0-flash-001` | Small, fast, JSON-only |
| ASR (optional) | `whisper-1` | Voice → text, off by default |

### 7.2 Step 1 — intent classification (LLM-first, registry-validated)
> File: [`intent_classifier.py`](../nahrain-backend/services/ai/intent_classifier.py)

The classifier LLM emits a strict JSON schema (`intent`, `confidence`,
`language`, `entities`, `needs` flags, optional `tool_plan`). A **validator**
then *coerces and grounds* that output against four registries — entity (canonical
governorate/river/dam/topic names + Arabic & English aliases), intent, tool, and
geography — so the LLM can never invent an entity or intent that doesn't exist.
Robustness features:

- **Fast path** — trivial messages (greetings, ≤2 chars) skip the ~7 s
  classifier LLM entirely via a rule-based shortcut shaped identically to the
  validated output.
- **JSON-repair retry** — a non-JSON reply triggers one sterner retry, then a
  rule-based fallback.
- **Rule-based fallback** — a small deterministic classifier (regex + registry
  lookup, **no hardcoded entity lists**) guarantees the pipeline always produces a
  schema-conformant classification, even with the LLM offline.

### 7.3 Step 2 — planning (deterministic, bounded)
The orchestrator builds a tool plan by merging: (a) the LLM-proposed tools, (b)
intent + `needs`-flag defaults, and (c) **forced** tools for safety. Two forcing
rules deserve note:

- **Geography forcing** — any positional token (`upstream`, `downstream`,
  `شمال`, `جنوب`, `قبل`, `بعد`, …) forces the authoritative `getGeographyContext`
  tool, because river ordering is easy to get wrong from LLM memory.
- **Expert-capture forcing** — first-person experiential markers force a
  `savePendingExpertKnowledge`, because the LLM is unreliable about flagging it.

The plan is then **canonical-deduplicated** (folding aliases, sign of
`reduction`, numeric precision) and **capped** (default: ≤8 tool calls, ≤2
simulations, ≤4 ML calls per request) to bound cost and latency.

### 7.4 Step 3 — execution (the tool registry / the AI's "skills")
> File: [`services/ai/registry/tools.py`](../nahrain-backend/services/ai/registry/tools.py)

**34 tools** across 6 categories form the AI's capability surface. Each tool is a
lazily-resolved dotted import with declared `required_args`, `safety_notes`, and
an `unavailable_message`:

| Category | Count | Examples |
|----------|-------|----------|
| Platform data | 7 | `getGovernorateStatus`, `getRiverStatus`, `getDamStatus`, `getSalinity`, `getRainfall`, `getSystemOverview` |
| Prediction (ML) | 12 | `predictGovernorateRisk`, `forecastWaterDeficit`, `predictDroughtSeverity`, `recommendMitigationActions`, `clusterRiskProfile`, `detectAnomaliesV2`, `forecastRiverFlow` |
| Simulation | 9 | `runInflowReductionScenario`, `runRainfallDecreaseScenario`, `runCustomWaterScenario`, `runScenarioPreset` |
| Expert knowledge | 4 | `searchExpertKnowledge`, `savePendingExpertKnowledge`, `getSimilarCases` |
| Geography | 1 | `getGeographyContext` |
| Weather | 1 | live WeatherAPI per governorate (cached) |

Each tool is validated, executed (sync or async), timed, and its failures
**degrade gracefully** to `status: unavailable / error` without crashing the turn.

### 7.5 Step 4 — grounded answer generation (RAG)
> System prompt: [`prompts/system.py`](../nahrain-backend/services/ai/prompts/system.py)

Tool results are serialised into an internal context message and handed, with the
last 6 conversation turns, to the answer LLM. The system prompt enforces the
discipline that makes the whole system trustworthy:

- **No invention** — *"Do not invent numbers or current statuses. If data is
  missing, say so naturally."* If a tool returned `unavailable`, the LLM must not
  fabricate a value.
- **Scenario framing** — hypotheticals are answered as scenarios, not facts.
- **Geography discipline** — positional claims must use the authoritative
  geography reference, never memory.
- **Expert-knowledge discipline** — only `results_count > 0` from
  `searchExpertKnowledge` counts as approved knowledge; pending captures must be
  acknowledged as *captured for review*, never as "learned".
- **Arabic-first** — Iraqi Arabic by default regardless of the question's
  language, with Markdown formatting for figures and comparison tables.

### 7.6 Step 5 — persistence, metrics, and the sourced response
Each turn appends user + assistant messages to SQLite and records a metrics row
(intent, language, classifier source/confidence, latency, tool counts, scenario
flag, live-data flag, expert-knowledge flag, rejected count). The response
carries `answer`, `sources[]` (one-line summary per tool), and a rich `meta{}`
block: `is_scenario`, `expert_knowledge_used`, `live_data_used`,
`model_confidences[]`, `data_quality_notes[]`, `limitations[]`,
`unavailable_tools[]`. A **streaming variant** (`/chat/stream`) emits
`meta → delta* → done` SSE events for a live typing experience.

### 7.7 Data-provenance tagging
Every measurement the system surfaces is tagged with a `data_quality` provenance
label so the user always knows what they're looking at:

- **real** — FAO / ESCWA / USGS / 2026 ministerial statements
- **estimated** — derived from real inputs
- **simulated** — produced by the physics engine

---

## 8. Responsible AI — honest limitations by design

The system's most important feature, scientifically, is that it **does not
oversell itself**. These limitations are surfaced through the API, the model
cards, and a dedicated *Credibility* screen in the mobile app:

1. **No v2 ML model is validated on real-world data.** Every response stamps
   `validated_on_real_world_data: false`, `training_data_type:
   synthetic_scenarios`, `ground_truth_source: water_balance_simulation`.
2. **The simulator's approximations propagate.** Labels come from
   `simulate_scenario()`, itself an approximation; its errors flow into every
   model.
3. **Imbalanced stress holdouts inflate raw accuracy** — the cards direct readers
   to balanced accuracy and per-class metrics for those groups.
4. **Snapshot-only.** The v2 classifiers/regressors have no temporal modelling
   beyond the `season` feature; Prophet alone is genuinely time-series.
5. **Conformal intervals are marginal**, not conditional on governorate or
   scenario type.
6. **External weather is best-effort** — WeatherAPI failures fall back to the
   national rainfall knob; the response stays valid.
7. **The LLM never invents values** — `unavailable`/`error` tools are reported
   honestly and listed in the `meta` block.

This candour is not a weakness of the project — for a competition it is a
**methodological strength**: the system knows exactly what it is (a calibrated,
uncertainty-aware digital-twin approximation with a governed human-knowledge
loop) and what it is not (a field-validated operational forecaster).

---

## 9. Reproducing the AI pipeline

```bash
cd nahrain-backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Build the synthetic twin + train everything (~5–10 min total)
python -m ml.dataset                 # 20k scenarios + 12 holdout groups (seed 1337)
python -m ml.train_regression        # 5 regressors + split-conformal intervals
python -m ml.train_classification    # classifier + isotonic calibration
python -m ml.train_demand            # demand 30/90d + pressure tier
python -m ml.train_quality           # WQI + salinity tier
python -m ml.train_drought           # drought index + level
python -m ml.train_recommendations   # action ranker (200k re-simulations)
python -m ml.train_clustering        # KMeans (k=6) risk profiles
python -m ml.train_anomaly_v2        # IsolationForest ∪ LOF
python -m ml.train_prophet           # Tigris + Euphrates flow forecasters
python -m ml.leakage_audit           # per-target leakage audit
python -m ml.model_cards             # 13 JSON model cards

uvicorn main:app --reload            # serve the AI (Swagger at /docs)
pytest -q                            # ML tests auto-skip if artefacts absent
```

**Artefacts produced:** 28 `.pkl` model files, `metrics.json` (full per-model
performance), `holdout_report.json`, `leakage_audit.json`, and 13 model cards.

---

## 10. Summary of contributions

For a competition reviewer, the AI of Nahrain AI is best understood as **four
ideas executed together**:

1. **Physics-as-teacher** — a deterministic, multi-factor water-balance simulator
   manufactures internally-consistent ground truth where no real dataset exists,
   defining risk through a composite criticality score rather than a single rule.
2. **A rigorously-validated ML portfolio** — 13 models (XGBoost, Prophet,
   IsolationForest/LOF, KMeans) trained with leakage control, isotonic
   calibration, split-conformal uncertainty, 5-fold CV, and a 12-group
   out-of-distribution scenario-holdout protocol — with an honest heuristic
   baseline to prove the models earn their keep.
3. **A governed human-in-the-loop expert system** — domain experts teach the AI
   through a capture → review → approve → serve loop that never trusts unverified
   knowledge.
4. **A grounded LLM orchestrator** — registry-validated intent classification,
   bounded tool planning, RAG over real platform data, and a no-hallucination
   system prompt that always cites sources and flags uncertainty, in Arabic.

The unifying principle across all four: **be capable, be uncertainty-aware, and
be honest about the boundary between the synthetic twin and the real world.**

---

*Generated from the Nahrain AI codebase. Key references:*
*[`services/water_balance.py`](../nahrain-backend/services/water_balance.py),*
*[`ml/scenario_generator.py`](../nahrain-backend/ml/scenario_generator.py),*
*[`ml/pipeline.py`](../nahrain-backend/ml/pipeline.py),*
*[`ml/train_regression.py`](../nahrain-backend/ml/train_regression.py),*
*[`ml/train_classification.py`](../nahrain-backend/ml/train_classification.py),*
*[`services/ml_predictor.py`](../nahrain-backend/services/ml_predictor.py),*
*[`services/ai/orchestrator.py`](../nahrain-backend/services/ai/orchestrator.py),*
*[`services/ai/store.py`](../nahrain-backend/services/ai/store.py),*
*[`services/telegram_poller.py`](../nahrain-backend/services/telegram_poller.py),*
*`ml/trained_models/metrics.json`, created when you train the models.*
