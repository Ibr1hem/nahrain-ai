"""Print stored model metrics."""
import json
from pathlib import Path

METRICS_PATH = Path(__file__).parent / "trained_models" / "metrics.json"


def main():
    if not METRICS_PATH.exists():
        print(f"❌ No metrics found at {METRICS_PATH}")
        print("   Run train_regression.py / train_classification.py / train_prophet.py / train_anomaly.py first.")
        return
    metrics = json.loads(METRICS_PATH.read_text())
    print(json.dumps(metrics, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
