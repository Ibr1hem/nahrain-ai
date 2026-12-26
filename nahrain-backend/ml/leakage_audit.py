"""Per-target leakage audit for the digital-twin pipeline.

Emits a machine-readable JSON report (and a human-readable stdout summary)
describing, for each ML target:

  - input features actually fed to the model
  - features deliberately dropped to prevent leakage
  - the target column (which is never used as a feature)
  - whether the model is *pre-simulation* (inputs only) or *post-simulation*
    (consumes simulator outputs); the latter would invalidate any claim that
    the model "learned the physics" rather than wrapping it.

Run as: `python -m ml.leakage_audit`
"""
from __future__ import annotations

import json
from pathlib import Path

from ml.dataset import build as build_dataset
from ml.pipeline import (
    CLASSIFICATION_TARGET,
    LEAKY_FEATURES_FOR_TARGET,
    REGRESSION_TARGETS,
    drop_leaky_features,
    engineer_features,
)
from services.water_balance import simulate_scenario

AUDIT_PATH = Path(__file__).parent / "trained_models" / "leakage_audit.json"

# Fields produced by `simulate_scenario`. If any of these ever appears in the
# feature matrix the model is post-simulation, which we want to flag loudly.
_SIMULATOR_OUTPUT_FIELDS = set(simulate_scenario({
    "governorate": "duhok", "region": "upstream", "season": 2,
    "rainfall_mm": 200.0, "temperature_c": 25.0,
    "tigris_flow_m3s": 2500.0, "euphrates_flow_m3s": 700.0,
    "dam_fill_percent": 70.0,
    "upstream_reduction_turkey_pct": 0.0, "upstream_reduction_iran_pct": 0.0,
    "population_pressure": 0.4, "agriculture_pressure": 0.5,
    "demand_mcm": 1000.0, "supply_mcm": 950.0,
    "water_quality_index": 70.0, "salinity_pressure": 20.0,
    "external_dependency_score": 0.4,
}).keys())


def _audit_target(target: str, all_feature_cols: list[str]) -> dict:
    used_cols = list(
        drop_leaky_features(
            __import__("pandas").DataFrame(columns=all_feature_cols),
            target,
        ).columns
    )
    dropped = sorted(set(all_feature_cols) - set(used_cols))
    leaks_present = sorted(_SIMULATOR_OUTPUT_FIELDS.intersection(used_cols))
    return {
        "target": target,
        "model_stage": "pre_simulation" if not leaks_present else "post_simulation",
        "input_features_used": used_cols,
        "input_feature_count": len(used_cols),
        "dropped_leakage_features": dropped,
        "configured_leakage_drops": list(LEAKY_FEATURES_FOR_TARGET.get(target, ())),
        "target_column_excluded": target,
        "simulator_output_columns_in_features": leaks_present,
        "claims_to_learn_physics": not leaks_present,
    }


def _audit_v2(model_label: str, feature_cols: list[str], target_label: str) -> dict:
    """Generic audit row for v2 models that use feature subsets.

    These models never touch simulator outputs as features (we restrict each
    to scenario-input subsets in the trainers), so the audit just records
    `model_stage: pre_simulation` and the actual columns used.
    """
    leaks_present = sorted(_SIMULATOR_OUTPUT_FIELDS.intersection(feature_cols))
    return {
        "model": model_label,
        "target": target_label,
        "model_stage": "pre_simulation" if not leaks_present else "post_simulation",
        "input_features_used": list(feature_cols),
        "input_feature_count": len(feature_cols),
        "simulator_output_columns_in_features": leaks_present,
        "claims_to_learn_physics": not leaks_present,
    }


def _v2_feature_audits(all_feature_cols: list[str]) -> dict:
    """Audit blocks for the v2 secondary models. Lazy-imports the per-model
    feature lists so this module stays decoupled from the trainers."""
    from ml.train_demand import _DEMAND_FEATURE_COLS
    from ml.train_drought import _DROUGHT_FEATURE_COLS
    from ml.train_quality import _QUALITY_FEATURE_COLS

    def _used(cols):
        return [c for c in cols if c in all_feature_cols]

    return {
        "demand_forecaster": {
            "regressor_demand_mcm_30d": _audit_v2("demand_forecaster", _used(_DEMAND_FEATURE_COLS), "demand_mcm_30d"),
            "regressor_demand_mcm_90d": _audit_v2("demand_forecaster", _used(_DEMAND_FEATURE_COLS), "demand_mcm_90d"),
            "pressure_classifier": _audit_v2("demand_forecaster", _used(_DEMAND_FEATURE_COLS), "demand_pressure_level_30d"),
        },
        "water_quality_impact": {
            "regressor_predicted_wqi_30d": _audit_v2("water_quality_impact", _used(_QUALITY_FEATURE_COLS), "predicted_wqi_30d"),
            "regressor_water_quality_stress_index": _audit_v2("water_quality_impact", _used(_QUALITY_FEATURE_COLS), "water_quality_stress_index"),
            "salinity_classifier": _audit_v2("water_quality_impact", _used(_QUALITY_FEATURE_COLS), "salinity_risk_level"),
        },
        "drought_severity": {
            "regressor_drought_index": _audit_v2("drought_severity", _used(_DROUGHT_FEATURE_COLS), "drought_index"),
            "classifier_drought_level": _audit_v2("drought_severity", _used(_DROUGHT_FEATURE_COLS), "drought_level"),
        },
        "action_recommender": {
            "regressor_delta_criticality": {
                "model": "action_recommender",
                "target": "criticality_score_baseline - criticality_score_action",
                "model_stage": "pre_simulation_features_plus_action_onehot",
                "notes": (
                    "Features are baseline-scenario engineered inputs plus a 10-dim "
                    "one-hot action vector. The label comes from re-simulating each "
                    "action through simulate_scenario; the model never sees the "
                    "action-applied scenario's simulator outputs as features."
                ),
            },
        },
        "scenario_clusters": {
            "kmeans_unsupervised": {
                "model": "scenario_clusters",
                "target": "(unsupervised)",
                "model_stage": "pre_simulation",
                "notes": "Trained on scenario inputs only (no simulator outputs).",
            },
        },
        "anomaly_detector_v2": {
            "iforest_plus_lof": {
                "model": "anomaly_detector_v2",
                "target": "(unsupervised novelty)",
                "model_stage": "pre_simulation",
                "notes": "Both detectors trained on scenario inputs only; no labels.",
            },
        },
    }


def main() -> None:
    train_df, _ = build_dataset()
    X = engineer_features(train_df.to_dict(orient="records"))
    feature_cols = list(X.columns)

    report = {
        "classifier": _audit_target(CLASSIFICATION_TARGET, feature_cols),
        "regressors": {t: _audit_target(t, feature_cols) for t in REGRESSION_TARGETS},
        "v2_secondary_models": _v2_feature_audits(feature_cols),
        "simulator_output_fields": sorted(_SIMULATOR_OUTPUT_FIELDS),
        "raw_input_schema_fields": [
            "governorate", "region", "season", "rainfall_mm", "temperature_c",
            "tigris_flow_m3s", "euphrates_flow_m3s", "dam_fill_percent",
            "upstream_reduction_turkey_pct", "upstream_reduction_iran_pct",
            "population_pressure", "agriculture_pressure",
            "demand_mcm", "supply_mcm", "water_quality_index",
            "salinity_pressure", "external_dependency_score",
        ],
    }

    AUDIT_PATH.parent.mkdir(exist_ok=True, parents=True)
    AUDIT_PATH.write_text(json.dumps(report, indent=2))

    print("\n========= LEAKAGE AUDIT =========")
    print("\n--- primary pipeline ---")
    for label, block in [("classifier", report["classifier"])] + list(report["regressors"].items()):
        print(f"[{label}] target={block['target']}  stage={block['model_stage']}  features={block['input_feature_count']}")
        if block["dropped_leakage_features"]:
            print(f"  dropped (leakage-prevention): {block['dropped_leakage_features']}")
        if block["simulator_output_columns_in_features"]:
            print(f"  ⚠️  simulator outputs in features: {block['simulator_output_columns_in_features']}")
        else:
            print("  ✓ no simulator outputs leaked into features")

    print("\n--- v2 secondary models ---")
    for family, members in report["v2_secondary_models"].items():
        print(f"\n[{family}]")
        for member_name, block in members.items():
            stage = block.get("model_stage", "?")
            target = block.get("target", "?")
            count = block.get("input_feature_count")
            leaks = block.get("simulator_output_columns_in_features") or []
            line = f"  {member_name:42s} target={target}  stage={stage}"
            if count is not None:
                line += f"  features={count}"
            print(line)
            if leaks:
                print(f"    ⚠️  simulator outputs in features: {leaks}")
            elif "notes" in block:
                print(f"    note: {block['notes']}")

    print(f"\nSaved → {AUDIT_PATH}")


if __name__ == "__main__":
    main()
