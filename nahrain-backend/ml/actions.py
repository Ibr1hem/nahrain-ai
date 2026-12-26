"""Mitigation-action catalog for the recommendation model.

Each action is a deterministic transform of a scenario dict (returning a new
dict). The recommender trains on (scenario_features + one-hot action) →
expected reduction in criticality_score after re-simulating.

Actions are deliberately *physical*: they map to levers a water authority
could pull (demand reduction, dam release, salinity treatment, diplomatic
recovery of upstream flow). The recommender therefore ranks operational
options, not abstract knobs.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Action:
    id: str
    description: str
    apply: Callable[[dict[str, Any]], dict[str, Any]]


def _scale(s: dict[str, Any], key: str, factor: float, lo: float | None = None, hi: float | None = None) -> dict[str, Any]:
    out = dict(s)
    val = float(out[key]) * factor
    if lo is not None:
        val = max(lo, val)
    if hi is not None:
        val = min(hi, val)
    out[key] = val
    return out


def _shift(s: dict[str, Any], key: str, delta: float, lo: float | None = None, hi: float | None = None) -> dict[str, Any]:
    out = dict(s)
    val = float(out[key]) + delta
    if lo is not None:
        val = max(lo, val)
    if hi is not None:
        val = min(hi, val)
    out[key] = val
    return out


ACTION_CATALOG: tuple[Action, ...] = (
    Action(
        "demand_reduction_10",
        "Reduce overall demand by 10% (efficiency, tariffs, leakage repair)",
        lambda s: _scale(s, "demand_mcm", 0.90),
    ),
    Action(
        "demand_reduction_25",
        "Aggressive demand cut 25% (rationing + agricultural drawdown)",
        lambda s: _scale(s, "demand_mcm", 0.75),
    ),
    Action(
        "agriculture_pressure_cut_30",
        "Cut agriculture pressure 30% (fallowing, drip irrigation)",
        lambda s: _shift(_scale(s, "agriculture_pressure", 0.70, lo=0.05), "demand_mcm", 0.0),
    ),
    Action(
        "dam_release_increase_15",
        "Release additional reservoir storage (+15% supply, -10% dam fill)",
        lambda s: _scale(_shift(s, "dam_fill_percent", -10.0, lo=5.0), "supply_mcm", 1.15),
    ),
    Action(
        "diplomatic_turkey_recovery_10",
        "Negotiated 10pp recovery of Turkey upstream cut",
        lambda s: _shift(s, "upstream_reduction_turkey_pct", -10.0, lo=0.0),
    ),
    Action(
        "diplomatic_iran_recovery_10",
        "Negotiated 10pp recovery of Iran upstream cut",
        lambda s: _shift(s, "upstream_reduction_iran_pct", -10.0, lo=0.0),
    ),
    Action(
        "salinity_treatment_15",
        "Salinity treatment / brackish-water plants reduce salinity_pressure 15pts",
        lambda s: _shift(s, "salinity_pressure", -15.0, lo=0.0),
    ),
    Action(
        "groundwater_boost_10",
        "Augment supply 10% from licensed groundwater extraction",
        lambda s: _scale(s, "supply_mcm", 1.10),
    ),
    Action(
        "quality_improvement_10",
        "Upgrade WQI by 10 points (treatment plant capacity)",
        lambda s: _shift(s, "water_quality_index", 10.0, hi=100.0),
    ),
    Action(
        "no_action",
        "Baseline: take no action (sanity anchor for the ranker)",
        lambda s: dict(s),
    ),
)

ACTION_IDS: tuple[str, ...] = tuple(a.id for a in ACTION_CATALOG)
ACTION_BY_ID: dict[str, Action] = {a.id: a for a in ACTION_CATALOG}
