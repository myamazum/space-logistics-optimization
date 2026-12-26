from __future__ import annotations

from copy import deepcopy
import math

import pytest

pytest.importorskip("pyomo")
pytest.importorskip("pyscipopt")

from gmcnf_interface import GmcnfProblem, compile_route_table, verify_replay_report

from space_logistics_optimization.adapters.gmcnf_v1 import compile_from_gmcnf
from space_logistics_optimization.artifacts.gmcnf_replay import replay_execution_trace
from space_logistics_optimization.artifacts.gmcnf_trace import (
    export_dual_artifacts,
    export_execution_trace,
)
from space_logistics_optimization.milp.gmcnf_physics import solve_gmcnf_milp
from tests.library.test_gmcnf_v1_adapter import physical_problem_payload


def _compile(payload: dict) -> tuple[GmcnfProblem, object, dict]:
    problem = GmcnfProblem.model_validate(payload)
    routes = compile_route_table(problem)
    return problem, routes, compile_from_gmcnf(problem, routes)


def _route_action(routes: object) -> dict:
    opportunity = routes.routes[0]
    return {
        "kind": "route",
        "vehicle_id": "otv_1",
        "route_opportunity_id": opportunity.id,
        "start_step": opportunity.start_step,
        "finish_step": opportunity.arrival_step,
    }


def _mission_actions(routes: object) -> list[dict]:
    return [
        _route_action(routes),
        {
            "kind": "service",
            "vehicle_id": "otv_1",
            "node_id": "customer_0",
            "service_id": "deliver_payload",
            "start_step": 3,
            "finish_step": 4,
        },
        {
            "kind": "transfer",
            "vehicle_id": "otv_1",
            "node_id": "customer_0",
            "service_id": "deliver_payload",
            "start_step": 3,
            "finish_step": 4,
            "quantities": {"payload_kg": 5.0},
            "attrs": {"transfer_index": 0},
        },
    ]


def _without_goals(payload: dict) -> dict:
    payload["verification"]["goals"] = []
    return payload


def _add_refill_service(payload: dict, *, maximum: float = 1000.0) -> None:
    payload["services"].append(
        {
            "id": "depot_refill",
            "node_id": "parking_0",
            "service_kind": "refill",
            "duration_steps": 1,
            "window_start_step": 0,
            "window_end_step": 0,
            "required_vehicle_types": ["otv_type"],
            "effect": {
                "variable_transfers": [
                    {
                        "commodity": "vehicle_bipropellant_kg",
                        "direction": "node_to_vehicle",
                        "minimum": 0.0,
                        "maximum": maximum,
                    }
                ]
            },
        }
    )


def _refill_actions(amount: float) -> list[dict]:
    return [
        {
            "kind": "service",
            "vehicle_id": "otv_1",
            "node_id": "parking_0",
            "service_id": "depot_refill",
            "start_step": 0,
            "finish_step": 1,
        },
        {
            "kind": "transfer",
            "vehicle_id": "otv_1",
            "node_id": "parking_0",
            "service_id": "depot_refill",
            "start_step": 0,
            "finish_step": 1,
            "quantities": {"vehicle_bipropellant_kg": amount},
            "attrs": {"transfer_index": 0, "direction": "node_to_vehicle"},
        },
    ]


def _add_same_step_node_borrow(payload: dict) -> list[dict]:
    """Add an incoming/outgoing pair whose only source would be same-step credit."""

    payload["vehicles"].append(
        {
            "id": "otv_2",
            "type_id": "otv_type",
            "initial_node": "parking_0",
            "initial_load": {
                "vehicle_bipropellant_kg": 0.0,
                "payload_kg": 0.0,
            },
        }
    )
    payload["nodes"][0]["initial_inventory"]["payload_kg"] = 0.0
    payload["services"].extend(
        [
            {
                "id": "unload_at_parking",
                "node_id": "parking_0",
                "service_kind": "transfer",
                "duration_steps": 1,
                "window_start_step": 0,
                "window_end_step": 0,
                "required_vehicle_types": ["otv_type"],
                "effect": {
                    "variable_transfers": [
                        {
                            "commodity": "payload_kg",
                            "direction": "vehicle_to_node",
                            "quantity": 10.0,
                            "minimum": 10.0,
                            "maximum": 10.0,
                            "source_id": "otv_1",
                            "target_id": "parking_0",
                        }
                    ]
                },
            },
            {
                "id": "load_at_parking",
                "node_id": "parking_0",
                "service_kind": "transfer",
                "duration_steps": 1,
                "window_start_step": 0,
                "window_end_step": 0,
                "required_vehicle_types": ["otv_type"],
                "effect": {
                    "variable_transfers": [
                        {
                            "commodity": "payload_kg",
                            "direction": "node_to_vehicle",
                            "quantity": 10.0,
                            "minimum": 10.0,
                            "maximum": 10.0,
                            "source_id": "parking_0",
                            "target_id": "otv_2",
                        }
                    ]
                },
            },
        ]
    )
    return [
        {
            "kind": "service",
            "vehicle_id": "otv_1",
            "node_id": "parking_0",
            "service_id": "unload_at_parking",
            "start_step": 0,
            "finish_step": 1,
        },
        {
            "kind": "transfer",
            "vehicle_id": "otv_1",
            "node_id": "parking_0",
            "service_id": "unload_at_parking",
            "start_step": 0,
            "finish_step": 1,
            "quantities": {"payload_kg": 10.0},
            "attrs": {"transfer_index": 0, "direction": "vehicle_to_node"},
        },
        {
            "kind": "service",
            "vehicle_id": "otv_2",
            "node_id": "parking_0",
            "service_id": "load_at_parking",
            "start_step": 0,
            "finish_step": 1,
        },
        {
            "kind": "transfer",
            "vehicle_id": "otv_2",
            "node_id": "parking_0",
            "service_id": "load_at_parking",
            "start_step": 0,
            "finish_step": 1,
            "quantities": {"payload_kg": 10.0},
            "attrs": {"transfer_index": 0, "direction": "node_to_vehicle"},
        },
    ]


def _transfer_service(
    service_id: str,
    *,
    transfers: list[dict],
) -> dict:
    return {
        "id": service_id,
        "node_id": "parking_0",
        "service_kind": "transfer",
        "duration_steps": 1,
        "window_start_step": 0,
        "window_end_step": 0,
        "required_vehicle_types": ["otv_type"],
        "effect": {"variable_transfers": transfers},
    }


def _transfer_row(
    *,
    direction: str,
    quantity: float,
    source_id: str,
    target_id: str,
) -> dict:
    return {
        "commodity": "payload_kg",
        "direction": direction,
        "quantity": quantity,
        "minimum": quantity,
        "maximum": quantity,
        "source_id": source_id,
        "target_id": target_id,
    }


def _fixed_transfer_actions(
    *,
    vehicle_id: str,
    service_id: str,
    quantities: list[float],
    directions: list[str],
) -> list[dict]:
    actions = [
        {
            "kind": "service",
            "vehicle_id": vehicle_id,
            "node_id": "parking_0",
            "service_id": service_id,
            "start_step": 0,
            "finish_step": 1,
        }
    ]
    actions.extend(
        {
            "kind": "transfer",
            "vehicle_id": vehicle_id,
            "node_id": "parking_0",
            "service_id": service_id,
            "start_step": 0,
            "finish_step": 1,
            "quantities": {"payload_kg": quantity},
            "attrs": {"transfer_index": index, "direction": direction},
        }
        for index, (quantity, direction) in enumerate(zip(quantities, directions))
    )
    return actions


def _aggregate_node_case(
    payload: dict, *, initial_inventory: float, withdrawal: float
) -> list[dict]:
    vehicle_ids = ("supplier", "recipient_1", "recipient_2")
    payload["verification"] = {"goals": [], "invariants": []}
    payload["machines"] = []
    payload["nodes"][0]["initial_inventory"]["payload_kg"] = initial_inventory
    payload["vehicles"] = [
        {
            "id": vehicle_id,
            "type_id": "otv_type",
            "initial_node": "parking_0",
            "initial_load": {
                "vehicle_bipropellant_kg": 100.0,
                "payload_kg": 10.0 if vehicle_id == "supplier" else 0.0,
            },
        }
        for vehicle_id in vehicle_ids
    ]
    payload["services"] = [
        _transfer_service(
            "supply_node",
            transfers=[
                _transfer_row(
                    direction="vehicle_to_node",
                    quantity=10.0,
                    source_id="supplier",
                    target_id="parking_0",
                )
            ],
        ),
        _transfer_service(
            "withdraw_1",
            transfers=[
                _transfer_row(
                    direction="node_to_vehicle",
                    quantity=withdrawal,
                    source_id="parking_0",
                    target_id="recipient_1",
                )
            ],
        ),
        _transfer_service(
            "withdraw_2",
            transfers=[
                _transfer_row(
                    direction="node_to_vehicle",
                    quantity=withdrawal,
                    source_id="parking_0",
                    target_id="recipient_2",
                )
            ],
        ),
    ]
    actions: list[dict] = []
    actions.extend(
        _fixed_transfer_actions(
            vehicle_id="supplier",
            service_id="supply_node",
            quantities=[10.0],
            directions=["vehicle_to_node"],
        )
    )
    for suffix in ("1", "2"):
        actions.extend(
            _fixed_transfer_actions(
                vehicle_id=f"recipient_{suffix}",
                service_id=f"withdraw_{suffix}",
                quantities=[withdrawal],
                directions=["node_to_vehicle"],
            )
        )
    return actions


def _aggregate_vehicle_case(
    payload: dict, *, initial_load: float, withdrawal: float
) -> list[dict]:
    payload["verification"] = {"goals": [], "invariants": []}
    payload["machines"] = []
    payload["nodes"][0]["initial_inventory"]["payload_kg"] = 10.0
    payload["vehicles"][0]["initial_load"]["payload_kg"] = initial_load
    payload["services"] = [
        _transfer_service(
            "multi_row_vehicle_transfer",
            transfers=[
                _transfer_row(
                    direction="node_to_vehicle",
                    quantity=10.0,
                    source_id="parking_0",
                    target_id="otv_1",
                ),
                _transfer_row(
                    direction="vehicle_to_node",
                    quantity=withdrawal,
                    source_id="otv_1",
                    target_id="parking_0",
                ),
                _transfer_row(
                    direction="vehicle_to_node",
                    quantity=withdrawal,
                    source_id="otv_1",
                    target_id="parking_0",
                ),
            ],
        )
    ]
    return _fixed_transfer_actions(
        vehicle_id="otv_1",
        service_id="multi_row_vehicle_transfer",
        quantities=[10.0, withdrawal, withdrawal],
        directions=["node_to_vehicle", "vehicle_to_node", "vehicle_to_node"],
    )


def test_physical_candidate_trace_and_common_replay_pass_l0_through_l4() -> None:
    _problem, routes, bundle = _compile(physical_problem_payload())
    result = solve_gmcnf_milp(
        bundle,
        candidate_actions=_mission_actions(routes),
        solver="pyscipopt",
        random_seed=7,
    )

    assert result.status == "feasible"
    assert result.optimality_claim == "feasible"
    assert result.diagnostics["global_optimality_suppressed"] is True
    assert len(result.states) == 6
    route = next(row for row in result.actions if row["kind"] == "route")
    transfer = next(
        row
        for row in result.actions
        if row["kind"] == "transfer" and row.get("service_id")
    )
    assert route["quantities"].keys() == {"vehicle_bipropellant_kg"}
    assert transfer["attrs"]["resource_deltas"]["phase"] == "finish"
    assert result.states[4]["node_state"]["customer_0"] == "served"

    trace = export_execution_trace(result, bundle=bundle)
    report = replay_execution_trace(
        trace, bundle=bundle, signing_key=b"unit-test-publication-key"
    )
    assert [row.status for row in report.levels] == ["pass"] * 5
    assert report.report_hash
    assert verify_replay_report(report, signing_key=b"unit-test-publication-key")
    assert trace.result_hash
    assert all(state.vehicle_wet_mass_kg for state in trace.states)

    dual = export_dual_artifacts(result, bundle=bundle)
    assert dual.execution_trace.result_hash == trace.result_hash
    assert len(dual.legacy_bundle.selected_routes) == 1
    assert len(dual.legacy_bundle.selected_services) == 1


def test_one_kg_fuel_shortage_is_infeasible() -> None:
    payload = _without_goals(physical_problem_payload())
    phi = 1.0 - math.exp(-100.0 / (320.0 * 9.80665))
    # With reserve disabled, this is exactly one kilogram below the fixed point
    # p = phi * (dry + payload + p).
    threshold = phi * (100.0 + 20.0) / (1.0 - phi)
    payload["vehicle_types"][0]["propulsion"]["reserve_kg"] = 0.0
    payload["vehicles"][0]["initial_load"]["vehicle_bipropellant_kg"] = threshold - 1.0
    _problem, routes, bundle = _compile(payload)

    result = solve_gmcnf_milp(
        bundle,
        candidate_actions=[_route_action(routes)],
        solver="pyscipopt",
    )
    assert result.optimality_claim == "infeasible"
    assert not result.states


def test_fixed_consumption_route_uses_canonical_constant() -> None:
    payload = physical_problem_payload()
    propulsion = payload["vehicle_types"][0]["propulsion"]
    propulsion["fuel_model"] = "fixed_consumption"
    propulsion["fixed_consumption_kg"] = 7.0
    payload["route_templates"][0]["effect"] = {
        "fixed_vehicle_delta": {"vehicle_bipropellant_kg": -2.0},
        "fixed_node_delta": {"payload_kg": 1.0},
    }
    _problem, routes, bundle = _compile(payload)

    result = solve_gmcnf_milp(
        bundle,
        candidate_actions=_mission_actions(routes),
        solver="pyscipopt",
    )

    assert result.status == "feasible"
    assert result.optimality_claim == "feasible"
    route = next(row for row in result.actions if row["kind"] == "route")
    assert route["quantities"] == {
        "vehicle_bipropellant_kg": pytest.approx(9.0),
        "payload_kg": pytest.approx(1.0),
    }
    assert route["attrs"]["ir_route_fuel_kg"] == pytest.approx(7.0)
    assert route["attrs"]["resource_deltas"]["node_inventory"] == {
        "parking_0": {"payload_kg": 1.0}
    }
    report = replay_execution_trace(
        export_execution_trace(result, bundle=bundle), bundle=bundle
    )
    assert [(r.level, r.status) for r in report.levels] == [(f"L{i}", "pass") for i in range(5)]


def test_depot_inventory_shortage_is_infeasible() -> None:
    payload = _without_goals(physical_problem_payload())
    payload["nodes"][0]["initial_inventory"]["vehicle_bipropellant_kg"] = 10.0
    payload["vehicle_types"][0]["propulsion"]["tank_capacity_kg"] = 1000.0
    payload["vehicle_types"][0]["propulsion"]["reserve_kg"] = 0.0
    payload["vehicles"][0]["initial_load"]["vehicle_bipropellant_kg"] = 0.0
    _add_refill_service(payload)
    _problem, _routes, bundle = _compile(payload)

    result = solve_gmcnf_milp(
        bundle, candidate_actions=_refill_actions(11.0), solver="pyscipopt"
    )
    assert result.optimality_claim == "infeasible"


def test_simultaneous_transfer_cannot_borrow_incoming_node_inventory() -> None:
    payload = _without_goals(physical_problem_payload())
    actions = _add_same_step_node_borrow(payload)
    _problem, _routes, bundle = _compile(payload)

    result = solve_gmcnf_milp(bundle, candidate_actions=actions, solver="pyscipopt")

    assert result.optimality_claim == "infeasible"


def test_simultaneous_transfer_cannot_borrow_incoming_vehicle_load() -> None:
    payload = _without_goals(physical_problem_payload())
    payload["vehicle_types"][0]["propulsion"]["reserve_kg"] = 0.0
    payload["vehicle_types"][0]["propulsion"]["tank_capacity_kg"] = 1000.0
    payload["vehicles"][0]["initial_load"]["vehicle_bipropellant_kg"] = 0.0
    payload["nodes"][0]["initial_inventory"]["vehicle_bipropellant_kg"] = 10.0
    _add_refill_service(payload, maximum=10.0)
    transfers = payload["services"][-1]["effect"]["variable_transfers"]
    transfers[0].update({"quantity": 10.0, "minimum": 10.0})
    transfers.append(
        {
            "commodity": "vehicle_bipropellant_kg",
            "direction": "vehicle_to_node",
            "quantity": 10.0,
            "minimum": 10.0,
            "maximum": 10.0,
        }
    )
    actions = _refill_actions(10.0)
    actions.append(
        {
            "kind": "transfer",
            "vehicle_id": "otv_1",
            "node_id": "parking_0",
            "service_id": "depot_refill",
            "start_step": 0,
            "finish_step": 1,
            "quantities": {"vehicle_bipropellant_kg": 10.0},
            "attrs": {"transfer_index": 1, "direction": "vehicle_to_node"},
        }
    )
    _problem, _routes, bundle = _compile(payload)

    result = solve_gmcnf_milp(bundle, candidate_actions=actions, solver="pyscipopt")

    assert result.optimality_claim == "infeasible"


@pytest.mark.parametrize(
    ("initial_inventory", "withdrawal", "expected_claim"),
    [
        pytest.param(10.0, 10.0, "infeasible", id="i10-in10-out10-plus-10"),
        pytest.param(10.0, 5.0, "feasible", id="i10-in10-out5-plus-5"),
        pytest.param(20.0, 10.0, "feasible", id="i20-in10-out10-plus-10"),
    ],
)
def test_adapter_to_milp_aggregates_shared_node_start_state_withdrawals(
    initial_inventory: float,
    withdrawal: float,
    expected_claim: str,
) -> None:
    payload = physical_problem_payload()
    actions = _aggregate_node_case(
        payload,
        initial_inventory=initial_inventory,
        withdrawal=withdrawal,
    )
    _problem, _routes, bundle = _compile(payload)

    result = solve_gmcnf_milp(bundle, candidate_actions=actions, solver="pyscipopt")

    assert result.optimality_claim == expected_claim


@pytest.mark.parametrize(
    ("initial_load", "withdrawal", "expected_claim"),
    [
        pytest.param(10.0, 10.0, "infeasible", id="i10-in10-out10-plus-10"),
        pytest.param(10.0, 5.0, "feasible", id="i10-in10-out5-plus-5"),
        pytest.param(20.0, 10.0, "feasible", id="i20-in10-out10-plus-10"),
    ],
)
def test_adapter_to_milp_aggregates_same_service_vehicle_source_rows(
    initial_load: float,
    withdrawal: float,
    expected_claim: str,
) -> None:
    payload = physical_problem_payload()
    actions = _aggregate_vehicle_case(
        payload,
        initial_load=initial_load,
        withdrawal=withdrawal,
    )
    _problem, _routes, bundle = _compile(payload)

    result = solve_gmcnf_milp(bundle, candidate_actions=actions, solver="pyscipopt")

    assert result.optimality_claim == expected_claim


def test_tank_overfill_is_infeasible() -> None:
    payload = _without_goals(physical_problem_payload())
    payload["nodes"][0]["initial_inventory"]["vehicle_bipropellant_kg"] = 1000.0
    payload["vehicles"][0]["initial_load"]["vehicle_bipropellant_kg"] = 199.0
    _add_refill_service(payload)
    _problem, _routes, bundle = _compile(payload)

    result = solve_gmcnf_milp(
        bundle, candidate_actions=_refill_actions(2.0), solver="pyscipopt"
    )
    assert result.optimality_claim == "infeasible"


def test_reserve_violation_is_infeasible() -> None:
    payload = _without_goals(physical_problem_payload())
    phi = 1.0 - math.exp(-100.0 / (320.0 * 9.80665))
    threshold = (5.0 + phi * (100.0 + 20.0)) / (1.0 - phi)
    payload["vehicles"][0]["initial_load"]["vehicle_bipropellant_kg"] = threshold - 1.0
    _problem, routes, bundle = _compile(payload)

    result = solve_gmcnf_milp(
        bundle,
        candidate_actions=[_route_action(routes)],
        solver="pyscipopt",
    )
    assert result.optimality_claim == "infeasible"


def test_overlapping_route_and_service_are_infeasible() -> None:
    payload = _without_goals(physical_problem_payload())
    payload["services"].append(
        {
            "id": "parking_inspection",
            "node_id": "parking_0",
            "service_kind": "inspection",
            "duration_steps": 1,
            "window_start_step": 1,
            "window_end_step": 1,
            "required_vehicle_types": ["otv_type"],
        }
    )
    _problem, routes, bundle = _compile(payload)
    actions = [
        _route_action(routes),
        {
            "kind": "service",
            "vehicle_id": "otv_1",
            "node_id": "parking_0",
            "service_id": "parking_inspection",
            "start_step": 1,
            "finish_step": 2,
        },
    ]

    result = solve_gmcnf_milp(bundle, candidate_actions=actions, solver="pyscipopt")
    assert result.optimality_claim == "infeasible"


def test_free_search_enforces_canonical_mission_goals() -> None:
    payload = physical_problem_payload()
    payload["services"][0]["revenue"] = 0.0
    _problem, _routes, bundle = _compile(payload)

    result = solve_gmcnf_milp(bundle, solver="pyscipopt")

    assert result.optimality_claim == "optimal"
    assert {row["kind"] for row in result.actions} >= {"route", "service", "transfer"}
    assert result.states[-1]["node_state"]["customer_0"] == "served"


def test_free_search_cannot_invent_an_implicit_depot_refill() -> None:
    payload = physical_problem_payload()
    payload["vehicle_types"][0]["propulsion"]["reserve_kg"] = 0.0
    payload["vehicles"][0]["initial_load"]["vehicle_bipropellant_kg"] = 0.0
    payload["nodes"][0]["initial_inventory"]["vehicle_bipropellant_kg"] = 100.0
    _problem, _routes, bundle = _compile(payload)

    result = solve_gmcnf_milp(bundle, solver="pyscipopt")

    assert result.optimality_claim == "infeasible"
    assert not any(row["kind"] == "transfer" for row in result.actions)


def test_unbound_machine_transition_is_rejected_instead_of_ignored() -> None:
    payload = physical_problem_payload()
    payload["machines"][0]["transitions"][0]["attrs"] = {}
    payload["services"][0]["attrs"] = {}
    _problem, _routes, bundle = _compile(payload)

    with pytest.raises(ValueError, match="lacks a canonical service binding"):
        solve_gmcnf_milp(bundle, solver="pyscipopt")


def test_illegal_rocket_route_is_rejected_by_canonical_contract() -> None:
    payload = physical_problem_payload()
    rocket = deepcopy(payload["vehicle_types"][0])
    rocket["id"] = "rocket_type"
    rocket["vehicle_class"] = "rocket"
    rocket["mobility"] = {
        "generation": "fixed_link",
        "allowed_node_types": ["earth", "parking", "customer"],
        "fixed_links": [],
    }
    payload["vehicle_types"].append(rocket)
    payload["route_templates"][0]["allowed_vehicle_types"] = ["rocket_type"]

    with pytest.raises(ValueError, match="fixed rocket link"):
        GmcnfProblem.model_validate(payload)


def test_nonoptimal_status_cannot_export_an_optimal_claim() -> None:
    _problem, routes, bundle = _compile(physical_problem_payload())
    solved = solve_gmcnf_milp(
        bundle,
        candidate_actions=_mission_actions(routes),
        solver="pyscipopt",
    ).to_dict()
    solved["status"] = "time_limit"
    solved["termination_condition"] = "maxTimeLimit"
    solved["optimality_claim"] = "optimal"

    trace = export_execution_trace(solved, bundle=bundle)

    assert trace.solver.status == "time_limit"
    assert trace.solver.optimality_claim == "unknown"


def _reservation_case(initial: float, *, fixed: bool = False):
    """Two vehicles hold the same inventory across intersecting service intervals."""
    payload = _without_goals(physical_problem_payload())
    payload["machines"] = []
    payload["services"] = []
    payload["nodes"][0]["initial_inventory"]["payload_kg"] = initial
    payload["vehicles"].append({**deepcopy(payload["vehicles"][0]), "id": "otv_2"})
    payload["vehicles"].append({**deepcopy(payload["vehicles"][0]), "id": "otv_3"})
    for service_id, vehicle, start, duration in (("first", "otv_1", 0, 3), ("second", "otv_2", 1, 1)):
        effect = {"variable_transfers": [{"commodity": "payload_kg", "direction": "node_to_vehicle",
                    "quantity": 6, "target_id": vehicle}]}
        if fixed and service_id == "first":
            effect = {"fixed_node_delta": {"payload_kg": -6}}
        payload["services"].append({"id": service_id, "node_id": "parking_0",
            "service_kind": "transfer", "duration_steps": duration, "window_start_step": start,
            "window_end_step": start, "required_vehicle_types": ["otv_type"], "effect": effect})
        payload["verification"]["goals"].append({"kind": "service_completed", "service_id": service_id})
    # The receipt at t=3 would make every boundary stock nonnegative without
    # reservation constraints. It cannot fund a service already active at t=1.
    payload["services"].append({"id": "receipt", "node_id": "parking_0", "service_kind": "transfer",
        "duration_steps": 1, "window_start_step": 2, "window_end_step": 2,
        "required_vehicle_types": ["otv_type"], "effect": {"variable_transfers": [
            {"commodity": "payload_kg", "direction": "vehicle_to_node", "source_id": "otv_3",
             "quantity": 2}]}})
    payload["verification"]["goals"].append({"kind": "service_completed", "service_id": "receipt"})
    return payload


@pytest.mark.parametrize("fixed", [False, True])
@pytest.mark.parametrize("initial,expected", [(10.0, "infeasible"), (12.0, "optimal")])
def test_shared_inventory_is_reserved_for_each_active_step(initial, expected, fixed):
    payload = _reservation_case(initial, fixed=fixed)
    _, _, bundle = _compile(payload)
    result = solve_gmcnf_milp(bundle, solver="pyscipopt")
    assert result.optimality_claim == expected
    if expected == "optimal":
        trace = export_execution_trace(result, bundle=bundle)
        report = replay_execution_trace(trace, bundle=bundle, comparison_mode="fixed_candidate")
        assert [(r.level, r.status) for r in report.levels] == [(f"L{i}", "pass") for i in range(5)]


@pytest.mark.parametrize("bound,expected", [(15, "optimal"), (16, "infeasible")])
def test_inventory_invariant_applies_at_every_boundary(bound, expected):
    payload = physical_problem_payload()
    payload["verification"]["invariants"].append({"inventory_bound": {
        "scope": "vehicle", "id": "otv_1", "commodity": "payload_kg", "op": "ge", "value": bound}})
    _, _, bundle = _compile(payload)
    result = solve_gmcnf_milp(bundle, solver="pyscipopt")
    assert result.optimality_claim == expected


def test_route_goal_requires_arrival_by_requested_step():
    payload = _without_goals(physical_problem_payload())
    _, routes, _ = _compile(payload)
    payload["verification"]["goals"] = [{"kind": "route_used",
        "route_opportunity_id": routes.routes[0].id, "step": 2}]
    _, _, bundle = _compile(payload)
    assert solve_gmcnf_milp(bundle, solver="pyscipopt").optimality_claim == "infeasible"


def test_positive_fixed_effects_can_accumulate_over_repeatable_services():
    from space_logistics_optimization.milp.gmcnf_physics import _resource_upper_bounds
    from space_logistics_optimization.adapters.gmcnf_v1 import lower_to_current_slo
    payload = _reservation_case(0)
    payload["services"] = [{"id": "produce", "node_id": "parking_0", "service_kind": "production",
        "duration_steps": 1, "window_start_step": 0, "window_end_step": 2,
        "required_vehicle_types": ["otv_type"], "repeatable": True,
        "effect": {"fixed_node_delta": {"payload_kg": 10}}}]
    payload["verification"]["goals"] = []
    _, _, bundle = _compile(payload)
    lowered = lower_to_current_slo(bundle)
    assert _resource_upper_bounds(lowered)["payload_kg"] >= 60 + 3 * 10
