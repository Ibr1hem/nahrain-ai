"""Synthetic scenario generator for the Nahrain water-risk digital twin.

Each scenario is a self-contained snapshot of plausible hydrological,
demographic, and geopolitical conditions for an Iraqi governorate. Internal
relationships are modeled explicitly (not sampled independently) so that the
resulting dataset reflects real-world physics: e.g. summer raises temperature
and demand, upstream cuts lower river flow, salinity dominates the delta.

The generator is the *input* side of the digital twin. Ground truth is
produced separately by `services.water_balance.simulate_scenario`.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

import numpy as np

from config import BASE_TIGRIS_FLOW_M3S, BASE_EUPHRATES_FLOW_M3S, DATA_DIR

# Scenario archetypes used both for in-distribution training mix and for the
# held-out evaluation buckets.  Keep these names stable — the evaluator and
# the metadata reporter both reference them.
SCENARIO_TYPES = (
    "normal",
    "extreme_drought",
    "upstream_shock",
    "low_dam_storage",
    "southern_salinity",
    "combined_crisis",
    "boundary",  # threshold-near scenarios for boundary-behavior training
)

# Default mix for training. Weights deliberately over-sample stressed states
# so the classifier sees enough warning/danger examples even in the train set.
# `boundary` is over-represented to give the classifier dense coverage of the
# safe<->warning and warning<->danger transition zones, which is where errors
# are most costly operationally.
DEFAULT_MIX = {
    "normal": 0.28,
    "extreme_drought": 0.12,
    "upstream_shock": 0.12,
    "low_dam_storage": 0.10,
    "southern_salinity": 0.10,
    "combined_crisis": 0.13,
    "boundary": 0.15,
}

# Stress-test groups — separate from training archetypes; used only by the
# holdout evaluator. Each one targets a specific failure mode the operational
# user named as load-bearing.
STRESS_TEST_GROUPS = (
    "stress_unseen_combined_crisis",
    "stress_extreme_low_rain_high_demand",
    "stress_sudden_upstream_shock",
    "stress_high_salinity_low_flow",
    "stress_high_demand_low_dam",
)


@dataclass(frozen=True)
class GovernorateProfile:
    gov_id: str
    region: str  # upstream | midstream | downstream | delta
    base_demand_mcm: float
    base_supply_mcm: float
    base_quality: int
    salinity_risk: str  # low | medium | high | critical
    iran_dependent: bool
    depends_tigris: bool
    depends_euphrates: bool
    population_thousands: float


def _normalize_region(raw: str) -> str:
    if not raw:
        return "midstream"
    base = raw.lower().split("_")[0]
    return base if base in {"upstream", "midstream", "downstream", "delta"} else "midstream"


def load_governorate_profiles(path: Path | None = None) -> list[GovernorateProfile]:
    path = path or DATA_DIR / "governorates.json"
    with path.open("r", encoding="utf-8") as fh:
        payload = json.load(fh)
    profiles: list[GovernorateProfile] = []
    for g in payload.get("governorates", []):
        sources = str(g.get("main_water_sources", []))
        profiles.append(
            GovernorateProfile(
                gov_id=g["id"],
                region=_normalize_region(g.get("upstream_downstream", "midstream")),
                base_demand_mcm=float(g.get("estimated_demand_mcm_year", 1200)),
                base_supply_mcm=float(
                    g.get("estimated_supply_mcm_year", g.get("estimated_demand_mcm_year", 1200))
                ),
                base_quality=int(g.get("water_quality_index_0_100", 60)),
                salinity_risk=str(g.get("salinity_risk", "low")),
                iran_dependent=g["id"] in {"diyala", "wasit", "maysan", "basra"},
                depends_tigris="Tigris" in sources,
                depends_euphrates="Euphrates" in sources,
                population_thousands=float(g.get("population_estimate", 1_500_000)) / 1000.0,
            )
        )
    return profiles


_REGION_RAINFALL_BASE_MM = {"upstream": 600, "midstream": 250, "downstream": 130, "delta": 90}
_REGION_TEMP_BASE_C = {"upstream": 18.0, "midstream": 24.0, "downstream": 28.0, "delta": 30.0}
_SEASON_TEMP_DELTA = {1: -6.0, 2: 1.0, 3: 12.0, 4: 3.0}
_SEASON_RAIN_FACTOR = {1: 1.6, 2: 1.0, 3: 0.05, 4: 0.5}
_SEASON_DEMAND_FACTOR = {1: 0.75, 2: 1.0, 3: 1.55, 4: 1.05}
_SALINITY_BASE = {"low": 10.0, "medium": 30.0, "high": 55.0, "critical": 80.0}


# Calm present-day conditions, matching services.baseline_conditions.
_REFERENCE_DAM_FILL = {"upstream": 75.0, "midstream": 70.0, "downstream": 60.0, "delta": 55.0}
_REFERENCE_TURKEY_CUT = 7.0
_REFERENCE_IRAN_CUT = 5.0


def _supply_factor(
    profile: GovernorateProfile,
    tigris_share: float,
    euphrates_share: float,
    iran_cut: float,
    dam_fill: float,
    rain_share: float,
) -> float:
    """Relative supply from rivers, dams and rain (unitless)."""
    river = 0.0
    if profile.depends_tigris:
        river += 0.5 * tigris_share
    if profile.depends_euphrates:
        river += 0.5 * euphrates_share
    if not (profile.depends_tigris or profile.depends_euphrates):
        river += 0.5  # groundwater / tributaries baseline
    iran_term = 1 - (iran_cut / 100.0) if profile.iran_dependent else 1.0
    return river * iran_term + 0.20 * (dam_fill / 100.0) + 0.10 * rain_share


def reference_supply_factor(profile: GovernorateProfile) -> float:
    """Supply factor under calm present-day conditions.

    Dividing by this makes calm conditions reproduce each governorate's
    recorded supply, so scenarios are changes from today's estimate.
    """
    return _supply_factor(
        profile,
        tigris_share=1 - _REFERENCE_TURKEY_CUT / 100.0,
        euphrates_share=1 - _REFERENCE_TURKEY_CUT / 110.0,
        iran_cut=_REFERENCE_IRAN_CUT,
        dam_fill=_REFERENCE_DAM_FILL[profile.region],
        rain_share=1.0,
    )


def _draw_scenario(
    rng: np.random.Generator,
    profile: GovernorateProfile,
    season: int,
    scenario_type: str,
) -> dict[str, Any]:
    """Generate a single scenario row for one governorate / season / archetype.

    Relationships kept physical:
    - upstream regions get more rainfall; summer is dry everywhere
    - tigris/euphrates flow scales with upstream rainfall and inversely with
      Turkey reductions; only relevant rivers feed each governorate
    - population_pressure drives demand; agriculture_pressure amplifies summer
    - salinity_pressure dominates the delta and is amplified by low flow
    """
    region = profile.region

    # --- exogenous shocks per archetype ---------------------------------
    if scenario_type == "extreme_drought":
        turkey_cut = rng.uniform(30, 60)
        iran_cut = rng.uniform(20, 50) if profile.iran_dependent else rng.uniform(0, 15)
        rain_mult = rng.uniform(0.1, 0.35)
        dam_fill = rng.uniform(15, 35)
    elif scenario_type == "upstream_shock":
        turkey_cut = rng.uniform(45, 75)
        iran_cut = rng.uniform(40, 70) if profile.iran_dependent else rng.uniform(0, 10)
        rain_mult = rng.uniform(0.6, 1.1)
        dam_fill = rng.uniform(30, 70)
    elif scenario_type == "low_dam_storage":
        # Wider dam_fill range (5..55) so the archetype produces a meaningful
        # mix of warning and danger rather than collapsing onto a single class.
        turkey_cut = rng.uniform(5, 35)
        iran_cut = rng.uniform(0, 25) if profile.iran_dependent else rng.uniform(0, 10)
        rain_mult = rng.uniform(0.5, 1.0)
        dam_fill = rng.uniform(5, 55)
    elif scenario_type == "southern_salinity":
        turkey_cut = rng.uniform(15, 35)
        iran_cut = rng.uniform(10, 30) if profile.iran_dependent else rng.uniform(0, 15)
        rain_mult = rng.uniform(0.4, 0.9)
        dam_fill = rng.uniform(30, 60)
    elif scenario_type == "combined_crisis":
        turkey_cut = rng.uniform(40, 80)
        iran_cut = rng.uniform(30, 70) if profile.iran_dependent else rng.uniform(0, 20)
        rain_mult = rng.uniform(0.05, 0.3)
        dam_fill = rng.uniform(5, 25)
    elif scenario_type == "boundary":
        # Mild-to-moderate stressors aimed at the safe<->warning<->danger
        # transition. Post-filtered downstream by `generate_boundary_scenarios`
        # to retain only those whose simulated criticality lands near a bin.
        turkey_cut = rng.uniform(0, 25)
        iran_cut = rng.uniform(0, 15) if profile.iran_dependent else rng.uniform(0, 8)
        rain_mult = rng.uniform(0.7, 1.1)
        dam_fill = rng.uniform(40, 80)
    # --- stress-test only (never appear in training mix) ---------------
    elif scenario_type == "stress_unseen_combined_crisis":
        turkey_cut = rng.uniform(55, 90)
        iran_cut = rng.uniform(45, 80) if profile.iran_dependent else rng.uniform(0, 25)
        rain_mult = rng.uniform(0.02, 0.20)
        dam_fill = rng.uniform(3, 18)
    elif scenario_type == "stress_extreme_low_rain_high_demand":
        turkey_cut = rng.uniform(20, 40)
        iran_cut = rng.uniform(10, 30) if profile.iran_dependent else rng.uniform(0, 15)
        rain_mult = rng.uniform(0.0, 0.20)
        dam_fill = rng.uniform(35, 75)
    elif scenario_type == "stress_sudden_upstream_shock":
        turkey_cut = rng.uniform(75, 95)
        iran_cut = rng.uniform(50, 85) if profile.iran_dependent else rng.uniform(0, 20)
        rain_mult = rng.uniform(0.5, 1.1)
        dam_fill = rng.uniform(40, 75)
    elif scenario_type == "stress_high_salinity_low_flow":
        turkey_cut = rng.uniform(35, 65)
        iran_cut = rng.uniform(25, 55) if profile.iran_dependent else rng.uniform(0, 20)
        rain_mult = rng.uniform(0.3, 0.7)
        dam_fill = rng.uniform(25, 55)
    elif scenario_type == "stress_high_demand_low_dam":
        turkey_cut = rng.uniform(15, 40)
        iran_cut = rng.uniform(10, 30) if profile.iran_dependent else rng.uniform(0, 15)
        rain_mult = rng.uniform(0.4, 0.9)
        dam_fill = rng.uniform(3, 20)
    else:  # normal
        turkey_cut = rng.uniform(0, 15)
        iran_cut = rng.uniform(0, 10) if profile.iran_dependent else rng.uniform(0, 5)
        rain_mult = rng.uniform(0.85, 1.25)
        dam_fill = rng.uniform(55, 90)

    # --- weather --------------------------------------------------------
    base_mm = _REGION_RAINFALL_BASE_MM[region]
    rainfall_mm = max(
        0.0,
        rng.normal(base_mm * _SEASON_RAIN_FACTOR[season] * rain_mult, base_mm * 0.15),
    )
    temperature_c = (
        _REGION_TEMP_BASE_C[region]
        + _SEASON_TEMP_DELTA[season]
        + rng.normal(0, 2.0)
    )

    # --- river flow -----------------------------------------------------
    # Upstream rainfall drives the rivers; Turkey cut applies multiplicatively.
    upstream_rain_factor = 0.6 + 0.4 * (rain_mult if season != 3 else min(1.0, rain_mult * 1.5))
    flow_noise = rng.normal(1.0, 0.07)
    tigris_flow = (
        BASE_TIGRIS_FLOW_M3S * upstream_rain_factor * (1 - turkey_cut / 100.0) * flow_noise
    )
    euphrates_flow = (
        BASE_EUPHRATES_FLOW_M3S * upstream_rain_factor * (1 - turkey_cut / 110.0) * rng.normal(1.0, 0.08)
    )
    tigris_flow = max(200.0, tigris_flow)
    euphrates_flow = max(80.0, euphrates_flow)

    # --- pressures ------------------------------------------------------
    # Population pressure is gov-relative load (0..1ish); larger governorates
    # are higher on average but with seasonal/random jitter.
    pop_pressure_base = min(1.2, profile.population_thousands / 4000.0)
    population_pressure = float(
        np.clip(pop_pressure_base + rng.normal(0, 0.08), 0.05, 1.5)
    )
    agriculture_pressure = float(
        np.clip(
            (0.6 if region in {"midstream", "downstream"} else 0.4)
            * _SEASON_DEMAND_FACTOR[season]
            + rng.normal(0, 0.12),
            0.05,
            1.5,
        )
    )
    # Stress groups that explicitly demand "high demand" need their pressure
    # signals lifted; otherwise the archetype name doesn't match the data.
    if scenario_type in {"stress_extreme_low_rain_high_demand", "stress_high_demand_low_dam"}:
        population_pressure = float(np.clip(population_pressure + rng.uniform(0.25, 0.55), 0.05, 1.6))
        agriculture_pressure = float(np.clip(agriculture_pressure + rng.uniform(0.30, 0.65), 0.05, 1.6))

    # --- demand & supply -----------------------------------------------
    demand_mcm = (
        profile.base_demand_mcm
        * _SEASON_DEMAND_FACTOR[season]
        * (0.7 + 0.6 * population_pressure)
        * (0.85 + 0.4 * agriculture_pressure)
        * rng.normal(1.0, 0.05)
    )
    # Supply is a soft function of the relevant rivers, dam storage, and rainfall.
    supply_factor = _supply_factor(
        profile,
        tigris_share=tigris_flow / BASE_TIGRIS_FLOW_M3S,
        euphrates_share=euphrates_flow / BASE_EUPHRATES_FLOW_M3S,
        iran_cut=iran_cut,
        dam_fill=dam_fill,
        rain_share=rainfall_mm / max(1.0, base_mm),
    )
    supply_factor = float(np.clip(supply_factor + rng.normal(0, 0.04), 0.15, 1.4))
    # Anchored to the governorate's recorded supply/demand balance.
    recorded_balance = profile.base_supply_mcm / max(1.0, profile.base_demand_mcm)
    supply_mcm = (
        demand_mcm * recorded_balance * supply_factor / reference_supply_factor(profile)
    )

    # --- quality & salinity --------------------------------------------
    flow_strain = (turkey_cut + (iran_cut if profile.iran_dependent else 0)) / 100.0
    base_quality = profile.base_quality
    quality_drop = flow_strain * (15 if region == "delta" else 10 if region == "downstream" else 6)
    rain_boost = (rainfall_mm / max(1.0, base_mm) - 1.0) * 4.0
    water_quality_index = float(
        np.clip(base_quality - quality_drop + rain_boost + rng.normal(0, 3.0), 5, 100)
    )

    salinity_pressure = float(
        np.clip(
            _SALINITY_BASE[profile.salinity_risk]
            + 25.0 * flow_strain
            + (10.0 if scenario_type == "southern_salinity" and region in {"downstream", "delta"} else 0.0)
            + (20.0 if scenario_type == "stress_high_salinity_low_flow" else 0.0)
            - 0.05 * (rainfall_mm - base_mm)
            + rng.normal(0, 4.0),
            0,
            100,
        )
    )

    external_dependency_score = float(
        np.clip(
            0.45 * (1 if profile.depends_tigris else 0)
            + 0.35 * (1 if profile.depends_euphrates else 0)
            + 0.35 * (1 if profile.iran_dependent else 0)
            + {"upstream": -0.1, "midstream": 0.0, "downstream": 0.15, "delta": 0.25}[region]
            + rng.normal(0, 0.04),
            0.05,
            1.2,
        )
    )

    return {
        "governorate": profile.gov_id,
        "region": region,
        "season": int(season),
        "rainfall_mm": round(float(rainfall_mm), 2),
        "temperature_c": round(float(temperature_c), 2),
        "tigris_flow_m3s": round(float(tigris_flow), 2),
        "euphrates_flow_m3s": round(float(euphrates_flow), 2),
        "dam_fill_percent": round(float(dam_fill), 2),
        "upstream_reduction_turkey_pct": round(float(turkey_cut), 2),
        "upstream_reduction_iran_pct": round(float(iran_cut), 2),
        "population_pressure": round(float(population_pressure), 4),
        "agriculture_pressure": round(float(agriculture_pressure), 4),
        "demand_mcm": round(float(demand_mcm), 2),
        "supply_mcm": round(float(supply_mcm), 2),
        "water_quality_index": round(float(water_quality_index), 2),
        "salinity_pressure": round(float(salinity_pressure), 2),
        "external_dependency_score": round(float(external_dependency_score), 4),
        "scenario_type": scenario_type,
    }


def generate_scenarios(
    n: int,
    *,
    mix: dict[str, float] | None = None,
    seed: int = 1337,
    profiles: list[GovernorateProfile] | None = None,
    scenario_type: str | None = None,
) -> list[dict[str, Any]]:
    """Sample `n` scenarios.

    `mix` is a {scenario_type: weight} dict used when `scenario_type` is None;
    pass a single `scenario_type` to draw `n` scenarios all of that archetype
    (used by the holdout evaluator).
    """
    rng = np.random.default_rng(seed)
    profiles = profiles or load_governorate_profiles()
    if not profiles:
        raise RuntimeError("No governorate profiles loaded; check data/governorates.json")

    if scenario_type is not None:
        types = np.array([scenario_type] * n, dtype=object)
    else:
        weights = mix or DEFAULT_MIX
        keys = list(weights.keys())
        probs = np.array([weights[k] for k in keys], dtype=float)
        probs = probs / probs.sum()
        types = rng.choice(keys, size=n, p=probs)

    rows: list[dict[str, Any]] = []
    for stype in types:
        profile = profiles[rng.integers(0, len(profiles))]
        season = int(rng.integers(1, 5))
        rows.append(_draw_scenario(rng, profile, season, str(stype)))
    return rows


def iter_holdout_groups(
    *,
    per_group: int = 400,
    seed: int = 9001,
    profiles: list[GovernorateProfile] | None = None,
) -> Iterator[tuple[str, list[dict[str, Any]]]]:
    """Yield (group_name, scenarios) for each held-out archetype + stress group.

    Each group is drawn with its own RNG offset so groups are independent.
    Archetypes are listed first so dashboards group them naturally, followed
    by the operator-defined stress-test scenarios.
    """
    profiles = profiles or load_governorate_profiles()
    all_groups = list(SCENARIO_TYPES) + list(STRESS_TEST_GROUPS)
    for i, stype in enumerate(all_groups):
        rows = generate_scenarios(
            per_group,
            scenario_type=stype,
            seed=seed + i * 1009,
            profiles=profiles,
        )
        yield stype, rows


def generate_boundary_scenarios(
    n: int,
    *,
    seed: int = 7777,
    profiles: list[GovernorateProfile] | None = None,
    band: float = 0.06,
    oversample: int = 6,
) -> list[dict[str, Any]]:
    """Draw `n` scenarios whose simulated criticality_score lands near a bin
    threshold (warning or danger boundary, ±`band`).

    This is post-filtered because we don't know criticality until we run the
    simulator. `oversample` controls how many raw `boundary` scenarios we
    draw per kept row.
    """
    # Local import to avoid a cycle at module load time.
    from services.water_balance import (
        RISK_BIN_DANGER,
        RISK_BIN_WARNING,
        simulate_scenario,
    )

    profiles = profiles or load_governorate_profiles()
    raw = generate_scenarios(
        n * oversample,
        scenario_type="boundary",
        seed=seed,
        profiles=profiles,
    )
    kept: list[dict[str, Any]] = []
    for row in raw:
        crit = simulate_scenario(row)["criticality_score"]
        if abs(crit - RISK_BIN_WARNING) <= band or abs(crit - RISK_BIN_DANGER) <= band:
            kept.append(row)
            if len(kept) >= n:
                break
    return kept


if __name__ == "__main__":
    sample = generate_scenarios(5, seed=0)
    for r in sample:
        print(r)
