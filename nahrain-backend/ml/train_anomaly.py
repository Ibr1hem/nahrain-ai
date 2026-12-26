"""Train Isolation Forest for water system anomaly detection."""
import json
from pathlib import Path

import joblib
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

MODELS_DIR = Path(__file__).parent / "trained_models"
DATA_PATH = Path(__file__).parent / "data" / "nahrain_ml_training_data.csv"


def main():
    MODELS_DIR.mkdir(exist_ok=True, parents=True)

    print("📊 Training Isolation Forest...")
    df = pd.read_csv(DATA_PATH)

    features = [
        "tigris_flow_m3s",
        "euphrates_flow_m3s",
        "dam_fill_percent",
        "rainfall_mm",
        "demand_mcm",
        "supply_mcm",
        "deficit_pct",
        "water_quality_index",
    ]

    X = df[features].values

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    model = IsolationForest(contamination=0.1, random_state=42, n_estimators=100)
    model.fit(X_scaled)

    predictions = model.predict(X_scaled)
    anomalies = int((predictions == -1).sum())
    print(f"   Detected {anomalies} anomalies ({anomalies/len(X)*100:.1f}%)")

    joblib.dump(
        {"model": model, "scaler": scaler, "features": features},
        MODELS_DIR / "anomaly_detector.pkl",
    )

    path = MODELS_DIR / "metrics.json"
    existing = {}
    if path.exists():
        try:
            existing = json.loads(path.read_text())
        except json.JSONDecodeError:
            existing = {}
    existing["anomaly_detector"] = {
        "model": "Isolation Forest",
        "contamination": 0.1,
        "n_estimators": 100,
        "features": features,
        "anomalies_in_training": anomalies,
    }
    path.write_text(json.dumps(existing, indent=2))

    print(f"💾 Saved: {MODELS_DIR / 'anomaly_detector.pkl'}")


if __name__ == "__main__":
    main()
