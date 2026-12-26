"""Unified ML inference service for the digital-twin pipeline.

Risk prediction uses the v2 pipeline:
  - inputs are projected into the synthetic-scenario schema
  - the XGBoost classifier (trained on composite criticality_score labels,
    NOT classify_risk) returns the risk tier
  - five XGBoost regressors return predicted simulation outcomes
  - the response embeds the full model metadata block required by the
    digital-twin contract (model_name/version, ground-truth source,
    scenario_scope, validated_on_real_world_data=false, etc.)

Flow forecaster (Prophet) and anomaly detector are unchanged — they are
independent models with their own lifecycle.
"""
from __future__ import annotations

import logging
from typing import Any

import joblib
import numpy as np
import pandas as pd

from config import MODELS_DIR
from ml.actions import ACTION_CATALOG, ACTION_IDS
from ml.pipeline import (
    CLASS_LABELS,
    GROUND_TRUTH_SOURCE,
    MODEL_VERSION,
    REGRESSION_TARGETS,
    SCENARIO_SCOPE,
    TRAINING_DATA_TYPE,
    VALIDATION_METHOD,
    drop_leaky_features,
    engineer_features,
)
from ml.targets import (
    DEMAND_PRESSURE_LABELS,
    DROUGHT_LEVEL_LABELS,
    SALINITY_RISK_LABELS,
)
from services.water_balance import (
    RISK_BIN_DANGER,
    RISK_BIN_WARNING,
    compute_drought_signals,
    project_demand,
    project_water_quality,
    salinity_risk_level,
)

logger = logging.getLogger(__name__)

MODEL_NAME = "nahrain_digital_twin_risk_v2"

# Fallback enrichment so the new scenario schema can be built from the
# (smaller) legacy `conditions` dict that callers still pass in.
_REGION_BASE_TEMP_C = {"upstream": 24.0, "midstream": 28.0, "downstream": 30.0, "delta": 32.0}
_SEASON_TEMP_DELTA = {1: -6.0, 2: 1.0, 3: 12.0, 4: 3.0}
_SALINITY_DEFAULT = {"low": 15.0, "medium": 35.0, "high": 60.0, "critical": 80.0}


def _conditions_to_scenario(gov_id: str, conditions: dict[str, Any]) -> dict[str, Any]:
    """Project a legacy `conditions` dict into the v2 scenario schema.

    The legacy dict carries a subset of the v2 fields. Missing fields are
    filled with deterministic defaults (governorate-derived where possible,
    constants otherwise) so we never inject randomness at inference time.
    """
    region = str(conditions.get("region") or "midstream").split("_")[0]
    if region not in ("upstream", "midstream", "downstream", "delta"):
        region = "midstream"
    season = int(conditions.get("season") or 2)
    demand = float(conditions.get("demand_mcm") or 1200.0)
    supply = float(conditions.get("supply_mcm") or demand * 0.9)

    salinity_hint = str(conditions.get("salinity_risk") or ("critical" if region == "delta" else "medium" if region == "downstream" else "low"))
    salinity_pressure = float(conditions.get("salinity_pressure", _SALINITY_DEFAULT.get(salinity_hint, 30.0)))

    depends_tigris = bool(conditions.get("depends_on_tigris", False))
    depends_euph = bool(conditions.get("depends_on_euphrates", False))
    depends_iran = bool(conditions.get("depends_on_iran", False))
    ext_dep = float(conditions.get(
        "external_dependency_score",
        min(1.2, 0.45 * depends_tigris + 0.35 * depends_euph + 0.35 * depends_iran + {"upstream": -0.1, "midstream": 0.0, "downstream": 0.15, "delta": 0.25}[region]),
    ))

    return {
        "governorate": gov_id,
        "region": region,
        "season": season,
        "rainfall_mm": float(conditions.get("rainfall_mm", 200.0)),
        "temperature_c": float(conditions.get("temperature_c", _REGION_BASE_TEMP_C[region] + _SEASON_TEMP_DELTA[season])),
        "tigris_flow_m3s": float(conditions.get("tigris_flow_m3s", 2500.0)),
        "euphrates_flow_m3s": float(conditions.get("euphrates_flow_m3s", 700.0)),
        "dam_fill_percent": float(conditions.get("dam_fill_percent", 65.0)),
        "upstream_reduction_turkey_pct": float(conditions.get("turkey_import_reduction_pct", conditions.get("upstream_reduction_turkey_pct", 0.0))),
        "upstream_reduction_iran_pct": float(conditions.get("iran_import_reduction_pct", conditions.get("upstream_reduction_iran_pct", 0.0))),
        "population_pressure": float(conditions.get("population_pressure", 0.5)),
        "agriculture_pressure": float(conditions.get("agriculture_pressure", 0.5)),
        "demand_mcm": demand,
        "supply_mcm": supply,
        "water_quality_index": float(conditions.get("water_quality_index", 60.0)),
        "salinity_pressure": salinity_pressure,
        "external_dependency_score": ext_dep,
    }


class MLPredictor:
    """Singleton ML inference service."""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            inst = super().__new__(cls)
            inst._loaded = False
            inst.risk_model = None
            inst.risk_calibrator = None
            inst.regressors = {}
            inst.regressor_conformal = {}
            inst.feature_names = None
            inst.flow_models = {}
            inst.anomaly_data = None
            # v2 secondary models
            inst.demand_regressors = {}
            inst.demand_pressure_clf = None
            inst.quality_regressors = {}
            inst.quality_salinity_clf = None
            inst.drought_regressor = None
            inst.drought_classifier = None
            inst.action_recommender = None
            inst.action_recommender_features = None
            inst.cluster_bundle = None
            inst.cluster_profiles = None
            inst.anomaly_v2 = None
            cls._instance = inst
        return cls._instance

    # ---------- lifecycle ------------------------------------------------

    def load(self) -> None:
        if self._loaded:
            return
        logger.info("Loading ML models...")

        try:
            self.risk_model = joblib.load(MODELS_DIR / "risk_classifier.pkl")
            logger.info("Risk classifier v%s loaded", MODEL_VERSION)
        except FileNotFoundError:
            logger.warning("Risk classifier not found. Run: python -m ml.train_classification")
            self.risk_model = None

        try:
            self.risk_calibrator = joblib.load(MODELS_DIR / "risk_classifier_calibrator.pkl")
            logger.info("Risk classifier calibrator loaded (isotonic)")
        except FileNotFoundError:
            self.risk_calibrator = None

        self.regressors = {}
        self.regressor_conformal = {}
        for target in REGRESSION_TARGETS:
            path = MODELS_DIR / f"regressor_{target}.pkl"
            try:
                self.regressors[target] = joblib.load(path)
            except FileNotFoundError:
                logger.warning("Regressor %s missing. Run: python -m ml.train_regression", target)
                continue
            conf_path = MODELS_DIR / f"regressor_{target}_conformal.pkl"
            if conf_path.exists():
                self.regressor_conformal[target] = joblib.load(conf_path)

        try:
            stored = joblib.load(MODELS_DIR / "feature_names.pkl")
            self.feature_names = stored if isinstance(stored, dict) else {"full": list(stored), "per_target": {}}
        except FileNotFoundError:
            self.feature_names = None

        self.flow_models = {}
        for river in ("tigris", "euphrates"):
            try:
                self.flow_models[river] = joblib.load(MODELS_DIR / f"{river}_flow_prophet.pkl")
                logger.info("%s flow model loaded", river.capitalize())
            except FileNotFoundError:
                logger.warning("%s flow model not found. Run: python -m ml.train_prophet", river)

        try:
            self.anomaly_data = joblib.load(MODELS_DIR / "anomaly_detector.pkl")
            logger.info("Anomaly detector loaded")
        except FileNotFoundError:
            logger.warning("Anomaly detector not found. Run: python -m ml.train_anomaly")
            self.anomaly_data = None

        # -------- v2 secondary models (each is optional; UI degrades gracefully) --------
        self.demand_regressors = {}
        for target in ("demand_mcm_30d", "demand_mcm_90d"):
            p = MODELS_DIR / f"demand_regressor_{target}.pkl"
            if p.exists():
                self.demand_regressors[target] = joblib.load(p)
        if self.demand_regressors:
            logger.info("Demand regressors loaded: %s", list(self.demand_regressors))
        self.demand_pressure_clf = self._try_load("demand_pressure_classifier.pkl")

        self.quality_regressors = {}
        for target in ("predicted_wqi_30d", "water_quality_stress_index"):
            p = MODELS_DIR / f"quality_regressor_{target}.pkl"
            if p.exists():
                self.quality_regressors[target] = joblib.load(p)
        self.quality_salinity_clf = self._try_load("quality_salinity_classifier.pkl")

        self.drought_regressor = self._try_load("drought_index_regressor.pkl")
        self.drought_classifier = self._try_load("drought_level_classifier.pkl")

        self.action_recommender = self._try_load("action_recommender.pkl")
        self.action_recommender_features = self._try_load("action_recommender_features.pkl")

        self.cluster_bundle = self._try_load("scenario_clusters.pkl")
        self.cluster_profiles = self._try_load("scenario_cluster_profiles.pkl")

        self.anomaly_v2 = self._try_load("anomaly_detector_v2.pkl")

        self._loaded = True

    def _try_load(self, name: str):
        path = MODELS_DIR / name
        if not path.exists():
            return None
        try:
            return joblib.load(path)
        except Exception as e:  # pragma: no cover - defensive load
            logger.warning("Failed to load %s: %s", name, e)
            return None

    @property
    def models_loaded(self) -> bool:
        return (
            self.risk_model is not None
            and len(self.regressors) == len(REGRESSION_TARGETS)
            and len(self.flow_models) == 2
            and self.anomaly_data is not None
        )

    # ---------- risk prediction ------------------------------------------

    def predict_risk(self, gov_id: str, conditions: dict[str, Any]) -> dict[str, Any]:
        if self.risk_model is None:
            return {"error": "Model not loaded", "error_ar": "النموذج غير محمّل"}

        scenario = _conditions_to_scenario(gov_id, conditions)
        X = engineer_features([scenario])

        raw_proba = self.risk_model.predict_proba(X)[0]
        if self.risk_calibrator is not None:
            proba = self.risk_calibrator.predict_proba(X)[0]
            calibration_applied = True
        else:
            proba = raw_proba
            calibration_applied = False
        pred_idx = int(np.argmax(proba))
        risk_level = CLASS_LABELS[pred_idx]
        confidence = float(proba.max())

        # Top contributing factors: combine global importance with this row's
        # standardized feature values to surface what is *actually* driving
        # this specific prediction (not just globally important features).
        contributions = self._top_contributing_factors(X)

        # Regression outputs + 90% split-conformal prediction intervals -----
        predicted_outcomes: dict[str, float] = {}
        prediction_intervals: dict[str, dict[str, float]] = {}
        for target, reg in self.regressors.items():
            Xt = drop_leaky_features(X, target)
            point = float(reg.predict(Xt)[0])
            predicted_outcomes[target] = point
            conf = self.regressor_conformal.get(target)
            if conf:
                q90 = float(conf["abs_residual_q90"])
                q80 = float(conf["abs_residual_q80"])
                prediction_intervals[target] = {
                    "point": round(point, 4),
                    "lower_80": round(point - q80, 4),
                    "upper_80": round(point + q80, 4),
                    "lower_90": round(point - q90, 4),
                    "upper_90": round(point + q90, 4),
                    "method": "split_conformal",
                }

        uncertainty = self._uncertainty_range(
            proba, predicted_outcomes, raw_proba=raw_proba, calibrated=calibration_applied
        )

        return {
            "governorate_id": gov_id,
            "risk_level": risk_level,
            "confidence": confidence,
            "probabilities": {label: float(p) for label, p in zip(CLASS_LABELS, proba)},
            "raw_probabilities": {label: float(p) for label, p in zip(CLASS_LABELS, raw_proba)},
            "predicted_outcomes": {k: round(v, 4) for k, v in predicted_outcomes.items()},
            "prediction_intervals": prediction_intervals,
            "scenario_input": scenario,
            "contributing_factors": contributions,  # legacy key, same content as below
            "top_contributing_factors": contributions,
            "uncertainty_range": uncertainty,
            "model_metadata": {
                "model_name": MODEL_NAME,
                "model_version": MODEL_VERSION,
                "training_data_type": TRAINING_DATA_TYPE,
                "ground_truth_source": GROUND_TRUTH_SOURCE,
                "validated_on_real_world_data": False,
                "validation_method": VALIDATION_METHOD,
                "scenario_scope": SCENARIO_SCOPE,
                "label_thresholds": {"warning": RISK_BIN_WARNING, "danger": RISK_BIN_DANGER},
                "probability_calibration": "isotonic" if calibration_applied else "none",
            },
            "model": f"{MODEL_NAME} v{MODEL_VERSION}",  # legacy display string
        }

    def _top_contributing_factors(self, X: pd.DataFrame, k: int = 5) -> list[dict[str, Any]]:
        importance = getattr(self.risk_model, "feature_importances_", None)
        if importance is None:
            return []
        row = X.iloc[0].to_numpy(dtype=float)
        # Normalize values so a large-scale feature (e.g. demand_mcm) doesn't
        # dominate just because it's a big number. Use column scale from X
        # alone; this is a per-call ranking, not training-time normalization.
        col_max = np.maximum(np.abs(X.values).max(axis=0), 1e-6)
        scaled_value = np.abs(row) / col_max
        contribution = importance * scaled_value
        order = np.argsort(-contribution)[:k]
        names = list(X.columns)
        return [
            {
                "factor": names[i],
                "value": float(row[i]),
                "importance": float(importance[i]),
                "contribution_score": float(contribution[i]),
            }
            for i in order
        ]

    def _uncertainty_range(
        self,
        proba: np.ndarray,
        predicted_outcomes: dict[str, float],
        *,
        raw_proba: np.ndarray | None = None,
        calibrated: bool = False,
    ) -> dict[str, Any]:
        sorted_p = np.sort(proba)[::-1]
        # Entropy-like margin: 0 = certain, 1 = uniform across 3 classes
        margin = float(1.0 - (sorted_p[0] - sorted_p[1])) if len(sorted_p) > 1 else 1.0
        crit = predicted_outcomes.get("criticality_score", 0.0)
        crit_conf = self.regressor_conformal.get("criticality_score") or {}
        q90 = float(crit_conf.get("abs_residual_q90", 0.05))
        # 90% PI on criticality, widened slightly by classifier margin.
        half_width = q90 * (1.0 + 0.5 * margin)
        out = {
            "classifier_margin": round(margin, 4),
            "criticality_score_low": round(max(0.0, crit - half_width), 4),
            "criticality_score_high": round(min(1.0, crit + half_width), 4),
            "criticality_pi_method": "split_conformal_q90_plus_margin",
        }
        if calibrated and raw_proba is not None:
            out["raw_confidence"] = float(raw_proba.max())
            out["calibrated_confidence"] = float(proba.max())
        return out

    # ---------- flow + anomaly (unchanged interfaces) --------------------

    def forecast_flow(self, river: str, days: int = 30) -> dict[str, Any]:
        if river not in self.flow_models:
            return {"error": f"No model for river: {river}", "error_ar": "لا يوجد نموذج لهذا النهر"}
        model = self.flow_models[river]
        future = model.make_future_dataframe(periods=days)
        forecast = model.predict(future)
        recent = forecast.tail(days)
        return {
            "river": river,
            "days_ahead": days,
            "forecast": [
                {
                    "date": row["ds"].isoformat()[:10],
                    "flow_m3s": round(float(row["yhat"]), 1),
                    "flow_lower": round(float(row["yhat_lower"]), 1),
                    "flow_upper": round(float(row["yhat_upper"]), 1),
                }
                for _, row in recent.iterrows()
            ],
            "model": "SeasonalForecaster v1.0",
        }

    def detect_anomalies(self, current_state: dict[str, Any]) -> dict[str, Any]:
        if self.anomaly_data is None:
            return {"error": "Model not loaded", "error_ar": "النموذج غير محمّل"}
        model = self.anomaly_data["model"]
        scaler = self.anomaly_data["scaler"]
        features = self.anomaly_data["features"]
        vec = [current_state.get(f, 0) for f in features]
        X = scaler.transform([vec])
        prediction = model.predict(X)[0]
        score = model.score_samples(X)[0]
        return {
            "is_anomaly": bool(prediction == -1),
            "anomaly_score": float(score),
            "features_analyzed": features,
            "input_values": {f: v for f, v in zip(features, vec)},
        }

    # ================ v2 secondary models ================================

    @staticmethod
    def _v2_metadata(model_name: str, validation_method: str = VALIDATION_METHOD) -> dict[str, Any]:
        return {
            "model_name": model_name,
            "model_version": MODEL_VERSION,
            "training_data_type": TRAINING_DATA_TYPE,
            "ground_truth_source": GROUND_TRUTH_SOURCE,
            "validated_on_real_world_data": False,
            "validation_method": validation_method,
            "scenario_scope": SCENARIO_SCOPE,
        }

    def _top_contrib(self, model, X: pd.DataFrame, k: int = 5) -> list[dict[str, Any]]:
        importance = getattr(model, "feature_importances_", None)
        if importance is None:
            return []
        row = X.iloc[0].to_numpy(dtype=float)
        col_max = np.maximum(np.abs(X.values).max(axis=0), 1e-6)
        contribution = importance * (np.abs(row) / col_max)
        order = np.argsort(-contribution)[:k]
        names = list(X.columns)
        return [
            {
                "factor": names[i],
                "value": float(row[i]),
                "importance": float(importance[i]),
                "contribution_score": float(contribution[i]),
            }
            for i in order
        ]

    def predict_demand(self, gov_id: str, conditions: dict[str, Any]) -> dict[str, Any]:
        if not self.demand_regressors and self.demand_pressure_clf is None:
            return {"error": "Demand model not loaded", "error_ar": "نموذج الطلب غير محمّل"}
        scenario = _conditions_to_scenario(gov_id, conditions)
        X_full = engineer_features([scenario])

        from ml.train_demand import _DEMAND_FEATURE_COLS  # local import keeps module load lazy
        cols = [c for c in _DEMAND_FEATURE_COLS if c in X_full.columns]
        X = X_full[cols]

        out: dict[str, Any] = {
            "governorate_id": gov_id,
            "scenario_input": scenario,
            "model_metadata": self._v2_metadata("nahrain_demand_forecaster"),
        }
        if self.demand_regressors:
            d30 = float(self.demand_regressors["demand_mcm_30d"].predict(X)[0]) if "demand_mcm_30d" in self.demand_regressors else None
            d90 = float(self.demand_regressors["demand_mcm_90d"].predict(X)[0]) if "demand_mcm_90d" in self.demand_regressors else None
            # Physics baseline (computed alongside for transparency / fallback)
            d30_physics = project_demand(scenario, 30)
            d90_physics = project_demand(scenario, 90)
            out["predicted_demand_mcm"] = {
                "horizon_30d": round(d30 if d30 is not None else d30_physics, 2),
                "horizon_90d": round(d90 if d90 is not None else d90_physics, 2),
                "horizon_30d_physics_baseline": round(d30_physics, 2),
                "horizon_90d_physics_baseline": round(d90_physics, 2),
            }
        if self.demand_pressure_clf is not None:
            proba = self.demand_pressure_clf.predict_proba(X)[0]
            idx = int(np.argmax(proba))
            out["demand_pressure_level_30d"] = DEMAND_PRESSURE_LABELS[idx]
            out["demand_pressure_probabilities"] = {
                label: float(p) for label, p in zip(DEMAND_PRESSURE_LABELS, proba)
            }
            out["top_contributing_factors"] = self._top_contrib(self.demand_pressure_clf, X)
        return out

    def predict_quality(self, gov_id: str, conditions: dict[str, Any]) -> dict[str, Any]:
        if not self.quality_regressors and self.quality_salinity_clf is None:
            return {"error": "Quality model not loaded", "error_ar": "نموذج جودة المياه غير محمّل"}
        scenario = _conditions_to_scenario(gov_id, conditions)
        X_full = engineer_features([scenario])

        from ml.train_quality import _QUALITY_FEATURE_COLS
        cols = [c for c in _QUALITY_FEATURE_COLS if c in X_full.columns]
        X = X_full[cols]

        out: dict[str, Any] = {
            "governorate_id": gov_id,
            "scenario_input": scenario,
            "model_metadata": self._v2_metadata("nahrain_water_quality_impact"),
        }
        if "predicted_wqi_30d" in self.quality_regressors:
            wqi_pred = float(self.quality_regressors["predicted_wqi_30d"].predict(X)[0])
            wqi_physics = project_water_quality(scenario, 30)
            out["predicted_wqi_30d"] = round(wqi_pred, 2)
            out["predicted_wqi_30d_physics_baseline"] = round(wqi_physics, 2)
        if "water_quality_stress_index" in self.quality_regressors:
            out["water_quality_stress_index"] = round(
                float(self.quality_regressors["water_quality_stress_index"].predict(X)[0]), 4
            )
        if self.quality_salinity_clf is not None:
            proba = self.quality_salinity_clf.predict_proba(X)[0]
            idx = int(np.argmax(proba))
            out["salinity_risk_level"] = SALINITY_RISK_LABELS[idx]
            out["salinity_risk_probabilities"] = {
                label: float(p) for label, p in zip(SALINITY_RISK_LABELS, proba)
            }
            out["salinity_risk_level_physics_baseline"] = salinity_risk_level(float(scenario["salinity_pressure"]))
            out["top_contributing_factors"] = self._top_contrib(self.quality_salinity_clf, X)
        return out

    def predict_drought(self, gov_id: str, conditions: dict[str, Any]) -> dict[str, Any]:
        if self.drought_regressor is None and self.drought_classifier is None:
            return {"error": "Drought model not loaded", "error_ar": "نموذج الجفاف غير محمّل"}
        scenario = _conditions_to_scenario(gov_id, conditions)
        X_full = engineer_features([scenario])
        from ml.train_drought import _DROUGHT_FEATURE_COLS
        cols = [c for c in _DROUGHT_FEATURE_COLS if c in X_full.columns]
        X = X_full[cols]

        out: dict[str, Any] = {
            "governorate_id": gov_id,
            "scenario_input": scenario,
            "model_metadata": self._v2_metadata("nahrain_drought_severity"),
        }
        if self.drought_regressor is not None:
            out["drought_index"] = round(float(self.drought_regressor.predict(X)[0]), 4)
        if self.drought_classifier is not None:
            proba = self.drought_classifier.predict_proba(X)[0]
            idx = int(np.argmax(proba))
            out["drought_level"] = DROUGHT_LEVEL_LABELS[idx]
            out["drought_level_probabilities"] = {
                label: float(p) for label, p in zip(DROUGHT_LEVEL_LABELS, proba)
            }
            out["top_contributing_factors"] = self._top_contrib(self.drought_classifier, X)
        # Include physics signals so the UI can show the underlying deficits
        out["physics_signals"] = compute_drought_signals(scenario)
        return out

    def recommend_actions(
        self, gov_id: str, conditions: dict[str, Any], top_k: int = 5
    ) -> dict[str, Any]:
        if self.action_recommender is None or self.action_recommender_features is None:
            return {"error": "Recommender not loaded", "error_ar": "نموذج التوصيات غير محمّل"}
        scenario = _conditions_to_scenario(gov_id, conditions)
        base_X = engineer_features([scenario])
        results: list[dict[str, Any]] = []
        for action in ACTION_CATALOG:
            action_oh = {f"action__{aid}": (1 if aid == action.id else 0) for aid in ACTION_IDS}
            row = pd.concat(
                [base_X.reset_index(drop=True), pd.DataFrame([action_oh])], axis=1
            )
            # Align to training column order; missing cols (none expected) → 0
            row = row.reindex(columns=self.action_recommender_features, fill_value=0)
            predicted_delta = float(self.action_recommender.predict(row)[0])
            results.append({
                "action_id": action.id,
                "description": action.description,
                "predicted_criticality_reduction": round(predicted_delta, 4),
            })
        results.sort(key=lambda r: -r["predicted_criticality_reduction"])
        return {
            "governorate_id": gov_id,
            "scenario_input": scenario,
            "ranked_actions": results[:top_k],
            "all_actions_scored": results,
            "model_metadata": self._v2_metadata("nahrain_action_recommender"),
        }

    def cluster_scenario(self, gov_id: str, conditions: dict[str, Any]) -> dict[str, Any]:
        if self.cluster_bundle is None:
            return {"error": "Clustering model not loaded", "error_ar": "نموذج التصنيف غير محمّل"}
        scenario = _conditions_to_scenario(gov_id, conditions)
        X_eng = engineer_features([scenario])
        cols = self.cluster_bundle["feature_cols"]
        X = X_eng[[c for c in cols if c in X_eng.columns]]
        X_s = self.cluster_bundle["scaler"].transform(X)
        cluster_id = int(self.cluster_bundle["kmeans"].predict(X_s)[0])
        profile = next((p for p in (self.cluster_profiles or []) if p["cluster_id"] == cluster_id), None)
        return {
            "governorate_id": gov_id,
            "scenario_input": scenario,
            "cluster_id": cluster_id,
            "cluster_name": profile["name"] if profile else None,
            "dominant_risk_level": profile["dominant_risk_level"] if profile else None,
            "dominant_drivers": profile["dominant_drivers"] if profile else [],
            "top_governorates_in_cluster": profile["top_governorates"] if profile else {},
            "model_metadata": self._v2_metadata(
                "nahrain_scenario_clusters",
                validation_method="silhouette + cluster purity on holdouts",
            ),
        }

    def detect_anomalies_v2(self, gov_id: str, conditions: dict[str, Any]) -> dict[str, Any]:
        if self.anomaly_v2 is None:
            return {"error": "Anomaly v2 not loaded", "error_ar": "نموذج الشذوذ v2 غير محمّل"}
        scenario = _conditions_to_scenario(gov_id, conditions)
        X_eng = engineer_features([scenario])
        cols = self.anomaly_v2["features"]
        X = X_eng[[c for c in cols if c in X_eng.columns]]
        scaler = self.anomaly_v2["scaler"]
        X_s = scaler.transform(X)

        if_pred = int(self.anomaly_v2["iforest"].predict(X_s)[0])
        lof_pred = int(self.anomaly_v2["lof"].predict(X_s)[0])
        if_score = float(self.anomaly_v2["iforest"].score_samples(X_s)[0])
        lof_score = float(self.anomaly_v2["lof"].score_samples(X_s)[0])

        flagged_by: list[str] = []
        if if_pred == -1:
            flagged_by.append("isolation_forest")
        if lof_pred == -1:
            flagged_by.append("local_outlier_factor")

        # Per-feature z-score contribution for "why was this flagged"
        medians = self.anomaly_v2["medians"]
        scales = self.anomaly_v2["scales"]
        contributions = []
        for f in cols:
            v = float(X.iloc[0][f])
            z = (v - medians[f]) / max(scales[f], 1e-6)
            contributions.append({"feature": f, "value": v, "z_score": float(z)})
        contributions.sort(key=lambda r: -abs(r["z_score"]))

        is_anomaly = len(flagged_by) > 0
        # Show direction per feature ("high X" vs "low X") so the reason is
        # actually interpretable. Threshold |z|>1.5 keeps the list tight.
        salient = [c for c in contributions[:5] if abs(c["z_score"]) > 1.5][:3]
        if salient:
            parts = [f"{'high' if c['z_score'] > 0 else 'low'} {c['feature']}" for c in salient]
            reason = "unusual: " + ", ".join(parts)
        else:
            reason = "within distribution"

        return {
            "governorate_id": gov_id,
            "scenario_input": scenario,
            "is_anomaly": is_anomaly,
            "flagged_by": flagged_by,
            "both_detectors_agree": len(flagged_by) == 2,
            "iforest_score": if_score,
            "lof_score": lof_score,
            "feature_contributions": contributions[:8],
            "reason": reason,
            "model_metadata": self._v2_metadata(
                "nahrain_anomaly_detector_v2",
                validation_method="per-archetype anomaly rate sanity check",
            ),
        }


ml_predictor = MLPredictor()


# Back-compat alias for any callers reaching for the projection helper.
def conditions_to_scenario(gov_id: str, conditions: dict[str, Any]) -> dict[str, Any]:
    return _conditions_to_scenario(gov_id, conditions)
