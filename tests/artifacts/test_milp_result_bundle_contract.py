from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError

from space_logistics_optimization.core.schemas import MilpResultBundle


def test_bundle_rejects_missing_route_vehicle_id() -> None:
    payload = _valid_bundle_payload()
    del payload["selected_routes"][0]["vehicle_id"]

    with pytest.raises(ValidationError):
        MilpResultBundle.model_validate(payload)


def test_bundle_rejects_missing_service_start_step() -> None:
    payload = _valid_bundle_payload()
    del payload["selected_services"][0]["start_step"]

    with pytest.raises(ValidationError):
        MilpResultBundle.model_validate(payload)


def test_bundle_rejects_duplicate_route_action_tuple() -> None:
    payload = _valid_bundle_payload()
    payload["selected_routes"].append(copy.deepcopy(payload["selected_routes"][0]))

    with pytest.raises(ValidationError, match="duplicate route action tuple"):
        MilpResultBundle.model_validate(payload)


def test_bundle_rejects_duplicate_service_action_tuple() -> None:
    payload = _valid_bundle_payload()
    payload["selected_services"].append(copy.deepcopy(payload["selected_services"][0]))

    with pytest.raises(ValidationError, match="duplicate service action tuple"):
        MilpResultBundle.model_validate(payload)


def _valid_bundle_payload() -> dict:
    return {
        "schema_version": "space_logistics.milp_result_bundle.v1",
        "case_id": "case",
        "scenario_id": "scenario",
        "dt_days": 2.0,
        "producer": {"tool": "space-logistics-optimization", "package_version": "0.1.0"},
        "solver": {"name": "pyscipopt", "solver": "pyscipopt", "status": "optimal"},
        "objective": {"objective_usd": 1.0, "components_usd": {"profit": 1.0}},
        "selected_routes": [
            {"route_id": "R_A_TO_B_HT_4DAY_T001", "vehicle_id": "S1", "src": "A", "dst": "B", "start_step": 1}
        ],
        "selected_services": [
            {"service_id": "INSPECTION_B", "vehicle_id": "S1", "node_id": "B", "start_step": 3}
        ],
    }
