from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

pytest.importorskip("pyomo")

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from solver_oos_rev2 import (  # noqa: E402
    _candidate_from_solution_records,
    _component_counts,
    load_dataset_module,
    load_module_from_path,
    main,
)
from tools.audit_sarton_ch4_candidate import audit_candidate  # noqa: E402
from tools.augment_candidate_with_procedure_events import augment_candidate  # noqa: E402


def test_sarton_dataset_dotted_import_and_build() -> None:
    ds_mod = load_dataset_module("data.dataset_sarton_ch4_shortterm_visible")
    data = ds_mod.dataset(architecture="distributed", horizon_steps=12)

    assert data["meta"]["scenario_id"] == "sarton_ch4_shortterm_visible"
    assert data["sets"]["K_I"] == []
    assert data["sets"]["K_tools"] == ["T1", "T2", "T3", "T4"]

    gmcnf = load_module_from_path("gmcnf_oos_rev2", REPO_ROOT / "src/gmcnf_oos_rev2.py")
    model = gmcnf.build_model(data)
    stats = _component_counts(model)

    assert stats["variables_by_component"]["y_plus"] > 0
    assert stats["variables_by_component"]["y_q"] > 0
    assert stats["constraints_by_component"]["vehicle_flow_continuity"] > 0
    assert stats["constraints_by_component"]["mass_balance_y"] == 0
    assert stats["constraints_by_component"]["q_link"] == 0


def test_sarton_dataset_completion_guard_prunes_late_nominal_horizon_starts() -> None:
    ds_mod = load_dataset_module("data.dataset_sarton_ch4_shortterm_visible")
    data = ds_mod.dataset(architecture="distributed", horizon_steps=50, require_service_completion=True)

    assert data["params"]["Ws"]["REFUEL_ECHOSTAR14"] == [32]
    assert data["params"]["Ws"]["REFUEL_SDO"] == [32]


def test_sarton_service_payload_policy_controls_initial_load() -> None:
    ds_mod = load_dataset_module("data.dataset_sarton_ch4_shortterm_visible")

    full = ds_mod.dataset(
        architecture="distributed",
        horizon_steps=12,
        enable_service_payload_constraints=True,
        service_payload_capacity_kg=300,
        service_payload_policy="initial_full_payload",
    )
    empty = ds_mod.dataset(
        architecture="distributed",
        horizon_steps=12,
        enable_service_payload_constraints=True,
        service_payload_capacity_kg=300,
        service_payload_policy="initial_empty_depot_departure_refill",
    )

    assert set(full["params"]["initial_service_payload_kg"].values()) == {300.0}
    assert set(empty["params"]["initial_service_payload_kg"].values()) == {0.0}
    assert empty["params"]["service_payload_refill_mode"] == "instantaneous_refill_at_depot_departure"


def test_sarton_runner_build_only(tmp_path, monkeypatch) -> None:
    results_json = tmp_path / "results.json"
    stats_json = tmp_path / "stats.json"

    argv = [
        "solver_oos_rev2.py",
        "--dataset_module",
        "data.dataset_sarton_ch4_shortterm_visible",
        "--architecture",
        "distributed",
        "--horizon_steps",
        "12",
        "--build_only",
        "--results_json",
        str(results_json),
        "--model_stats_json",
        str(stats_json),
    ]
    monkeypatch.setattr(sys, "argv", argv)

    assert main() == 0
    payload = json.loads(results_json.read_text(encoding="utf-8"))
    stats = json.loads(stats_json.read_text(encoding="utf-8"))

    assert payload["mode"] == "build_only"
    assert payload["model_stats"]["scenario_id"] == "sarton_ch4_shortterm_visible"
    assert stats["constraints_by_component"]["vehicle_flow_continuity"] > 0


def test_sarton_sparse_yq_reduces_route_options_and_blocks_unavailable_yplus() -> None:
    ds_mod = load_dataset_module("data.dataset_sarton_ch4_shortterm_visible")
    gmcnf = load_module_from_path("gmcnf_oos_rev2", REPO_ROOT / "src/gmcnf_oos_rev2.py")

    dense_data = ds_mod.dataset(architecture="distributed", horizon_steps=12)
    dense_data["params"]["sparse_yq"] = False
    sparse_data = ds_mod.dataset(architecture="distributed", horizon_steps=12, route_filter="cpnz3_pruned")

    dense_model = gmcnf.build_model(dense_data)
    sparse_model = gmcnf.build_model(sparse_data)
    dense_stats = _component_counts(dense_model)
    sparse_stats = _component_counts(sparse_model)

    assert sparse_stats["sparse_yq"]
    assert sparse_stats["y_q_count"] < dense_stats["y_q_count"]
    assert sparse_stats["nonself_arc_time_slots_with_no_route"] > 0

    unavailable = next(
        (v, a, t)
        for v in sparse_model.V
        for a in sparse_model.A_idx
        for t in sparse_model.T
        if sparse_model.arc_dep[a] != sparse_model.arc_arr[a]
        and not sparse_model.YQ_BY_VAT.get((v, a, t))
    )
    assert unavailable in sparse_model.q_match
    assert unavailable in sparse_model.y_plus


def test_sarton_mandatory_all_adds_service_constraints() -> None:
    ds_mod = load_dataset_module("data.dataset_sarton_ch4_shortterm_visible")
    data = ds_mod.dataset(architecture="distributed", horizon_steps=62)
    data["params"]["service_selection_policy"] = "mandatory_all"
    data["params"]["mandatory_services"] = list(data["sets"]["S"])

    gmcnf = load_module_from_path("gmcnf_oos_rev2", REPO_ROOT / "src/gmcnf_oos_rev2.py")
    model = gmcnf.build_model(data)
    stats = _component_counts(model)

    assert stats["constraints_by_component"]["mandatory_service"] == 5
    assert getattr(model, "obj_components")
    assert set(model.obj_components) >= {"revenue", "delay_cost", "route_cost", "route_tiebreaker_penalty", "primary_profit", "profit"}


def test_sarton_route_tiebreaker_metadata_is_attached() -> None:
    ds_mod = load_dataset_module("data.dataset_sarton_ch4_shortterm_visible")
    data = ds_mod.dataset(architecture="distributed", horizon_steps=12, route_filter="cpnz3_pruned")
    data["params"]["route_tiebreaker"] = "lexicographic_route_id"
    data["params"]["route_tiebreaker_epsilon"] = 1e-6

    gmcnf = load_module_from_path("gmcnf_oos_rev2", REPO_ROOT / "src/gmcnf_oos_rev2.py")
    model = gmcnf.build_model(data)

    assert model.route_tiebreaker_metadata["policy"] == "lexicographic_route_id"
    assert model.route_tiebreaker_metadata["epsilon"] == 1e-6
    assert "route_tiebreaker_penalty" in model.obj_components


def test_sarton_candidate_v2_timeline_and_audit_smoke() -> None:
    ds_mod = load_dataset_module("data.dataset_sarton_ch4_shortterm_visible")
    data = ds_mod.dataset(architecture="distributed", horizon_steps=62)
    route_key = next(
        key
        for key, route_id in data["params"]["q_route_id"].items()
        if route_id == "R_UFO4_TO_DEPOT_170W_HT_2DAY_T010"
    )
    arc, start_step, option_id = route_key
    route = {
        "vehicle": "S1",
        "route_id": "R_UFO4_TO_DEPOT_170W_HT_2DAY_T010",
        "route": "R_UFO4_TO_DEPOT_170W_HT_2DAY_T010",
        "src": arc[0],
        "dst": arc[1],
        "start_step": start_step,
        "arrival_step": data["params"]["q_arrival_step"][route_key],
        "duration_steps": data["params"]["q_duration"][route_key],
        "option_id": option_id,
        "route_cost_usd": data["params"]["q_cost_time"][route_key],
    }
    candidate = _candidate_from_solution_records(
        data=data,
        service_starts=[],
        route_starts=[route],
        missing_routes=[],
        method="test",
        result_payload={"status": "optimal", "objective_value": 0.0},
        schema_version="sarton_ch4_candidate_solution.v2",
        objective_breakdown_path="analysis/v4_rev4/test_objective_breakdown.json",
    )

    assert candidate["objective_mode"] == "rev4_route_service_only"
    assert candidate["vehicle_timeline"]
    audit = audit_candidate(
        candidate=candidate,
        data=data,
        results={"status": "optimal"},
        model_stats={},
        objective_breakdown={"components_usd": {"route_cost": route["route_cost_usd"], "profit": 0.0}},
    )

    assert audit["route_arrival_continuity_valid"]
    assert audit["route_cost_matches_objective"]


def test_sarton_candidate_v4_exports_depot_refill_events() -> None:
    ds_mod = load_dataset_module("data.dataset_sarton_ch4_shortterm_visible")
    data = ds_mod.dataset(
        architecture="distributed",
        horizon_steps=62,
        enable_service_payload_constraints=True,
        service_payload_kg=100,
        service_payload_capacity_kg=300,
        service_payload_policy="initial_empty_depot_departure_refill",
    )
    route_key = next(
        key
        for key, route_id in data["params"]["q_route_id"].items()
        if route_id == "R_DEPOT_170W_TO_INTELSAT11_HT_4DAY_T010"
    )
    arc, start_step, option_id = route_key
    route = {
        "vehicle": "S1",
        "route_id": "R_DEPOT_170W_TO_INTELSAT11_HT_4DAY_T010",
        "route": "R_DEPOT_170W_TO_INTELSAT11_HT_4DAY_T010",
        "src": arc[0],
        "dst": arc[1],
        "start_step": start_step,
        "arrival_step": data["params"]["q_arrival_step"][route_key],
        "duration_steps": data["params"]["q_duration"][route_key],
        "option_id": option_id,
        "route_cost_usd": data["params"]["q_cost_time"][route_key],
    }

    candidate = _candidate_from_solution_records(
        data=data,
        service_starts=[
            {
                "vehicle": "S1",
                "service": "REFUEL_INTELSAT11",
                "start_step": data["params"]["q_arrival_step"][route_key],
                "value": 1.0,
            }
        ],
        route_starts=[route],
        missing_routes=[],
        resource_solution={
            "payload_load_at_depot": [
                {
                    "vehicle_id": "S1",
                    "step": start_step,
                    "service_payload_loaded_kg": 100.0,
                    "source": "test",
                }
            ]
        },
        method="test",
        result_payload={"status": "optimal", "objective_value": 0.0},
        schema_version="sarton_ch4_candidate_solution.v4",
    )

    assert candidate["objective_mode"] == "rev43_payload_no_procurement"
    assert candidate["refill_events"] == candidate["resource_timeline"]["refill_events"]
    assert candidate["selected_routes"][0]["vehicle_bipropellant_kg"] == candidate["selected_routes"][0]["propellant_kg"]
    assert candidate["resource_aliases"]["vehicle_bipropellant_kg"]["source"] == "canonical_route_table.propellant_kg_at_2100kg"
    refill = candidate["refill_events"][0]
    assert refill["route_id"] == route["route_id"]
    assert refill["effect_step"] == route["arrival_step"]
    vehicle_timeline = candidate["resource_timeline"]["vehicle_service_payload_kg"]
    depot_timeline = candidate["resource_timeline"]["depot_service_payload_inventory_kg"]
    assert next(item["value_kg"] for item in vehicle_timeline if item["vehicle_id"] == "S1" and item["step"] == 0) == 0.0
    assert next(
        item["value_kg"] for item in vehicle_timeline if item["vehicle_id"] == "S1" and item["step"] == route["arrival_step"]
    ) == 100.0
    assert next(
        item["value_kg"]
        for item in depot_timeline
        if item["node_id"] == "DEPOT_170W" and item["step"] == route["arrival_step"]
    ) == 9900.0


def test_sarton_candidate_procedure_event_augmentation() -> None:
    candidate = {
        "schema_version": "sarton_ch4_candidate_solution.v4",
        "commodity_constraints": {"status": "constraint_enabled"},
        "selected_routes": [
            {
                "vehicle_id": "S1",
                "route_id": "R_DEPOT_TO_A",
                "src": "DEPOT_170W",
                "dst": "A",
                "start_step": 3,
                "arrival_step": 5,
                "duration_steps": 2,
            }
        ],
        "selected_services": [
            {
                "vehicle_id": "S1",
                "service_id": "REFUEL_A",
                "node_id": "A",
                "start_step": 5,
                "duration_steps": 4,
                "finish_step": 8,
            }
        ],
        "refill_events": [
            {
                "event_id": "refill_S1_3_0",
                "vehicle_id": "S1",
                "node_id": "DEPOT_170W",
                "route_id": "R_DEPOT_TO_A",
                "route_start_step": 3,
                "load_step": 3,
                "service_payload_loaded_kg": 100.0,
            }
        ],
    }

    augmented = augment_candidate(candidate, refill_duration_steps=1)

    assert augmented["objective_mode"] == "rev43_payload_no_procurement"
    assert augmented["procedure_semantics"]["depot_refill_duration_steps"] == 1
    assert len(augmented["procedure_events"]) == 10
    assert any(item["state_to"] == "service_active" for item in augmented["procedure_events"])
    assert any(item["state_to"] == "refill_complete" and item["step"] == 4 for item in augmented["procedure_events"])
