"""Lower the canonical :mod:`gmcnf_interface` contract to SLO indices.

This module is deliberately limited to translation.  The canonical package owns
problem, route and IR semantics; :mod:`space_logistics_optimization` owns the
Pyomo objects built from the lowered payload.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from copy import deepcopy
from typing import Any

try:
    from gmcnf_interface import (
        __version__ as interface_version,
        GmcnfIR,
        GmcnfProblem,
        RouteTable,
        assert_publication_problem,
        compile_ir,
    )
    from gmcnf_interface.canonical import canonical_problem_hash
    from gmcnf_interface.invariants import resource_invariant
except ImportError as exc:  # pragma: no cover - exercised by clean-install audit
    raise ImportError(
        "GMCNF support requires the canonical gmcnf-interface 0.2.2 wheel. "
        "Install that wheel before space-logistics-optimization."
    ) from exc


SUPPORTED_COMPILE_SCHEMAS = frozenset(
    {"gmcnf.slo_compile_bundle.v1", "gmcnf.milp_compile_bundle.v1"}
)
LOWERING_SCHEMA = "space_logistics.gmcnf_lowering.v1"


def compile_from_gmcnf(
    problem: GmcnfProblem,
    route_table: RouteTable,
) -> dict[str, Any]:
    """Create the canonical-data-only payload consumed by the SLO lowering.

    No route physics are recomputed here.  In particular, all wet-mass fuel
    coefficients come from ``compile_ir`` in the canonical package.
    """

    assert_publication_problem(problem)
    ir = compile_ir(problem, route_table)
    problem_data = _dump(problem)
    route_table_data = _dump(route_table)
    ir_data = _dump(ir)
    opportunities = _opportunity_rows(route_table_data)
    return {
        "schema_version": "gmcnf.slo_compile_bundle.v1",
        "problem_id": _problem_id(problem_data),
        "problem_hash": _required_hash(
            route_table_data.get("problem_hash") or ir_data.get("problem_hash"),
            "problem_hash",
        ),
        "route_table_hash": _required_hash(
            route_table_data.get("route_table_hash")
            or route_table_data.get("result_hash")
            or ir_data.get("route_table_hash"),
            "route_table_hash",
        ),
        "problem": problem_data,
        "route_table": route_table_data,
        "ir": ir_data,
        "time": deepcopy(problem_data["time"]),
        "nodes": deepcopy(problem_data.get("nodes", [])),
        "commodities": deepcopy(problem_data.get("commodities", [])),
        "vehicle_types": deepcopy(problem_data.get("vehicle_types", [])),
        "vehicles": deepcopy(problem_data.get("vehicles", [])),
        "route_opportunities": opportunities,
        # ``routes`` remains an input alias for the 0.1 reference artifact.
        "routes": deepcopy(opportunities),
        "services": deepcopy(problem_data.get("services", [])),
        "machines": deepcopy(problem_data.get("machines", [])),
        "objective": deepcopy(problem_data.get("objective")),
        "verification": deepcopy(problem_data.get("verification", {})),
        "adapter_contract": {
            "consumer": "space-logistics-optimization",
            "canonical_interface_version": interface_version,
            "required_output": "gmcnf.execution_trace.v1",
            "private_solver_objects_forbidden": True,
            "physics_recomputation_forbidden": True,
        },
    }


def lower_to_current_slo(bundle: Mapping[str, Any] | Any) -> dict[str, Any]:
    """Translate a canonical compile bundle into SLO sets and parameters.

    Tuple-keyed maps are intentional: they match the existing SLO/Pyomo index
    conventions and never cross the artifact boundary.  ``source`` preserves a
    lossless JSON-compatible copy for trace export and independent replay.
    """

    source = _dump(bundle)
    schema = str(source.get("schema_version", ""))
    if schema not in SUPPORTED_COMPILE_SCHEMAS:
        raise ValueError(f"unsupported GMCNF SLO compile bundle: {schema or '<missing>'}")

    problem_model, table_model, ir_model = _canonical_inputs(source)
    problem = _dump(problem_model)
    for key in ("time", "nodes", "commodities", "vehicle_types", "vehicles",
                "services", "machines", "objective", "verification"):
        if key in source and source[key] != problem[key]:
            raise ValueError(f"compile bundle {key} differs from its canonical problem")
    opportunities = _opportunity_rows(_dump(table_model))
    for key in ("routes", "route_opportunities"):
        if key in source and source[key] != opportunities:
            raise ValueError(f"compile bundle {key} differs from its canonical route table")
    for key, expected in (
        ("problem_hash", canonical_problem_hash(problem_model)),
        ("route_table_hash", table_model.route_table_hash),
        ("ir_hash", ir_model.ir_hash),
        ("problem_id", problem_model.metadata.problem_id),
    ):
        if key in source and source[key] != expected:
            raise ValueError(f"compile bundle {key} differs from its canonical inputs")

    time = _mapping(source.get("time") or problem.get("time"), "time")
    horizon = int(time.get("horizon_steps", 0))
    if horizon < 1:
        raise ValueError("time.horizon_steps must be positive")

    nodes = _entity_map(source.get("nodes") or problem.get("nodes"), "node")
    commodities = _entity_map(
        source.get("commodities") or problem.get("commodities"), "commodity"
    )
    discrete = [key for key, row in commodities.items() if row.get("kind") == "asset" and row.get("unit") == "count"]
    if discrete:
        raise ValueError(f"MILP discrete asset/count domains are unsupported: {discrete}")
    services_by_id = {service.id: service for service in problem_model.services}
    for machine in problem_model.machines:
        for transition in machine.transitions:
            if (
                not transition.attrs.get("service_id")
                or transition.effect is not None
                or transition.guard is not None
                or transition.autonomous
            ):
                raise ValueError(
                    f"MILP standalone, guarded or effectful machine transition "
                    f"{machine.node_id}/{transition.id} is unsupported or lacks a canonical service binding"
                )
            if services_by_id[transition.attrs["service_id"]].duration_steps != 1:
                raise ValueError(
                    f"machine service {transition.attrs['service_id']} must have duration_steps=1 "
                    "in the shared Grid profile"
                )
    global_commodities = sorted(
        commodity_id
        for commodity_id, row in commodities.items()
        if str(row.get("scope") or "") == "global"
    )
    if global_commodities:
        raise ValueError(
            "global commodities are outside the Rev8 publication subset: "
            f"{global_commodities}"
        )
    vehicle_types = _entity_map(
        source.get("vehicle_types") or problem.get("vehicle_types"), "vehicle type"
    )
    vehicles = _entity_map(
        source.get("vehicles") or problem.get("vehicles"), "vehicle"
    )
    services = _entity_map(
        source.get("services") or problem.get("services") or [],
        "service",
        allow_empty=True,
    )
    routes = _entity_map(opportunities, "route opportunity", allow_empty=True)

    route_table_hash = table_model.route_table_hash
    problem_hash = table_model.problem_hash
    ir_hash = ir_model.ir_hash

    node_type = {node_id: str(row["node_type"]) for node_id, row in nodes.items()}
    vehicle_type_of = {
        vehicle_id: str(row["type_id"]) for vehicle_id, row in vehicles.items()
    }
    unknown_types = set(vehicle_type_of.values()) - set(vehicle_types)
    if unknown_types:
        raise ValueError(f"vehicles reference unknown types: {sorted(unknown_types)}")

    allowed_vehicle_routes: list[tuple[str, str]] = []
    for route_id, route in routes.items():
        route_effect = _mapping(route.get("effect") or {}, "route effect")
        if route_effect.get("variable_transfers"):
            raise ValueError(
                f"route {route_id} uses variable transfers; represent them as "
                "canonical service transfer actions before SLO lowering"
            )
        start = int(route["start_step"])
        arrival = int(route["arrival_step"])
        duration = int(route.get("duration_steps", arrival - start))
        if arrival != start + duration:
            raise ValueError(f"route {route_id} violates arrival=start+duration")
        if start < 0 or arrival > horizon:
            raise ValueError(f"route {route_id} lies outside the time horizon")
        allowed_types = set(_string_list(route.get("allowed_vehicle_types")))
        allowed_ids = set(_string_list(route.get("allowed_vehicle_ids")))
        for vehicle_id, type_id in vehicle_type_of.items():
            if type_id in allowed_types and vehicle_id in allowed_ids:
                allowed_vehicle_routes.append((vehicle_id, route_id))

    service_starts: list[tuple[str, str, int]] = []
    for service_id, service in services.items():
        duration = int(service["duration_steps"])
        first = int(service["window_start_step"])
        last = int(service["window_end_step"])
        service_node = str(service["node_id"])
        transfer_rows = tuple(
            _mapping(row, f"service {service_id} transfer")
            for row in _mapping(service.get("effect") or {}, "service effect").get(
                "variable_transfers", []
            )
        )
        allowed_types = set(_string_list(service.get("required_vehicle_types")))
        required_tools = set(_string_list(service.get("required_tools")))
        if not allowed_types and not required_tools and not transfer_rows:
            raise ValueError(
                f"node-only service {service_id} is outside the Rev8 publication "
                "subset; SLO requires an explicit vehicle type, tool, or transfer "
                "binding"
            )
        for transfer in transfer_rows:
            direction = str(transfer.get("direction") or "")
            source_id = transfer.get("source_id")
            target_id = transfer.get("target_id")
            if direction == "node_to_vehicle":
                if source_id is not None and str(source_id) != service_node:
                    raise ValueError(
                        f"service {service_id} transfer source must be its service node"
                    )
                if target_id is not None and str(target_id) not in vehicles:
                    raise ValueError(
                        f"service {service_id} transfer targets unknown vehicle {target_id}"
                    )
            elif direction == "vehicle_to_node":
                if target_id is not None and str(target_id) != service_node:
                    raise ValueError(
                        f"service {service_id} transfer target must be its service node"
                    )
                if source_id is not None and str(source_id) not in vehicles:
                    raise ValueError(
                        f"service {service_id} transfer sources unknown vehicle {source_id}"
                    )
            else:
                raise ValueError(
                    f"service {service_id} uses unsupported transfer direction {direction!r}"
                )
        for vehicle_id, type_id in vehicle_type_of.items():
            if allowed_types and type_id not in allowed_types:
                continue
            available_tools = set(
                _string_list(vehicle_types[type_id].get("tool_ids"))
            )
            if not required_tools <= available_tools:
                continue
            binding_compatible = True
            for transfer in transfer_rows:
                direction = str(transfer.get("direction") or "")
                source_id = transfer.get("source_id")
                target_id = transfer.get("target_id")
                if direction == "node_to_vehicle":
                    if source_id is not None and str(source_id) != service_node:
                        raise ValueError(
                            f"service {service_id} transfer source must be its service node"
                        )
                    if target_id is not None and str(target_id) != vehicle_id:
                        binding_compatible = False
                elif direction == "vehicle_to_node":
                    if target_id is not None and str(target_id) != service_node:
                        raise ValueError(
                            f"service {service_id} transfer target must be its service node"
                        )
                    if source_id is not None and str(source_id) != vehicle_id:
                        binding_compatible = False
                else:
                    raise ValueError(
                        f"service {service_id} uses unsupported transfer direction {direction!r}"
                    )
            if not binding_compatible:
                continue
            for start in range(first, last + 1):
                if start + duration <= horizon:
                    service_starts.append((vehicle_id, service_id, start))

    mass_factor = {
        commodity_id: float(row.get("mass_equivalent_kg_per_unit", 0.0))
        for commodity_id, row in commodities.items()
    }
    propellant_commodity: dict[str, str | None] = {}
    load_capacity: dict[tuple[str, str], float | None] = {}
    reserve: dict[str, float] = {}
    dry_mass: dict[str, float] = {}
    for vehicle_id, vehicle in vehicles.items():
        type_row = vehicle_types[vehicle_type_of[vehicle_id]]
        propulsion = _mapping(type_row.get("propulsion") or {}, "propulsion")
        propellant = propulsion.get("propellant_commodity")
        propellant_commodity[vehicle_id] = str(propellant) if propellant else None
        reserve[vehicle_id] = float(propulsion.get("reserve_kg", 0.0))
        dry_mass[vehicle_id] = float(propulsion.get("dry_mass_kg", 0.0))
        cargo = _mapping(type_row.get("cargo_capacity") or {}, "cargo_capacity")
        for commodity_id in commodities:
            value: float | None = None
            if commodity_id in cargo:
                value = float(cargo[commodity_id])
            if commodity_id == propellant:
                value = float(propulsion.get("tank_capacity_kg", value or 0.0))
            load_capacity[vehicle_id, commodity_id] = value

    inventory_capacity = {
        (node_id, commodity_id): (
            float(row["inventory_capacity"][commodity_id])
            if commodity_id in (row.get("inventory_capacity") or {})
            else None
        )
        for node_id, row in nodes.items()
        for commodity_id in commodities
    }
    initial_inventory = {
        (node_id, commodity_id): float(
            (row.get("initial_inventory") or {}).get(commodity_id, 0.0)
        )
        for node_id, row in nodes.items()
        for commodity_id in commodities
    }
    initial_load = {
        (vehicle_id, commodity_id): float(
            (row.get("initial_load") or {}).get(commodity_id, 0.0)
        )
        for vehicle_id, row in vehicles.items()
        for commodity_id in commodities
    }

    relations = _fuel_relations(source.get("ir") or {}, routes, vehicle_types)
    for vehicle_id, route_id in allowed_vehicle_routes:
        type_id = vehicle_type_of[vehicle_id]
        propulsion = _mapping(vehicle_types[type_id].get("propulsion") or {}, "propulsion")
        if str(propulsion.get("fuel_model", "none")) not in {"none", ""}:
            if (route_id, type_id) not in relations:
                raise ValueError(
                    f"common IR is missing a fuel relation for route {route_id}, "
                    f"vehicle type {type_id}; SLO will not recompute route physics"
                )

    objective = deepcopy(source.get("objective") or problem.get("objective"))
    _validate_objective_contract(objective)

    # Refilling is a canonical action, not an implicit capability inferred
    # from co-location at a parking node.  Node-to-vehicle amounts therefore
    # come exclusively from a service PhysicalEffect.variable_transfers row
    # (VSTX below).  Keeping this legacy set empty prevents the MILP from
    # inventing actions that the CPN adapter cannot derive from the same input.
    refill_index: list[tuple[str, str, int]] = []

    lowered = {
        "schema_version": LOWERING_SCHEMA,
        "problem_id": str(source.get("problem_id") or _problem_id(problem)),
        "problem_hash": problem_hash,
        "route_table_hash": route_table_hash,
        "ir_hash": ir_hash,
        "canonical_interface_version": interface_version,
        "sets": {
            "N": tuple(nodes),
            "N_e": tuple(node_id for node_id, kind in node_type.items() if kind == "earth"),
            "N_p": tuple(node_id for node_id, kind in node_type.items() if kind == "parking"),
            "N_c": tuple(node_id for node_id, kind in node_type.items() if kind == "customer"),
            "V": tuple(vehicles),
            "K": ir_model.commodity_order,
            "A": tuple(
                sorted({(str(row["src"]), str(row["dst"])) for row in routes.values()})
            ),
            "Q": tuple(routes),
            "S": tuple(services),
            "T": tuple(range(horizon + 1)),
            "T_action": tuple(range(horizon)),
            "VQ": tuple(sorted(allowed_vehicle_routes)),
            "VST": tuple(sorted(service_starts)),
            "NVT_refill": tuple(refill_index),
        },
        "params": {
            "horizon_steps": horizon,
            "time": deepcopy(time),
            "nodes": nodes,
            "node_type": node_type,
            "commodities": commodities,
            "mass_factor": mass_factor,
            "vehicle_types": vehicle_types,
            "vehicles": vehicles,
            "vehicle_type_of": vehicle_type_of,
            "routes": routes,
            "q_avail": {
                (route_id, int(route["start_step"])): 1
                for route_id, route in routes.items()
            },
            "q_start_step": {
                route_id: int(route["start_step"])
                for route_id, route in routes.items()
            },
            "q_duration": {
                route_id: int(route["duration_steps"])
                for route_id, route in routes.items()
            },
            "q_arrival_step": {
                route_id: int(route["arrival_step"])
                for route_id, route in routes.items()
            },
            "q_route_id": {route_id: route_id for route_id in routes},
            "q_option_id": {
                route_id: str(route.get("option_id") or "default")
                for route_id, route in routes.items()
            },
            "q_cost_time": {
                (route_id, int(route["start_step"])): float(
                    route.get("cost", 0.0)
                )
                for route_id, route in routes.items()
            },
            "q_allowed_vehicles": {
                route_id: tuple(
                    vehicle_id
                    for vehicle_id, candidate_route_id in sorted(
                        allowed_vehicle_routes
                    )
                    if candidate_route_id == route_id
                )
                for route_id in routes
            },
            "services": services,
            "initial_inventory": initial_inventory,
            "inventory_capacity": inventory_capacity,
            "initial_load": initial_load,
            "load_capacity": load_capacity,
            "propellant_commodity": propellant_commodity,
            "reserve": reserve,
            "dry_mass": dry_mass,
            "fuel_relations": relations,
            "objective": objective,
            "verification": deepcopy(
                source.get("verification") or problem.get("verification") or {}
            ),
            "machines": deepcopy(problem["machines"]),
            "inventory_invariants": tuple(
                row for invariant in problem_model.verification.invariants
                if (row := resource_invariant(invariant, problem_model)) is not None
            ),
        },
        "source": deepcopy(source),
    }
    return lowered


def _fuel_relations(
    ir: Mapping[str, Any] | Any,
    routes: Mapping[str, Mapping[str, Any]],
    vehicle_types: Mapping[str, Mapping[str, Any]],
) -> dict[tuple[str, str], dict[str, Any]]:
    answer: dict[tuple[str, str], dict[str, Any]] = {}
    for arc in _dump(ir)["arcs"]:
        route_id = arc["route_opportunity_id"]
        type_id = arc["vehicle_type_id"]
        fuel = arc["fuel"]
        propulsion = vehicle_types[type_id].get("propulsion") or {}
        if fuel is not None:
            propellant = fuel["propellant_commodity"]
            fraction = fuel["propellant_fraction"]
            constant = fuel["fuel_constant_kg"]
            coefficients = fuel["fuel_load_coefficients"]
            formula = fuel["formula_id"]
            input_hash = fuel["input_hash"]
        elif arc["fixed_consumption_kg"] is not None:
            propellant = propulsion["propellant_commodity"]
            fraction = None
            constant = arc["fixed_consumption_kg"]
            coefficients = {}
            formula = "fixed_propellant_consumption.v1"
            input_hash = ""
        elif propulsion.get("fuel_model", "none") == "none":
            propellant = None
            fraction = None
            constant = 0.0
            coefficients = {}
            formula = "identity_no_propulsion.v1"
            input_hash = ""
        else:
            raise ValueError(f"missing common IR fuel relation for {route_id}/{type_id}")
        answer[route_id, type_id] = {
            "route_id": route_id,
            "vehicle_type_id": type_id,
            "propellant_commodity": propellant,
            "propellant_fraction": fraction,
            "constant_kg": float(constant),
            "load_coefficients": {key: float(value) for key, value in coefficients.items()},
            "formula_id": formula,
            "physics_record_id": arc["physics_record_id"],
            "input_hash": input_hash,
            "provenance": deepcopy(routes[route_id].get("provenance") or {}),
        }
    return answer


def _canonical_inputs(source: Mapping[str, Any]) -> tuple[GmcnfProblem, RouteTable, GmcnfIR]:
    """Validate serialized inputs before lowering; never calculate orbit physics."""
    problem = GmcnfProblem.model_validate(source["problem"])
    assert_publication_problem(problem)
    table = RouteTable.model_validate(source["route_table"])
    try:
        ir = GmcnfIR.model_validate(source["ir"])
    except ValueError as exc:
        raise ValueError("invalid common IR; SLO will not recompute route physics") from exc
    # compile_ir uses the existing route-table physics records, not trajectories.
    expected = compile_ir(problem, table)
    if ir != expected:
        raise ValueError("common IR differs from the canonical problem and route table; regenerate it")
    return problem, table, ir


def _dump(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        result = value.model_dump(mode="json", exclude_none=False)
    elif isinstance(value, Mapping):
        result = deepcopy(dict(value))
    else:
        raise TypeError(f"expected Pydantic model or mapping, got {type(value).__name__}")
    if not isinstance(result, dict):
        raise TypeError("model dump must be a mapping")
    return result


def _opportunity_rows(table: Mapping[str, Any]) -> list[dict[str, Any]]:
    for key in ("opportunities", "route_opportunities", "routes"):
        rows = table.get(key)
        if isinstance(rows, (list, tuple)):
            return [_dump(row) for row in rows]
    raise ValueError("route table does not contain opportunities")


def _entity_map(
    rows: Iterable[Mapping[str, Any]] | Any,
    label: str,
    *,
    allow_empty: bool = False,
) -> dict[str, dict[str, Any]]:
    if not isinstance(rows, (list, tuple)):
        raise ValueError(f"{label} collection must be a list")
    answer: dict[str, dict[str, Any]] = {}
    for raw in rows:
        row = _dump(raw)
        entity_id = str(row.get("id") or "")
        if not entity_id:
            raise ValueError(f"{label} is missing id")
        if entity_id in answer:
            raise ValueError(f"duplicate {label} id: {entity_id}")
        answer[entity_id] = row
    if not answer and not allow_empty:
        raise ValueError(f"at least one {label} is required")
    return answer


def _mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} must be a mapping")
    return dict(value)


def _required_hash(value: Any, label: str) -> str:
    text = str(value or "")
    if not text:
        raise ValueError(f"{label} is required")
    return text


def _problem_id(problem: Mapping[str, Any]) -> str:
    metadata = problem.get("metadata")
    if isinstance(metadata, Mapping):
        value = metadata.get("problem_id") or metadata.get("id")
        if value:
            return str(value)
    value = problem.get("problem_id")
    if value:
        return str(value)
    raise ValueError("problem metadata.problem_id is required")


def _string_list(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise ValueError("expected a list of identifiers")
    return tuple(str(item) for item in value)


def _validate_objective_contract(objective: Any) -> None:
    if objective is None:
        return
    row = _mapping(objective, "objective")
    supported_functions = {
        "profit.v1",
        "unit_profit_usd.v1",
        "sarton_ch4_action_profit_usd.v1",
    }
    function_id = str(row.get("function_id") or "")
    if function_id not in supported_functions:
        raise ValueError(f"unsupported GMCNF objective function {function_id!r}")
    supported_terms = {"route_cost", "service_revenue", "delay_cost"}
    coverage = _mapping(row.get("coverage") or {}, "objective coverage")
    additional = coverage.get("additional_terms") or []
    if additional:
        raise ValueError(
            f"unsupported GMCNF objective coverage terms: {sorted(map(str, additional))}"
        )
    unsupported_coverage = sorted(
        key
        for key, enabled in coverage.items()
        if key != "additional_terms" and bool(enabled) and key not in supported_terms
    )
    if unsupported_coverage:
        raise ValueError(
            f"unsupported GMCNF objective coverage terms: {unsupported_coverage}"
        )
    terms = _mapping(row.get("terms") or {}, "objective terms")
    unsupported_terms = sorted(
        key
        for key, coefficient in terms.items()
        if key not in supported_terms and float(coefficient) != 0.0
    )
    if unsupported_terms:
        raise ValueError(f"unsupported GMCNF objective coefficients: {unsupported_terms}")


__all__ = [
    "GmcnfIR",
    "GmcnfProblem",
    "LOWERING_SCHEMA",
    "RouteTable",
    "compile_from_gmcnf",
    "lower_to_current_slo",
]
