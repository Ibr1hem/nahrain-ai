"""Present-day ratings should follow each governorate's recorded water balance."""
from pathlib import Path

import numpy as np
import pytest

from ml.scenario_generator import generate_scenarios
from services.baseline_conditions import baseline_conditions_for
from services.data_loader import data_loader
from services.ml_predictor import _conditions_to_scenario, ml_predictor
from services.water_balance import (
    RISK_BIN_DANGER,
    RISK_BIN_WARNING,
    calculate_governorate_balance,
    simulate_scenario,
)


def setup_module(module):
    data_loader.load_all()
    ml_predictor.load()


def _governorates():
    return data_loader.governorates_by_id.values()


def test_baseline_uses_recorded_supply():
    for gov in _governorates():
        conditions = baseline_conditions_for(gov)
        assert conditions["supply_mcm"] == gov["estimated_supply_mcm_year"]
        assert conditions["demand_mcm"] == gov["estimated_demand_mcm_year"]


def test_simulation_matches_recorded_status():
    for gov in _governorates():
        scenario = _conditions_to_scenario(gov["id"], baseline_conditions_for(gov))
        assert simulate_scenario(scenario)["risk_level"] == gov["status"], gov["id"]


def test_model_never_rates_recorded_danger_as_safe():
    if ml_predictor.risk_model is None:
        pytest.skip("Classifier not trained")
    for gov in _governorates():
        predicted = ml_predictor.predict_risk(gov["id"], baseline_conditions_for(gov))["risk_level"]
        if gov["status"] == "danger":
            assert predicted == "danger", gov["id"]


def test_normal_scenarios_reproduce_recorded_balance():
    rows = generate_scenarios(6000, scenario_type="normal", seed=3)
    for gov in _governorates():
        ratios = [r["supply_mcm"] / r["demand_mcm"] for r in rows if r["governorate"] == gov["id"]]
        recorded = gov["estimated_supply_mcm_year"] / gov["estimated_demand_mcm_year"]
        assert np.mean(ratios) == pytest.approx(recorded, rel=0.1), gov["id"]


def test_less_supply_never_lowers_the_score():
    gov = data_loader.get_governorate("baghdad")
    scenario = _conditions_to_scenario("baghdad", baseline_conditions_for(gov))
    scores = [
        simulate_scenario({**scenario, "supply_mcm": scenario["supply_mcm"] * k})["criticality_score"]
        for k in (1.0, 0.9, 0.8, 0.6, 0.4)
    ]
    assert scores == sorted(scores)


_TODAY = {
    "turkey_reduction": 0,
    "iran_reduction": 0,
    "rainfall_change": 0,
    "demand_change": 0,
    "quality_change": 0,
    "dam_fill_initial": 70,
}


def test_what_if_with_no_changes_matches_the_data():
    for gov in _governorates():
        result = calculate_governorate_balance(gov, _TODAY, season=2)
        assert result["status"] == gov["status"], gov["id"]
        assert result["supply_mcm"] == pytest.approx(gov["estimated_supply_mcm_year"], abs=1)
        assert result["water_quality_index"] == gov["water_quality_index_0_100"]


@pytest.mark.parametrize(
    "setting,values",
    [
        ("turkey_reduction", (0, 15, 30, 50)),
        ("iran_reduction", (0, 15, 30, 50)),
        ("rainfall_change", (30, 0, -30, -60)),
        ("demand_change", (-30, 0, 25, 50)),
        ("quality_change", (0, -10, -20, -30)),
        ("dam_fill_initial", (100, 70, 50, 30)),
    ],
)
def test_worse_settings_never_improve_a_governorate(setting, values):
    order = {"safe": 0, "warning": 1, "danger": 2}
    for gov in _governorates():
        ranks, shortages = [], []
        for value in values:
            result = calculate_governorate_balance(gov, {**_TODAY, setting: value}, season=2)
            ranks.append(order[result["status"]])
            shortages.append(result["deficit_pct"])
        assert ranks == sorted(ranks), (gov["id"], ranks)
        assert shortages == sorted(shortages), (gov["id"], shortages)


def test_app_uses_the_same_cut_offs():
    source = (Path(__file__).parents[2] / "mobile/src/config/risk.js").read_text()
    assert f"RISK_WARNING = {RISK_BIN_WARNING};" in source
    assert f"RISK_DANGER = {RISK_BIN_DANGER};" in source
