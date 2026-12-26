"""Generate machine-readable model cards for every trained model.

A model card is written next to its `.pkl` as `<model>_card.json` and
mirrored in `model_cards/` so they can be served as a directory. Cards
deliberately repeat the "not intended for real-world operational prediction"
clause: cards are the artifact a reviewer reads, and we don't want that fact
to live only in one place that could be skipped.

Reads from metrics.json + holdout_report.json + leakage_audit.json (so run
those first); never re-runs training.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from ml.pipeline import (
    CLASS_LABELS,
    GROUND_TRUTH_SOURCE,
    MODEL_VERSION,
    REGRESSION_TARGETS,
    SCENARIO_SCOPE,
    TRAINING_DATA_TYPE,
    VALIDATION_METHOD,
)

MODELS_DIR = Path(__file__).parent / "trained_models"
CARDS_DIR = MODELS_DIR / "model_cards"
METRICS_PATH = MODELS_DIR / "metrics.json"
HOLDOUT_PATH = MODELS_DIR / "holdout_report.json"
AUDIT_PATH = MODELS_DIR / "leakage_audit.json"

NOT_FOR_REAL_WORLD = (
    "This model is NOT intended for real-world operational prediction. It was "
    "trained on synthetic scenarios generated for the digital twin, and "
    "validation reflects performance on unseen synthetic archetypes only. "
    "Deploying this model against live water-system measurements without "
    "real-world calibration and supervision would be unsafe."
)


def _read(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError:
        return {}


def _common_block(model_name: str) -> dict:
    return {
        "model_name": model_name,
        "model_version": MODEL_VERSION,
        "training_data_type": TRAINING_DATA_TYPE,
        "ground_truth_source": GROUND_TRUTH_SOURCE,
        "validated_on_real_world_data": False,
        "validation_method": VALIDATION_METHOD,
        "scenario_scope": SCENARIO_SCOPE,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }


def _classifier_card(metrics: dict, holdouts: dict, audit: dict) -> dict:
    rc = metrics.get("risk_classifier", {})
    card = _common_block("nahrain_digital_twin_risk_classifier")
    card.update({
        "purpose": (
            "Predict the discrete water-risk tier (safe / warning / danger) "
            "from the 17-field scenario inputs for a given Iraqi governorate, "
            "as a fast approximation of simulate_scenario()'s composite "
            "criticality_score binning."
        ),
        "class_labels": list(CLASS_LABELS),
        "model_family": rc.get("model_family"),
        "label_derivation": rc.get("label_derivation"),
        "input_features": audit.get("classifier", {}).get("input_features_used", []),
        "feature_count": audit.get("classifier", {}).get("input_feature_count"),
        "model_stage": audit.get("classifier", {}).get("model_stage"),
        "performance": {
            "synthetic_digital_twin_validation": rc.get("synthetic_digital_twin_validation"),
            "cross_validation": rc.get("cross_validation"),
            "scenario_holdouts_summary": {
                g: {
                    "n": h.get("n"),
                    "accuracy": h.get("classifier", {}).get("accuracy"),
                    "balanced_accuracy": h.get("classifier", {}).get("balanced_accuracy"),
                    "f1_macro": h.get("classifier", {}).get("f1_macro"),
                    "f1_weighted": h.get("classifier", {}).get("f1_weighted"),
                    "class_distribution": h.get("class_distribution"),
                    "baseline_classify_risk_accuracy": (
                        h.get("baseline_classify_risk", {}).get("accuracy")
                    ),
                }
                for g, h in (holdouts or {}).items()
            },
        },
        "calibration": rc.get("calibration", {}).get("method") and {
            "method": rc["calibration"]["method"],
            "expected_calibration_error_raw": rc["calibration"].get("expected_calibration_error_raw"),
            "expected_calibration_error_calibrated": rc["calibration"].get("expected_calibration_error_calibrated"),
        },
        "intended_use": (
            "Decision-support inside the synthetic digital twin: scoring "
            "what-if scenarios and triaging governorates within the simulator "
            "UI. Operates on synthetic inputs or live inputs projected into "
            "the simulator's schema."
        ),
        "known_limitations": [
            "Performance numbers reflect synthetic archetypes; generalization "
            "to real Iraqi field measurements is unverified.",
            "Trained labels come from simulate_scenario(), which is itself "
            "an approximation. Errors in the simulator propagate to the model.",
            "Imbalanced holdout groups (e.g. low_dam_storage, several stress "
            "groups) skew raw accuracy upward; prefer balanced_accuracy and "
            "per-class precision/recall for those.",
            "No temporal modeling: predictions are snapshot-only and cannot "
            "anticipate trends, lags, or seasonal carryover beyond the season "
            "feature.",
        ],
        "not_intended_for_real_world_operational_prediction": NOT_FOR_REAL_WORLD,
    })
    return card


def _regressor_card(target: str, metrics: dict, holdouts: dict, audit: dict) -> dict:
    rblock = (metrics.get("regressors") or {}).get("per_target", {}).get(target, {})
    aud = audit.get("regressors", {}).get(target, {})
    card = _common_block(f"nahrain_digital_twin_regressor_{target}")
    card.update({
        "purpose": (
            f"Predict the simulator output `{target}` from the same scenario "
            "inputs the classifier consumes, providing continuous-valued "
            "context for the risk tier."
        ),
        "target": target,
        "model_family": (metrics.get("regressors") or {}).get("model_family"),
        "input_features": aud.get("input_features_used", []),
        "feature_count": aud.get("input_feature_count"),
        "dropped_leakage_features": aud.get("dropped_leakage_features", []),
        "model_stage": aud.get("model_stage"),
        "performance": {
            "train": rblock.get("train"),
            "val": rblock.get("val"),
            "test": rblock.get("test"),
            "cross_validation": rblock.get("cross_validation"),
            "scenario_holdouts": rblock.get("holdouts"),
        },
        "conformal_prediction_intervals": rblock.get("conformal_prediction_intervals"),
        "intended_use": (
            f"Supply a point estimate of `{target}` for synthetic-twin "
            "what-if analysis, alongside split-conformal 80%/90% prediction "
            "intervals for honest uncertainty reporting."
        ),
        "known_limitations": [
            "All metrics are on synthetic scenarios; the model has never been "
            "evaluated against real Iraqi measurements.",
            "Targets are produced by simulate_scenario(); any bias in that "
            "function is inherited by the regressor.",
            "Split-conformal intervals give marginal coverage only — they "
            "are not conditional on scenario type or governorate.",
        ],
        "not_intended_for_real_world_operational_prediction": NOT_FOR_REAL_WORLD,
    })
    return card


def _v2_card(family_key: str, metrics: dict, audit: dict, *, purpose: str, intended_use: str, extra_limitations: list[str] | None = None) -> dict:
    """Generic card builder for the v2 secondary models. Pulls the merged
    block from metrics.json and the corresponding audit slice from
    leakage_audit.json."""
    block = metrics.get(family_key, {}) or {}
    audit_block = audit.get("v2_secondary_models", {}).get(family_key, {})
    card = _common_block(block.get("model_name") or f"nahrain_{family_key}")
    card.update({
        "purpose": purpose,
        "intended_use": intended_use,
        "training_data_type": block.get("training_data_type", TRAINING_DATA_TYPE),
        "ground_truth_source": block.get("ground_truth_source", GROUND_TRUTH_SOURCE),
        "validated_on_real_world_data": False,
        "validation_method": block.get("validation_method", VALIDATION_METHOD),
        "trained_on": block.get("trained_on"),
        "training_samples": block.get("training_samples"),
        "performance": {k: v for k, v in block.items() if k in {
            "regressors", "regressor", "classifier", "pressure_classifier", "salinity_classifier",
            "test", "val", "train", "cross_validation", "scenario_holdouts",
            "validity_metrics", "profiles", "test_rates", "scenario_holdout_rates",
        }},
        "audit": audit_block,
        "known_limitations": (block.get("limitations", []) or []) + (extra_limitations or []),
        "not_intended_for_real_world_operational_prediction": NOT_FOR_REAL_WORLD,
    })
    return card


def main() -> None:
    metrics = _read(METRICS_PATH)
    holdouts = _read(HOLDOUT_PATH)
    audit = _read(AUDIT_PATH)
    if not metrics:
        raise SystemExit(f"{METRICS_PATH} missing — run training scripts first")
    if not audit:
        raise SystemExit(f"{AUDIT_PATH} missing — run `python -m ml.leakage_audit` first")

    CARDS_DIR.mkdir(exist_ok=True, parents=True)

    cards = {"classifier": _classifier_card(metrics, holdouts, audit)}
    cards["regressors"] = {
        t: _regressor_card(t, metrics, holdouts, audit) for t in REGRESSION_TARGETS
    }

    # v2 secondary model cards ------------------------------------------
    v2_purposes = {
        "demand_forecaster": (
            "Predict 30-day and 90-day demand_mcm and a categorical "
            "demand-pressure tier (low/medium/high/critical).",
            "What-if demand triage inside the digital twin.",
        ),
        "water_quality_impact": (
            "Predict 30-day WQI, water-quality stress index, and a salinity "
            "risk tier, with emphasis on southern Iraq dynamics.",
            "Surface water-quality consequences of scenarios.",
        ),
        "drought_severity": (
            "Estimate a composite drought_index and discrete drought_level.",
            "Separate drought-driver analysis from supply/demand risk.",
        ),
        "action_recommender": (
            "Rank mitigation actions by predicted criticality_score reduction.",
            "What-if recommendation surface for the operator UI.",
        ),
        "scenario_clusters": (
            "Auto-discover risk profiles among scenarios and governorates.",
            "Case-based reasoning and group-level driver explanations.",
        ),
        "anomaly_detector_v2": (
            "Flag scenarios that fall outside the synthetic training distribution.",
            "Triage whether an input would surprise the simulator.",
        ),
    }
    cards["v2_models"] = {}
    for key, (purpose, use) in v2_purposes.items():
        if key in metrics:
            card = _v2_card(key, metrics, audit, purpose=purpose, intended_use=use)
            cards["v2_models"][key] = card
            (CARDS_DIR / f"{key}_card.json").write_text(json.dumps(card, indent=2))

    # Per-model primary card files
    (CARDS_DIR / "risk_classifier_card.json").write_text(
        json.dumps(cards["classifier"], indent=2)
    )
    for target, card in cards["regressors"].items():
        (CARDS_DIR / f"regressor_{target}_card.json").write_text(json.dumps(card, indent=2))

    # Combined index
    (CARDS_DIR / "index.json").write_text(json.dumps(cards, indent=2))

    print(f"Wrote model cards → {CARDS_DIR}")
    for path in sorted(CARDS_DIR.glob("*.json")):
        print(f"  {path.name}")


if __name__ == "__main__":
    main()
