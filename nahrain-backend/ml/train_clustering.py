"""Scenario clustering — auto-discovered risk profiles.

Unsupervised KMeans (k=6) on a standardized feature subset. For each cluster
we report:
  - dominant risk drivers (features whose cluster mean is most extreme
    relative to the global mean, expressed as standardized z-scores)
  - distribution of risk_level inside the cluster (operational character)
  - dominant scenario archetype + governorate region
  - a short auto-generated name capturing the top driver + tier

Validation: silhouette / Calinski-Harabasz / Davies-Bouldin on a held-out
test split (not on the data the clusterer was fit on), plus per-archetype
cluster purity in the scenario holdouts.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import (
    calinski_harabasz_score,
    davies_bouldin_score,
    silhouette_score,
)
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

from ml.dataset import build as build_dataset
from ml.eval_utils import merge_metrics
from ml.pipeline import (
    GROUND_TRUTH_SOURCE,
    MODEL_VERSION,
    SCENARIO_SCOPE,
    TRAINING_DATA_TYPE,
    VALIDATION_METHOD,
    engineer_features,
)

MODELS_DIR = Path(__file__).parent / "trained_models"
METRICS_PATH = MODELS_DIR / "metrics.json"
MODEL_NAME = "nahrain_scenario_clusters"
N_CLUSTERS = 6

# Cluster on the substantive scenario fields (not the one-hot region/season
# blocks which would dominate distance).
_CLUSTER_FEATURE_COLS = (
    "rainfall_mm",
    "temperature_c",
    "tigris_flow_m3s",
    "euphrates_flow_m3s",
    "dam_fill_percent",
    "upstream_reduction_turkey_pct",
    "upstream_reduction_iran_pct",
    "population_pressure",
    "agriculture_pressure",
    "demand_mcm",
    "supply_mcm",
    "water_quality_index",
    "salinity_pressure",
    "external_dependency_score",
    "supply_demand_ratio_raw",
    "upstream_total_cut_pct",
    "cut_x_low_storage",
)


def _select(X: pd.DataFrame) -> pd.DataFrame:
    return X[[c for c in _CLUSTER_FEATURE_COLS if c in X.columns]]


def _auto_name(z_scores: pd.Series, cluster_risk: dict) -> str:
    """Compose a short human-readable cluster name from its top z-score driver
    + dominant risk tier."""
    top_feat = z_scores.abs().sort_values(ascending=False).index[0]
    sign = "high" if z_scores[top_feat] > 0 else "low"
    risk_tier = max(cluster_risk, key=cluster_risk.get)
    return f"{sign}_{top_feat}__{risk_tier}_dominant"


def main() -> None:
    MODELS_DIR.mkdir(exist_ok=True, parents=True)
    train_df, holdouts = build_dataset()

    X_all_eng = engineer_features(train_df.to_dict(orient="records"))
    X = _select(X_all_eng)
    print(f"Clustering on {len(X)} scenarios × {X.shape[1]} features")

    # Split for honest cluster-quality metrics
    X_fit, X_test = train_test_split(X, test_size=0.20, random_state=42)

    scaler = StandardScaler()
    X_fit_s = scaler.fit_transform(X_fit)
    X_test_s = scaler.transform(X_test)

    km = KMeans(n_clusters=N_CLUSTERS, random_state=42, n_init=10)
    km.fit(X_fit_s)

    # Validation on the held-out test split (cluster assignments via predict)
    test_labels = km.predict(X_test_s)
    sil = float(silhouette_score(X_test_s, test_labels))
    ch = float(calinski_harabasz_score(X_test_s, test_labels))
    db = float(davies_bouldin_score(X_test_s, test_labels))
    print(f"Holdout cluster validity: silhouette={sil:.4f}  CH={ch:.1f}  DB={db:.4f}")

    # Cluster profiles built on the full transformed dataset
    X_all_s = scaler.transform(X)
    all_labels = km.predict(X_all_s)
    train_df_l = train_df.assign(cluster=all_labels)

    global_means = X.mean()
    global_stds = X.std().replace(0, 1.0)

    profiles: list[dict] = []
    for cid in range(N_CLUSTERS):
        members = train_df_l[train_df_l["cluster"] == cid]
        if len(members) == 0:
            continue
        member_X = X.iloc[members.index]
        z = (member_X.mean() - global_means) / global_stds
        top_drivers = z.abs().sort_values(ascending=False).head(5)
        risk_dist = members["risk_level"].value_counts(normalize=True).to_dict()
        risk_tier = max(risk_dist, key=risk_dist.get)
        cluster_name = _auto_name(z, {k: v for k, v in risk_dist.items()})
        scenario_type_top = (
            members["scenario_type"].value_counts().head(3).to_dict()
            if "scenario_type" in members
            else {}
        )
        region_dist = members["region"].value_counts(normalize=True).to_dict() if "region" in members else {}
        gov_top = members["governorate"].value_counts().head(5).to_dict() if "governorate" in members else {}

        profiles.append({
            "cluster_id": cid,
            "name": cluster_name,
            "size": int(len(members)),
            "size_fraction": float(len(members) / len(train_df_l)),
            "dominant_risk_level": risk_tier,
            "risk_level_distribution": {k: float(v) for k, v in risk_dist.items()},
            "dominant_drivers": [
                {"feature": f, "z_score": float(z[f]), "mean": float(member_X[f].mean())}
                for f in top_drivers.index
            ],
            "top_scenario_types": {k: int(v) for k, v in scenario_type_top.items()},
            "region_distribution": {k: float(v) for k, v in region_dist.items()},
            "top_governorates": {k: int(v) for k, v in gov_top.items()},
        })

    # Per-archetype cluster purity in the holdouts
    holdout_purity: dict[str, dict] = {}
    for name, df in holdouts.items():
        df_X = _select(engineer_features(df.to_dict(orient="records")))
        lbls = km.predict(scaler.transform(df_X))
        counts = pd.Series(lbls).value_counts(normalize=True).to_dict()
        # purity = mass on dominant cluster
        dominant = max(counts, key=counts.get)
        holdout_purity[name] = {
            "dominant_cluster": int(dominant),
            "dominant_cluster_fraction": float(counts[dominant]),
            "cluster_distribution": {int(k): float(v) for k, v in counts.items()},
        }
        print(f"  {name:38s} dominant_cluster={int(dominant)}  fraction={counts[dominant]:.3f}")

    joblib.dump({"kmeans": km, "scaler": scaler, "feature_cols": list(X.columns)},
                MODELS_DIR / "scenario_clusters.pkl")
    joblib.dump(profiles, MODELS_DIR / "scenario_cluster_profiles.pkl")

    summary = {
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "training_data_type": TRAINING_DATA_TYPE,
        "ground_truth_source": "unsupervised over scenario_generator outputs (no labels)",
        "validated_on_real_world_data": False,
        "validation_method": "holdout silhouette / CH / DB + per-archetype cluster purity",
        "scenario_scope": SCENARIO_SCOPE,
        "intended_use": (
            "Auto-discover risk profiles among scenarios and governorates. "
            "Used to find similar scenarios for case-based reasoning and to "
            "explain which physical drivers separate one operational state "
            "from another."
        ),
        "limitations": [
            "Cluster count fixed at 6; the right number depends on use case.",
            "KMeans assumes spherical clusters in standardized space; "
            "GMM would better capture overlapping populations.",
            "Cluster names are auto-generated from z-scores and may need "
            "human review before being displayed.",
        ],
        "trained_on": datetime.now().isoformat(timespec="seconds"),
        "training_samples": int(len(X_fit)),
        "test_samples": int(len(X_test)),
        "n_clusters": N_CLUSTERS,
        "feature_cols": list(X.columns),
        "validity_metrics": {
            "silhouette_holdout": sil,
            "calinski_harabasz_holdout": ch,
            "davies_bouldin_holdout": db,
        },
        "profiles": profiles,
        "scenario_holdout_purity": holdout_purity,
    }
    merge_metrics(METRICS_PATH, {"scenario_clusters": summary})

    print("\nCluster profiles:")
    for p in profiles:
        drivers = ", ".join(f"{d['feature']}({d['z_score']:+.2f})" for d in p['dominant_drivers'][:3])
        print(f"  #{p['cluster_id']} [{p['name']}] n={p['size']} risk={p['dominant_risk_level']} drivers: {drivers}")
    print(f"\nSaved clusters → {MODELS_DIR}")


if __name__ == "__main__":
    main()
