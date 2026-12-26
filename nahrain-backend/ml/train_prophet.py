"""Train flow forecaster models for Tigris and Euphrates.

Originally designed around Prophet; switched to a lightweight scikit-learn
seasonal model because Prophet's bundled CmdStan 2.33.1 will not compile on
recent macOS toolchains. The persisted artifact exposes the same `predict`
contract used by the inference service.

Training history is synthesized from base flows + seasonal/trend/drought
components. Replace `generate_synthetic_flow_history` with USGS / Iraqi MoWR
data when available.
"""
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ml.forecaster import SeasonalForecaster

MODELS_DIR = Path(__file__).parent / "trained_models"


def generate_synthetic_flow_history(river: str, years: int = 10) -> pd.DataFrame:
    np.random.seed(42 if river == "tigris" else 43)

    base_flow = 2500 if river == "tigris" else 700
    dates = pd.date_range(end="2026-01-01", periods=365 * years, freq="D")

    n = len(dates)
    day_of_year = dates.dayofyear.values

    seasonal = np.cos((day_of_year - 60) * 2 * np.pi / 365) * (base_flow * 0.4)
    trend = -np.arange(n) * (base_flow * 0.00002)

    drought = np.zeros(n)
    for _ in range(5):
        start = np.random.randint(0, n - 90)
        drought[start : start + 90] -= base_flow * 0.3

    noise = np.random.normal(0, base_flow * 0.05, n)

    flow = base_flow + seasonal + trend + drought + noise
    flow = np.maximum(flow, base_flow * 0.1)

    return pd.DataFrame({"ds": dates, "y": flow})


def train_river(river: str) -> dict:
    print(f"\n🌊 Training forecaster for {river}...")

    df = generate_synthetic_flow_history(river)

    model = SeasonalForecaster(alpha=1.0)
    model.fit(df)

    # Evaluate on last 90 days using only the prior history
    split = len(df) - 90
    train_df = df.iloc[:split].copy()
    test_df = df.iloc[split:].copy()
    eval_model = SeasonalForecaster(alpha=1.0).fit(train_df)
    pred = eval_model.predict(test_df[["ds"]])
    mae = float(np.mean(np.abs(test_df["y"].values - pred["yhat"].values)))
    mean_flow = float(df["y"].mean())

    print(f"   MAE (90-day holdout): {mae:.2f} m³/s")
    print(f"   Mean flow: {mean_flow:.2f} m³/s")
    print(f"   Error %: {(mae / mean_flow) * 100:.1f}%")

    output = MODELS_DIR / f"{river}_flow_prophet.pkl"
    joblib.dump(model, output)
    print(f"   💾 Saved: {output}")

    return {"river": river, "mae": mae, "mean_flow": mean_flow}


def main():
    MODELS_DIR.mkdir(exist_ok=True, parents=True)

    results = []
    for river in ["tigris", "euphrates"]:
        results.append(train_river(river))

    path = MODELS_DIR / "metrics.json"
    existing = {}
    if path.exists():
        try:
            existing = json.loads(path.read_text())
        except json.JSONDecodeError:
            existing = {}
    existing["flow_forecasters"] = {r["river"]: r for r in results}
    path.write_text(json.dumps(existing, indent=2))

    print("\n✅ All forecaster models trained")


if __name__ == "__main__":
    main()
