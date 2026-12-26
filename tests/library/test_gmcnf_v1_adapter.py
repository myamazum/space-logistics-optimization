from __future__ import annotations

import math

import pytest

from gmcnf_interface import GmcnfProblem, compile_ir, compile_route_table

from space_logistics_optimization.adapters.gmcnf_v1 import (
    compile_from_gmcnf,
    lower_to_current_slo,
)


def physical_problem_payload() -> dict:
    return {
        "schema_version": "gmcnf.problem.v1",
        "interface_revision": 2,
        "metadata": {
            "problem_id": "slo-physical-unit",
            "title": "SLO physical adapter unit case",
            "version": "0.2.0",
        },
        "time": {"dt": 1.0, "horizon_steps": 5, "time_unit": "day"},
        "commodities": [
            {
                "id": "vehicle_bipropellant_kg",
                "kind": "mass",
                "scope": "both",
                "unit": "kg",
                "mass_equivalent_kg_per_unit": 1.0,
            },
            {
                "id": "payload_kg",
                "kind": "mass",
                "scope": "both",
                "unit": "kg",
                "mass_equivalent_kg_per_unit": 1.0,
            },
        ],
        "nodes": [
            {
                "id": "parking_0",
                "node_type": "parking",
                "initial_inventory": {
                    "vehicle_bipropellant_kg": 100.0,
                    "payload_kg": 0.0,
                },
                "inventory_capacity": {
                    "vehicle_bipropellant_kg": 1000.0,
                    "payload_kg": 100.0,
                },
            },
            {
                "id": "customer_0",
                "node_type": "customer",
                "initial_inventory": {
                    "vehicle_bipropellant_kg": 0.0,
                    "payload_kg": 0.0,
                },
                "inventory_capacity": {
                    "vehicle_bipropellant_kg": 100.0,
                    "payload_kg": 100.0,
                },
            },
        ],
        "vehicle_types": [
            {
                "id": "otv_type",
                "vehicle_class": "otv",
                "mobility": {
                    "generation": "all_pairs",
                    "allowed_node_types": ["parking", "customer"],
                    "allow_customer_to_customer": True,
                },
                "propulsion": {
                    "kind": "high_thrust",
                    "fuel_model": "tsiolkovsky_linear",
                    "propellant_commodity": "vehicle_bipropellant_kg",
                    "isp_s": 320.0,
                    "dry_mass_kg": 100.0,
                    "tank_capacity_kg": 200.0,
                    "reserve_kg": 5.0,
                },
                "cargo_capacity": {"payload_kg": 50.0},
                "tool_ids": ["service_tool"],
            }
        ],
        "vehicles": [
            {
                "id": "otv_1",
                "type_id": "otv_type",
                "initial_node": "parking_0",
                "initial_load": {
                    "vehicle_bipropellant_kg": 100.0,
                    "payload_kg": 20.0,
                },
            }
        ],
        "route_templates": [
            {
                "id": "outbound",
                "src": "parking_0",
                "dst": "customer_0",
                "allowed_vehicle_types": ["otv_type"],
                "start_steps": [1],
                "route_family": "otv_transfer",
                "trajectory": {
                    "plugin": "explicit_delta_v",
                    "option_id": "direct",
                    "delta_v_m_s": 100.0,
                    "duration_steps": 2,
                    "cost": 10.0,
                },
            }
        ],
        "services": [
            {
                "id": "deliver_payload",
                "node_id": "customer_0",
                "service_kind": "delivery",
                "duration_steps": 1,
                "window_start_step": 3,
                "window_end_step": 3,
                "required_vehicle_types": ["otv_type"],
                "required_tools": ["service_tool"],
                "revenue": 1000.0,
                "effect": {
                    "variable_transfers": [
                        {
                            "commodity": "payload_kg",
                            "direction": "vehicle_to_node",
                            "quantity": 5.0,
                            "minimum": 5.0,
                            "maximum": 5.0,
                        }
                    ]
                },
                "attrs": {"machine_transition_id": "complete_delivery"},
            }
        ],
        "machines": [
            {
                "node_id": "customer_0",
                "states": ["waiting", "served"],
                "initial_state": "waiting",
                "transitions": [
                    {
                        "id": "complete_delivery",
                        "from_state": "waiting",
                        "to_state": "served",
                        "attrs": {"service_id": "deliver_payload"},
                    }
                ],
            }
        ],
        "objective": {
            "sense": "maximize",
            "function_id": "unit_profit_usd.v1",
            "unit": "USD",
            "coverage": {
                "route_cost": True,
                "service_revenue": True,
                "delay_cost": True,
            },
        },
        "verification": {
            "goals": [
                {"kind": "service_completed", "service_id": "deliver_payload", "step": 5},
                {
                    "kind": "node_state",
                    "node_id": "customer_0",
                    "state": "served",
                    "step": 5,
                },
            ],
            "invariants": [{"kind": "resources_nonnegative"}],
        },
    }


def test_lowering_preserves_canonical_indices_and_fuel_relation() -> None:
    problem = GmcnfProblem.model_validate(physical_problem_payload())
    routes = compile_route_table(problem)
    ir = compile_ir(problem, routes)

    lowered = lower_to_current_slo(compile_from_gmcnf(problem, routes))

    assert lowered["sets"]["N_p"] == ("parking_0",)
    assert lowered["sets"]["N_c"] == ("customer_0",)
    assert lowered["sets"]["VQ"] == (("otv_1", routes.routes[0].id),)
    assert lowered["sets"]["VST"] == (("otv_1", "deliver_payload", 3),)
    assert lowered["params"]["q_avail"] == {(routes.routes[0].id, 1): 1}
    assert lowered["params"]["q_arrival_step"][routes.routes[0].id] == 3
    assert lowered["params"]["q_allowed_vehicles"][routes.routes[0].id] == (
        "otv_1",
    )
    relation = lowered["params"]["fuel_relations"][routes.routes[0].id, "otv_type"]
    canonical = ir.arcs[0].fuel
    assert canonical is not None
    assert relation["physics_record_id"] == canonical.physics_record_id
    assert math.isclose(relation["constant_kg"], canonical.fuel_constant_kg)
    assert relation["load_coefficients"] == canonical.fuel_load_coefficients


def test_missing_common_ir_fuel_relation_is_rejected() -> None:
    problem = GmcnfProblem.model_validate(physical_problem_payload())
    routes = compile_route_table(problem)
    bundle = compile_from_gmcnf(problem, routes)
    bundle["ir"]["arcs"] = []

    try:
        lower_to_current_slo(bundle)
    except ValueError as exc:
        assert "will not recompute route physics" in str(exc)
    else:  # pragma: no cover - assertion clarity
        raise AssertionError("missing canonical physics was accepted")


def test_unsupported_objective_coverage_is_rejected() -> None:
    payload = physical_problem_payload()
    payload["objective"]["coverage"]["propellant_cost"] = True
    problem = GmcnfProblem.model_validate(payload)
    routes = compile_route_table(problem)

    try:
        lower_to_current_slo(compile_from_gmcnf(problem, routes))
    except ValueError as exc:
        assert "unsupported GMCNF objective coverage" in str(exc)
    else:  # pragma: no cover - assertion clarity
        raise AssertionError("unsupported objective coverage was accepted")


def test_explicit_transfer_endpoint_filters_vehicle_bindings() -> None:
    payload = physical_problem_payload()
    payload["vehicles"].append(
        {
            "id": "otv_2",
            "type_id": "otv_type",
            "initial_node": "parking_0",
            "initial_load": {
                "vehicle_bipropellant_kg": 100.0,
                "payload_kg": 20.0,
            },
        }
    )
    transfer = payload["services"][0]["effect"]["variable_transfers"][0]
    transfer["source_id"] = "otv_1"
    transfer["target_id"] = "customer_0"
    problem = GmcnfProblem.model_validate(payload)
    routes = compile_route_table(problem)

    lowered = lower_to_current_slo(compile_from_gmcnf(problem, routes))

    assert lowered["sets"]["VST"] == (("otv_1", "deliver_payload", 3),)


def test_route_level_variable_transfer_is_rejected_without_silent_lowering() -> None:
    payload = physical_problem_payload()
    payload["route_templates"][0]["effect"] = {
        "variable_transfers": [
            {
                "commodity": "payload_kg",
                "direction": "vehicle_to_node",
                "minimum": 1.0,
                "maximum": 1.0,
            }
        ]
    }
    problem = GmcnfProblem.model_validate(payload)
    routes = compile_route_table(problem)

    try:
        lower_to_current_slo(compile_from_gmcnf(problem, routes))
    except ValueError as exc:
        assert "represent them as canonical service transfer actions" in str(exc)
    else:  # pragma: no cover - assertion clarity
        raise AssertionError("route variable transfer was silently lowered")


def test_node_only_service_is_rejected_by_rev8_publication_subset() -> None:
    payload = physical_problem_payload()
    payload["services"] = [
        {
            "id": "autonomous_node_process",
            "node_id": "customer_0",
            "service_kind": "node_process",
            "duration_steps": 1,
            "window_start_step": 0,
            "window_end_step": 0,
        }
    ]
    payload["machines"] = []
    payload["verification"] = {"goals": [], "invariants": []}
    problem = GmcnfProblem.model_validate(payload)
    routes = compile_route_table(problem)

    with pytest.raises(
        ValueError,
        match="NODE_ONLY_SERVICE_UNSUPPORTED.*autonomous_node_process",
    ):
        lower_to_current_slo(compile_from_gmcnf(problem, routes))


def test_global_commodity_is_rejected_by_rev8_publication_subset() -> None:
    payload = physical_problem_payload()
    payload["commodities"].append(
        {
            "id": "global_budget",
            "kind": "asset",
            "scope": "global",
            "unit": "credit",
            "mass_equivalent_kg_per_unit": 0.0,
        }
    )
    problem = GmcnfProblem.model_validate(payload)
    routes = compile_route_table(problem)

    with pytest.raises(
        ValueError,
        match="GLOBAL_COMMODITY_UNSUPPORTED.*global_budget",
    ):
        lower_to_current_slo(compile_from_gmcnf(problem, routes))


@pytest.mark.parametrize("feature", ["count", "transition_effect"])
def test_unimplemented_discrete_and_transition_semantics_are_rejected(feature):
    payload = physical_problem_payload()
    if feature == "count":
        payload["commodities"][1].update(kind="asset", unit="count")
    else:
        payload["machines"] = [{"node_id":payload["nodes"][0]["id"], "states":["x","y"], "initial_state":"x",
            "transitions":[{"id":"spend","from_state":"x","to_state":"y","autonomous":True,
                            "effect":{"fixed_node_delta":{payload["commodities"][0]["id"]:-1}}}]}]
    problem = GmcnfProblem.model_validate(payload)
    bundle = compile_from_gmcnf(problem, compile_route_table(problem))
    with pytest.raises(ValueError, match="unsupported"):
        lower_to_current_slo(bundle)


def test_interface_version_and_commodity_order_are_canonical():
    from gmcnf_interface import __version__ as interface_version
    problem = GmcnfProblem.model_validate(physical_problem_payload())
    bundle = compile_from_gmcnf(problem, compile_route_table(problem))
    assert bundle["adapter_contract"]["canonical_interface_version"] == interface_version
    assert lower_to_current_slo(bundle)["sets"]["K"] == tuple(bundle["ir"]["commodity_order"])


@pytest.mark.parametrize("field", ["services", "routes", "problem_hash"])
def test_conflicting_compile_bundle_copies_are_rejected(field):
    problem = GmcnfProblem.model_validate(physical_problem_payload())
    bundle = compile_from_gmcnf(problem, compile_route_table(problem))
    bundle[field] = "not canonical"
    with pytest.raises(ValueError, match=f"compile bundle {field} differs"):
        lower_to_current_slo(bundle)


def test_editor_transfer_aliases_use_canonical_fields():
    payload = physical_problem_payload()
    row = payload["services"][0]["effect"]["variable_transfers"][0]
    row.pop("minimum")
    row.pop("maximum")
    row["attrs"] = {"lower_bound": 5.0, "upper_bound": 5.0,
                    "vehicle": "otv_1", "node": "customer_0"}
    problem = GmcnfProblem.model_validate(payload)
    lowered = lower_to_current_slo(compile_from_gmcnf(problem, compile_route_table(problem)))
    transfer = lowered["params"]["services"]["deliver_payload"]["effect"]["variable_transfers"][0]
    assert transfer["source_id"] == "otv_1" and transfer["target_id"] == "customer_0"
    assert transfer["minimum"] == transfer["maximum"] == 5.0


def test_multistep_state_changing_service_is_rejected_at_lowering():
    payload = physical_problem_payload()
    payload["services"][0]["duration_steps"] = 2
    problem = GmcnfProblem.model_validate(payload)
    with pytest.raises(ValueError, match="duration_steps=1"):
        lower_to_current_slo(compile_from_gmcnf(problem, compile_route_table(problem)))
