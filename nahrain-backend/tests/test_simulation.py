"""Water balance simulation tests."""
from fastapi.testclient import TestClient

from main import app
from services.data_loader import data_loader
from services.water_balance import (
    calculate_governorate_balance,
    calculate_river_flows,
)


def setup_module(module):
    data_loader.load_all()


def test_normal_year_balance():
    gov = data_loader.get_governorate("baghdad")
    params = {
        "turkey_reduction": 0,
        "iran_reduction": 0,
        "rainfall_change": 0,
        "demand_change": 0,
        "quality_change": 0,
        "dam_fill_initial": 75,
    }
    result = calculate_governorate_balance(gov, params, season=2)
    assert result["status"] in {"safe", "warning"}
    assert result["supply_mcm"] > 0


def test_drought_pushes_basra_to_danger():
    gov = data_loader.get_governorate("basra")
    params = {
        "turkey_reduction": 40,
        "iran_reduction": 30,
        "rainfall_change": -50,
        "demand_change": 5,
        "quality_change": -10,
        "dam_fill_initial": 40,
    }
    result = calculate_governorate_balance(gov, params, season=3)
    assert result["status"] == "danger"
    assert result["deficit_pct"] > 0


def test_river_flows_react_to_turkey_cut():
    flows = calculate_river_flows(
        {
            "turkey_reduction": 30,
            "iran_reduction": 0,
            "rainfall_change": 0,
            "demand_change": 0,
            "quality_change": 0,
            "dam_fill_initial": 70,
        }
    )
    assert flows["tigris"]["change_pct"] < 0
    assert flows["euphrates"]["change_pct"] < 0


def test_websocket_simulate_update():
    client = TestClient(app)
    with client.websocket_connect("/ws/simulate") as ws:
        ws.send_json(
            {
                "type": "update",
                "params": {
                    "turkey_reduction": 20,
                    "iran_reduction": 10,
                    "rainfall_change": -10,
                    "demand_change": 0,
                    "quality_change": -5,
                    "dam_fill_initial": 60,
                },
            }
        )
        data = ws.receive_json()
        assert data["type"] == "simulation_result"
        assert "governorates" in data
        assert "rivers" in data
        assert len(data["governorates"]) == 18


def test_websocket_load_scenario():
    client = TestClient(app)
    with client.websocket_connect("/ws/simulate") as ws:
        ws.send_json({"type": "load_scenario", "scenario_id": "drought_2025"})
        data = ws.receive_json()
        assert data["type"] == "simulation_result"
        assert data["scenario_id"] == "drought_2025"
