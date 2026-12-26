"""Build the dataset and train every model: `python -m ml.train_all`."""
import subprocess
import sys
import time

STEPS = (
    "dataset",
    "train_regression",
    "train_classification",
    "train_demand",
    "train_quality",
    "train_drought",
    "train_recommendations",
    "train_clustering",
    "train_anomaly_v2",
    "evaluate_holdouts",
    "leakage_audit",
    "model_cards",
    "train_prophet",
    "train_anomaly",
)


def main() -> None:
    for i, step in enumerate(STEPS, 1):
        print(f"[{i}/{len(STEPS)}] {step}", flush=True)
        started = time.time()
        result = subprocess.run([sys.executable, "-m", f"ml.{step}"])
        if result.returncode:
            sys.exit(f"{step} failed (exit code {result.returncode})")
        print(f"      done in {time.time() - started:.0f}s", flush=True)
    print("All models are trained.")


if __name__ == "__main__":
    main()
