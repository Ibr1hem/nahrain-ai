"""Build / cache the synthetic training dataset for the digital twin.

Produces a single parquet/csv on disk that both the regression and the
classification trainers consume, so they see *exactly* the same rows. This
matters: if you regenerated the data per script the regressors and classifier
would disagree on what "the same scenario" means.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from ml.scenario_generator import (
    DEFAULT_MIX,
    SCENARIO_TYPES,
    STRESS_TEST_GROUPS,
    generate_boundary_scenarios,
    generate_scenarios,
    iter_holdout_groups,
    load_governorate_profiles,
)
from services.water_balance import simulate_scenario

DATASET_DIR = Path(__file__).parent / "data"
TRAIN_PATH = DATASET_DIR / "scenarios_train.csv"
HOLDOUT_PATH = DATASET_DIR / "scenarios_holdouts.csv"
META_PATH = DATASET_DIR / "scenarios_meta.json"

DEFAULT_TRAIN_N = 20_000
DEFAULT_HOLDOUT_PER_GROUP = 600


def _simulate_rows(rows: list[dict]) -> pd.DataFrame:
    """Run each scenario through the physics simulator and join inputs+outputs."""
    inputs = pd.DataFrame(rows)
    outputs = pd.DataFrame([simulate_scenario(r) for r in rows])
    return pd.concat([inputs.reset_index(drop=True), outputs.reset_index(drop=True)], axis=1)


def build(
    train_n: int = DEFAULT_TRAIN_N,
    holdout_per_group: int = DEFAULT_HOLDOUT_PER_GROUP,
    seed: int = 1337,
    force: bool = False,
) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    DATASET_DIR.mkdir(exist_ok=True, parents=True)

    if not force and TRAIN_PATH.exists() and HOLDOUT_PATH.exists() and META_PATH.exists():
        meta = json.loads(META_PATH.read_text())
        if meta.get("train_n") == train_n and meta.get("holdout_per_group") == holdout_per_group and meta.get("seed") == seed:
            train_df = pd.read_csv(TRAIN_PATH)
            holdout_df = pd.read_csv(HOLDOUT_PATH)
            groups = {g: df.reset_index(drop=True) for g, df in holdout_df.groupby("scenario_type")}
            return train_df, groups

    profiles = load_governorate_profiles()
    print(f"Building training set: n={train_n} scenarios, mix={DEFAULT_MIX}")
    train_rows = generate_scenarios(train_n, seed=seed, profiles=profiles)

    # Inject a true-boundary slice that replaces the raw boundary rows with
    # post-filtered near-threshold ones. Without this the `boundary` archetype
    # name is aspirational; with it the model gets explicit transition-zone
    # supervision and warning recall improves.
    boundary_target = int(train_n * DEFAULT_MIX.get("boundary", 0.0))
    if boundary_target > 0:
        filtered = generate_boundary_scenarios(
            boundary_target, seed=seed + 5_000, profiles=profiles
        )
        # Replace the first N "boundary" rows in the draw with filtered ones.
        out: list[dict] = []
        repl = list(filtered)
        for row in train_rows:
            if row["scenario_type"] == "boundary" and repl:
                out.append(repl.pop(0))
            else:
                out.append(row)
        train_rows = out
        print(f"  injected {len(filtered)} threshold-near boundary rows")

    train_df = _simulate_rows(train_rows)
    train_df.to_csv(TRAIN_PATH, index=False)
    print(f"  saved {TRAIN_PATH} ({len(train_df)} rows)")

    print(f"Building holdouts: {holdout_per_group} per group")
    groups: dict[str, pd.DataFrame] = {}
    frames: list[pd.DataFrame] = []
    for name, rows in iter_holdout_groups(per_group=holdout_per_group, seed=seed + 10_000, profiles=profiles):
        df = _simulate_rows(rows)
        groups[name] = df
        frames.append(df)
        print(f"  {name}: {len(df)} rows, risk dist={df['risk_level'].value_counts().to_dict()}")
    holdout_df = pd.concat(frames, axis=0, ignore_index=True)
    holdout_df.to_csv(HOLDOUT_PATH, index=False)

    META_PATH.write_text(json.dumps({
        "train_n": train_n,
        "holdout_per_group": holdout_per_group,
        "seed": seed,
        "scenario_types": list(SCENARIO_TYPES),
        "stress_test_groups": list(STRESS_TEST_GROUPS),
        "training_mix": DEFAULT_MIX,
    }, indent=2))
    return train_df, groups


if __name__ == "__main__":
    train, holdouts = build(force=True)
    print("\ntrain risk dist:", train["risk_level"].value_counts().to_dict())
