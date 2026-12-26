"""Candidate extraction helpers for the Sarton Ch.4 MILP compatibility runner.

The public CLI in :mod:`space_logistics_optimization.milp.sarton_runner` still
owns argument parsing, solver invocation, and file I/O.  This module isolates
candidate-solution reconstruction so that the runner is not a single monolithic
script and can be tested without importing Pyomo.
"""

from __future__ import annotations

import re
from typing import Any


def _objective_mode_for_data(data: dict[str, Any]) -> str:
    params = data.get("params", {})
    if not bool(params.get("enable_service_payload_constraints", False)):
        return "rev4_route_service_only"
    if float(params.get("payload_procurement_cost_usd_per_kg", 0.0) or 0.0) > 0.0:
        return "rev43_payload_with_procurement"
    return "rev43_payload_no_procurement"



_H_NAME_RE = re.compile(r"^h\(\(_(?P<service>.+)____(?P<vehicle>[^_]+)___(?P<tau>\d+)\)\)$")
_YQ_NAME_RE = re.compile(
    r"^y_q\(\(_(?P<vehicle>.+?)___(?P<arc>\d+)__(?P<time>\d+)___(?P<q>.+)_\)\)$"
)
_YPLUS_NAME_RE = re.compile(r"^y_plus\(\(_(?P<vehicle>.+?)___(?P<arc>\d+)__(?P<time>\d+)\)\)$")
_PAYLOAD_LOAD_NAME_RE = re.compile(r"^payload_load_at_depot\(\(_(?P<vehicle>.+?)___(?P<time>\d+)\)\)$")


def _clean_var_name(name: str) -> str:
    return name.strip().strip("'\"")


def _route_record(
    *,
    data: dict[str, Any],
    vehicle: str,
    arc_idx: int,
    start_step: int,
    q: str,
    source: str,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    arcs = [tuple(arc) for arc in data.get("sets", {}).get("A", [])]
    params = data.get("params", {})
    if arc_idx < 0 or arc_idx >= len(arcs):
        return None, {
            "vehicle": vehicle,
            "arc_idx": arc_idx,
            "start_step": start_step,
            "option_id": q,
            "reason": "arc_idx_out_of_range",
        }
    arc = arcs[arc_idx]
    if arc[0] == arc[1]:
        return None, None
    key = (arc, start_step, q)
    route_id = params.get("q_route_id", {}).get(key)
    if not route_id:
        return None, {
            "vehicle": vehicle,
            "src": arc[0],
            "dst": arc[1],
            "start_step": start_step,
            "option_id": q,
            "reason": "missing_q_route_id",
        }
    duration = int(params.get("q_duration", {}).get(key, 1))
    arrival = int(params.get("q_arrival_step", {}).get(key, start_step + duration))
    return {
        "vehicle": vehicle,
        "route_id": str(route_id),
        "route": str(route_id),
        "src": arc[0],
        "dst": arc[1],
        "start_step": int(start_step),
        "arrival_step": arrival,
        "duration_steps": duration,
        "option_id": q,
        "route_cost_usd": float(params.get("q_cost_time", {}).get(key, params.get("q_cost", {}).get((arc, q), 0.0))),
        "propellant_kg_at_2100kg": float(params.get("q_propellant_kg", {}).get(key, 0.0)),
        "vehicle_bipropellant_kg": float(params.get("q_propellant_kg", {}).get(key, 0.0)),
        "source": source,
    }, None


def _candidate_from_solution_records(
    *,
    data: dict[str, Any],
    service_starts: list[dict[str, Any]],
    route_starts: list[dict[str, Any]],
    missing_routes: list[dict[str, Any]],
    resource_solution: dict[str, Any] | None = None,
    method: str,
    result_payload: dict[str, Any],
    schema_version: str = "sarton_ch4_candidate_solution.v2",
    objective_breakdown_path: str | None = None,
) -> dict[str, Any]:
    route_starts = sorted(
        route_starts,
        key=lambda item: (item["vehicle"], int(item["start_step"]), item["route_id"]),
    )
    route_tiebreaker = data.get("params", {}).get("route_tiebreaker", "none")
    route_tiebreaker_epsilon = float(data.get("params", {}).get("route_tiebreaker_epsilon", 0.0) or 0.0)
    service_starts = sorted(
        service_starts,
        key=lambda item: (item["vehicle"], int(item["start_step"]), item["service"]),
    )
    payload = {
        "schema_version": schema_version,
        "objective_mode": _objective_mode_for_data(data),
        "method": method,
        "source": "space-logistics-optimization/src/solver_oos_rev2.py",
        "scenario_id": "sarton_ch4_shortterm_visible_cpnz3",
        "source_milp_scenario_id": data.get("meta", {}).get("scenario_id"),
        "status": str(result_payload.get("status") or result_payload.get("termination_condition") or "UNKNOWN"),
        "objective_value": result_payload.get("objective_value"),
        "primary_objective_value": result_payload.get("primary_objective_value"),
        "service_starts": service_starts,
        "route_starts": route_starts,
        "diagnostics": {
            "service_start_count": len(service_starts),
            "route_start_count": len(route_starts),
            "self_arc_fire_count": 0,
            "missing_route_ids": missing_routes,
            "audit_status": "NOT_RUN",
        },
        "solver": {
            key: value
            for key, value in result_payload.items()
            if key not in {"selected_variables", "model_stats"}
        },
    }
    payload["route_tiebreaker"] = {
        "policy": str(route_tiebreaker),
        "epsilon": route_tiebreaker_epsilon,
        "primary_objective_value": result_payload.get("primary_objective_value"),
        "objective_value_includes_tiebreaker": route_tiebreaker != "none" and route_tiebreaker_epsilon > 0.0,
    }
    if schema_version in {
        "sarton_ch4_candidate_solution.v2",
        "sarton_ch4_candidate_solution.v3",
        "sarton_ch4_candidate_solution.v4",
    }:
        payload["objective_breakdown_path"] = objective_breakdown_path
        payload["vehicle_timeline"] = _vehicle_timeline(
            data=data,
            service_starts=service_starts,
            route_starts=route_starts,
        )
        payload["self_arc_fires"] = []
    if schema_version in {"sarton_ch4_candidate_solution.v3", "sarton_ch4_candidate_solution.v4"}:
        payload.update(_candidate_v3_extension(data=data, route_starts=route_starts, service_starts=service_starts))
    if schema_version == "sarton_ch4_candidate_solution.v4":
        payload.update(
            _candidate_v4_extension(
                data=data,
                route_starts=route_starts,
                service_starts=service_starts,
                resource_solution=resource_solution,
            )
        )
    return payload


def _service_node_map(data: dict[str, Any]) -> dict[str, str]:
    result: dict[str, str] = {}
    for node, services in data.get("params", {}).get("S_at_node", {}).items():
        for service in services:
            result[str(service)] = str(node)
    return result


def _vehicle_timeline(
    *,
    data: dict[str, Any],
    service_starts: list[dict[str, Any]],
    route_starts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    service_nodes = _service_node_map(data)
    durations = data.get("params", {}).get("duration_s", {})
    events: list[dict[str, Any]] = []
    for route in route_starts:
        events.append({
            "vehicle": str(route["vehicle"]),
            "step": int(route["start_step"]),
            "node": str(route["src"]),
            "mode": "route_start",
            "route": str(route.get("route_id") or route.get("route")),
            "src": str(route["src"]),
            "dst": str(route["dst"]),
            "arrival_step": int(route["arrival_step"]),
        })
        events.append({
            "vehicle": str(route["vehicle"]),
            "step": int(route["arrival_step"]),
            "node": str(route["dst"]),
            "mode": "route_arrival",
            "route": str(route.get("route_id") or route.get("route")),
            "src": str(route["src"]),
            "dst": str(route["dst"]),
            "start_step": int(route["start_step"]),
        })
    for service in service_starts:
        service_id = str(service["service"])
        start = int(service["start_step"])
        duration = int(durations.get(service_id, 1))
        node = service_nodes.get(service_id)
        events.append({
            "vehicle": str(service["vehicle"]),
            "step": start,
            "node": node,
            "mode": "service_start",
            "service": service_id,
            "duration_steps": duration,
        })
        events.append({
            "vehicle": str(service["vehicle"]),
            "step": start + duration,
            "node": node,
            "mode": "service_end",
            "service": service_id,
            "duration_steps": duration,
        })
    return sorted(
        events,
        key=lambda item: (
            str(item["vehicle"]),
            int(item["step"]),
            str(item["mode"]),
            str(item.get("route") or item.get("service") or ""),
        ),
    )

def _candidate_v3_extension(
    *,
    data: dict[str, Any],
    route_starts: list[dict[str, Any]],
    service_starts: list[dict[str, Any]],
) -> dict[str, Any]:
    params = data.get("params", {})
    service_nodes = _service_node_map(data)
    duration_s = params.get("duration_s", {})
    revenue = params.get("r_s", {})
    demands = params.get("service_resource_demands", {})
    selected_routes = [
        {
            "route_id": str(route.get("route_id") or route.get("route")),
            "vehicle_id": str(route["vehicle"]),
            "src": str(route["src"]),
            "dst": str(route["dst"]),
            "start_step": int(route["start_step"]),
            "duration_steps": int(route["duration_steps"]),
            "arrival_step": int(route["arrival_step"]),
            "propellant_kg": float(route.get("propellant_kg_at_2100kg", 0.0)),
            "vehicle_bipropellant_kg": float(route.get("vehicle_bipropellant_kg", route.get("propellant_kg_at_2100kg", 0.0))),
            "route_cost_usd": float(route.get("route_cost_usd", 0.0)),
        }
        for route in route_starts
    ]
    selected_services = []
    for service in service_starts:
        service_id = str(service["service"])
        start = int(service["start_step"])
        duration = int(duration_s.get(service_id, 1))
        demand = demands.get(service_id, {})
        selected_services.append({
            "service_id": service_id,
            "vehicle_id": str(service["vehicle"]),
            "node_id": service_nodes.get(service_id),
            "start_step": start,
            "duration_steps": duration,
            "finish_step": start + duration - 1,
            "revenue_usd": float(revenue.get(service_id, 0.0)),
            "delivered_propellant_kg": demand.get("delivered_propellant_kg"),
            "delivered_propellant_provenance": demand.get("provenance"),
        })
    return {
        "time": {
            "dt_days": data.get("meta", {}).get("time", {}).get("dt_days", 2),
            "horizon_steps": data.get("meta", {}).get("time", {}).get("analysis_horizon_steps"),
        },
        "selected_routes": selected_routes,
        "selected_services": selected_services,
        "service_resource_demands": demands,
        "resource_aliases": {
            "vehicle_bipropellant_kg": {
                "source": "canonical_route_table.propellant_kg_at_2100kg",
                "scope": "vehicle-route",
                "meaning": "route transfer propellant consumption estimate; distinct from refueling service payload",
            }
        },
        "refill_events": [],
        "timeline": {
            "vehicle_position": _vehicle_position_timeline(data=data, route_starts=route_starts),
            "vehicle_propellant": {"status": "not_applicable", "reason": "MILP candidate v3 audit-only export"},
            "depot_inventory": {"status": "not_applicable", "reason": "commodity constraints not enabled"},
            "customer_inventory": _customer_inventory_timeline(service_starts=service_starts, demands=demands),
            "service_active": _service_active_timeline(data=data, service_starts=service_starts),
        },
        "objective_breakdown_usd": {},
        "audit": {},
    }


def _vehicle_position_timeline(*, data: dict[str, Any], route_starts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    horizon = int(data.get("meta", {}).get("time", {}).get("analysis_horizon_steps", 0) or 0)
    positions = dict(data.get("params", {}).get("vehicles_init", {}))
    events_by_vehicle: dict[str, list[dict[str, Any]]] = {}
    for route in route_starts:
        events_by_vehicle.setdefault(str(route["vehicle"]), []).append(route)
    timeline: list[dict[str, Any]] = []
    for vehicle in sorted(data.get("sets", {}).get("V", [])):
        route_events = sorted(events_by_vehicle.get(str(vehicle), []), key=lambda item: int(item["start_step"]))
        idx = 0
        current = positions.get(vehicle)
        in_flight_until = None
        in_flight_route = None
        for step in range(horizon + 1):
            while idx < len(route_events) and int(route_events[idx]["arrival_step"]) <= step:
                current = route_events[idx]["dst"]
                in_flight_until = None
                in_flight_route = None
                idx += 1
            next_route = route_events[idx] if idx < len(route_events) else None
            if next_route is not None and int(next_route["start_step"]) <= step < int(next_route["arrival_step"]):
                in_flight_until = int(next_route["arrival_step"])
                in_flight_route = str(next_route.get("route_id") or next_route.get("route"))
                node = None
            else:
                node = current
            timeline.append({
                "vehicle_id": str(vehicle),
                "step": step,
                "node_id": node,
                "in_flight": in_flight_route is not None and in_flight_until is not None and step < in_flight_until,
                "route_id": in_flight_route,
            })
    return timeline


def _service_active_timeline(*, data: dict[str, Any], service_starts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    duration_s = data.get("params", {}).get("duration_s", {})
    timeline: list[dict[str, Any]] = []
    for service in service_starts:
        service_id = str(service["service"])
        start = int(service["start_step"])
        duration = int(duration_s.get(service_id, 1))
        for step in range(start, start + duration):
            timeline.append({
                "service_id": service_id,
                "vehicle_id": str(service["vehicle"]),
                "step": step,
                "active": True,
            })
    return timeline


def _customer_inventory_timeline(*, service_starts: list[dict[str, Any]], demands: dict[str, Any]) -> list[dict[str, Any]]:
    timeline = []
    for service in service_starts:
        service_id = str(service["service"])
        demand = demands.get(service_id)
        if not demand:
            continue
        timeline.append({
            "service_id": service_id,
            "step": int(service["start_step"]),
            "delivered_propellant_kg": float(demand.get("delivered_propellant_kg", 0.0)),
            "provenance": demand.get("provenance"),
        })
    return timeline


def _normalised_refill_events(
    *,
    data: dict[str, Any],
    route_starts: list[dict[str, Any]],
    resource_solution: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    if not resource_solution:
        return []
    raw_loads = resource_solution.get("payload_load_at_depot") or []
    if not isinstance(raw_loads, list):
        return []

    params = data.get("params", {})
    depot_nodes = {str(node) for node in params.get("service_payload_depot_nodes", []) or []}
    if not depot_nodes:
        depot_nodes = {"DEPOT_170W"}
    routes_by_vehicle_start: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for route in route_starts:
        if str(route.get("src")) not in depot_nodes:
            continue
        key = (str(route["vehicle"]), int(route["start_step"]))
        routes_by_vehicle_start.setdefault(key, []).append(route)

    events: list[dict[str, Any]] = []
    for idx, load in enumerate(raw_loads):
        if not isinstance(load, dict):
            continue
        amount = float(
            load.get("service_payload_loaded_kg", load.get("value_kg", load.get("value", 0.0)))
        )
        if abs(amount) <= 1e-6:
            continue
        vehicle = str(load.get("vehicle") or load.get("vehicle_id"))
        step = int(load.get("step", load.get("start_step", 0)))
        matched_routes = routes_by_vehicle_start.get((vehicle, step), [])
        route = matched_routes[0] if len(matched_routes) == 1 else None
        node_id = str(route.get("src")) if route is not None else str(next(iter(sorted(depot_nodes))))
        effect_step = int(route["arrival_step"]) if route is not None else step + 1
        event = {
            "event_id": f"refill_{vehicle}_{step}_{idx}",
            "vehicle_id": vehicle,
            "node_id": node_id,
            "step": step,
            "load_step": step,
            "effect_step": effect_step,
            "service_payload_loaded_kg": amount,
            "policy": str(params.get("service_payload_policy", "initial_full_payload")),
            "timing": "route_arrival_snapshot" if route is not None else "milp_balance_step_plus_one",
            "binding_status": "matched_depot_departure_route" if route is not None else "unmatched_depot_presence",
            "source": str(load.get("source", "milp_payload_load_at_depot")),
        }
        if route is not None:
            event.update(
                {
                    "route_id": str(route.get("route_id") or route.get("route")),
                    "route": str(route.get("route_id") or route.get("route")),
                    "src": str(route["src"]),
                    "dst": str(route["dst"]),
                    "route_start_step": int(route["start_step"]),
                    "route_arrival_step": int(route["arrival_step"]),
                    "route_duration_steps": int(route["duration_steps"]),
                }
            )
        events.append(event)
    return sorted(events, key=lambda item: (int(item["effect_step"]), item["vehicle_id"], item["event_id"]))


def _candidate_v4_extension(
    *,
    data: dict[str, Any],
    route_starts: list[dict[str, Any]],
    service_starts: list[dict[str, Any]],
    resource_solution: dict[str, Any] | None = None,
) -> dict[str, Any]:
    params = data.get("params", {})
    refill_events = _normalised_refill_events(
        data=data,
        route_starts=route_starts,
        resource_solution=resource_solution,
    )
    resource_timeline = _service_payload_resource_timeline(
        data=data,
        service_starts=service_starts,
        refill_events=refill_events,
    )
    timeline = {
        "vehicle_service_payload_kg": resource_timeline["vehicle_service_payload_kg"],
        "customer_received_propellant_kg": resource_timeline["customer_received_propellant_kg"],
        "depot_service_payload_inventory_kg": resource_timeline["depot_service_payload_inventory_kg"],
    }
    return {
        "schema_notes": [
            "candidate v4 promotes reconstructed refueling payload semantics from audit metadata to explicit resource timeline.",
            "Service payload deltas are recorded on the snapshot step start_step + duration_steps, matching CPN/Z3 fixed service effects.",
        ],
        "commodity_constraints": {
            "status": "constraint_enabled" if params.get("enable_service_payload_constraints") else "exported_from_dataset_assumptions",
            "vehicle_resource": str(params.get("service_payload_resource", "service_payload_kg")),
            "customer_resource": str(params.get("customer_received_resource", "customer_received_propellant_kg")),
            "payload_policy": str(params.get("service_payload_policy", "initial_full_payload")),
            "refill_mode": str(params.get("service_payload_refill_mode", "none")),
            "delivery_step": str(params.get("service_payload_delivery_step", "finish")),
            "initial_service_payload_kg": params.get("initial_service_payload_kg", {}),
            "service_payload_capacity_kg": params.get("service_payload_capacity_kg", {}),
            "depot_service_payload_inventory_kg": params.get("depot_service_payload_inventory_kg", {}),
        },
        "refill_events": refill_events,
        "resource_timeline": resource_timeline,
        "timeline_v4": timeline,
    }


def _service_payload_resource_timeline(
    *,
    data: dict[str, Any],
    service_starts: list[dict[str, Any]],
    refill_events: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    params = data.get("params", {})
    horizon = int(
        data.get("meta", {}).get("time", {}).get("analysis_horizon_steps")
        or max(data.get("sets", {}).get("T", [0]))
    )
    vehicles = [str(vehicle) for vehicle in data.get("sets", {}).get("V", [])]
    customers = [str(node) for node in data.get("sets", {}).get("N_c", [])]
    depot_nodes = [str(node) for node in params.get("service_payload_depot_nodes", []) or []]
    duration_s = params.get("duration_s", {}) or {}
    service_nodes = _service_node_map(data)
    demands = params.get("service_resource_demands", {}) or {}
    initial_payload = {
        str(vehicle): float(value)
        for vehicle, value in (params.get("initial_service_payload_kg", {}) or {}).items()
    }
    depot_inventory = {
        str(node): float(value)
        for node, value in (params.get("depot_service_payload_inventory_kg", {}) or {}).items()
    }

    vehicle_events: dict[int, list[tuple[str, float, str]]] = {}
    customer_events: dict[int, list[tuple[str, float, str]]] = {}
    depot_events: dict[int, list[tuple[str, float, str]]] = {}
    delivery_events = []
    refill_event_list = list(refill_events or [])
    for event in refill_event_list:
        amount = float(event.get("service_payload_loaded_kg", 0.0))
        if amount <= 0.0:
            continue
        effect_step = int(event.get("effect_step", int(event.get("step", 0)) + 1))
        vehicle = str(event["vehicle_id"])
        node = str(event["node_id"])
        event_id = str(event.get("event_id", f"refill_{vehicle}_{effect_step}"))
        vehicle_events.setdefault(effect_step, []).append((vehicle, amount, event_id))
        depot_events.setdefault(effect_step, []).append((node, -amount, event_id))

    for service in service_starts:
        service_id = str(service["service"])
        demand = float((demands.get(service_id) or {}).get("delivered_propellant_kg", 0.0))
        if demand <= 0.0:
            continue
        vehicle = str(service["vehicle"])
        node = service_nodes.get(service_id)
        if node is None:
            continue
        effect_step = int(service["start_step"]) + int(duration_s.get(service_id, 1))
        vehicle_events.setdefault(effect_step, []).append((vehicle, -demand, service_id))
        customer_events.setdefault(effect_step, []).append((str(node), demand, service_id))
        delivery_events.append({
            "service_id": service_id,
            "vehicle_id": vehicle,
            "node_id": str(node),
            "effect_step": effect_step,
            "delivered_propellant_kg": demand,
        })

    vehicle_values = {vehicle: float(initial_payload.get(vehicle, 0.0)) for vehicle in vehicles}
    customer_values = {node: 0.0 for node in customers}
    depot_values = {node: float(depot_inventory.get(node, 0.0)) for node in depot_nodes}
    vehicle_timeline = []
    customer_timeline = []
    depot_timeline = []
    for step in range(horizon + 1):
        for vehicle, delta, _service_id in vehicle_events.get(step, []):
            vehicle_values[vehicle] = vehicle_values.get(vehicle, 0.0) + delta
        for node, delta, _service_id in customer_events.get(step, []):
            customer_values[node] = customer_values.get(node, 0.0) + delta
        for node, delta, _event_id in depot_events.get(step, []):
            depot_values[node] = depot_values.get(node, 0.0) + delta
        for vehicle in vehicles:
            vehicle_timeline.append({
                "vehicle_id": vehicle,
                "step": step,
                "value_kg": vehicle_values.get(vehicle, 0.0),
            })
        for node in customers:
            customer_timeline.append({
                "node_id": node,
                "step": step,
                "value_kg": customer_values.get(node, 0.0),
            })
        for node in depot_nodes:
            depot_timeline.append({
                "node_id": node,
                "step": step,
                "value_kg": depot_values.get(node, 0.0),
            })

    return {
        "schema_version": "sarton_ch4_resource_timeline.v1",
        "semantics": {
            "snapshot_step": "state after all events ending at step-1",
            "service_payload_effect_step": "start_step + duration_steps",
            "depot_refill_effect_step": "route_arrival_step for matched depot-departure routes; otherwise load_step + 1",
            "depot_refill_policy": str(params.get("service_payload_policy", "initial_full_payload")),
        },
        "vehicle_service_payload_kg": vehicle_timeline,
        "customer_received_propellant_kg": customer_timeline,
        "depot_service_payload_inventory_kg": depot_timeline,
        "refill_events": sorted(refill_event_list, key=lambda item: (int(item.get("effect_step", 0)), str(item.get("event_id", "")))),
        "delivery_events": sorted(delivery_events, key=lambda item: (item["effect_step"], item["service_id"], item["vehicle_id"])),
    }


def _candidate_from_symbolic_vars(
    selected_vars: list[dict[str, Any]],
    *,
    data: dict[str, Any],
    result_payload: dict[str, Any],
    schema_version: str = "sarton_ch4_candidate_solution.v2",
    objective_breakdown_path: str | None = None,
) -> dict[str, Any]:
    service_starts: list[dict[str, Any]] = []
    route_starts: list[dict[str, Any]] = []
    missing_routes: list[dict[str, Any]] = []
    payload_loads: list[dict[str, Any]] = []
    for item in selected_vars:
        value = float(item.get("value", 0.0))
        if abs(value) <= 1e-6:
            continue
        name = _clean_var_name(str(item.get("name", "")))
        h_match = _H_NAME_RE.match(name)
        if h_match:
            if value <= 0.5:
                continue
            service_starts.append({
                "vehicle": h_match.group("vehicle"),
                "service": h_match.group("service"),
                "start_step": int(h_match.group("tau")),
                "value": value,
            })
            continue
        yq_match = _YQ_NAME_RE.match(name)
        if yq_match:
            if value <= 0.5:
                continue
            route, missing = _route_record(
                data=data,
                vehicle=yq_match.group("vehicle"),
                arc_idx=int(yq_match.group("arc")),
                start_step=int(yq_match.group("time")),
                q=yq_match.group("q"),
                source="pyscipopt_symbolic_lp_solution",
            )
            if route is not None:
                route["value"] = value
                route_starts.append(route)
            if missing is not None:
                missing["value"] = value
                missing_routes.append(missing)
            continue
        payload_load_match = _PAYLOAD_LOAD_NAME_RE.match(name)
        if payload_load_match:
            payload_loads.append({
                "vehicle_id": payload_load_match.group("vehicle"),
                "step": int(payload_load_match.group("time")),
                "service_payload_loaded_kg": value,
                "source": "pyscipopt_symbolic_lp_solution",
            })
    return _candidate_from_solution_records(
        data=data,
        service_starts=service_starts,
        route_starts=route_starts,
        missing_routes=missing_routes,
        resource_solution={"payload_load_at_depot": payload_loads},
        method="space_logistics_pyomo_pyscipopt",
        result_payload=result_payload,
        schema_version=schema_version,
        objective_breakdown_path=objective_breakdown_path,
    )


def _safe_var_value(var: Any, default: float = 0.0) -> float:
    """Read a Pyomo-like variable value without importing Pyomo at module import time."""
    value = getattr(var, "value", None)
    return default if value is None else value


def _candidate_from_pyomo_values(
    model: Any,
    *,
    data: dict[str, Any],
    result_payload: dict[str, Any],
    schema_version: str = "sarton_ch4_candidate_solution.v2",
    objective_breakdown_path: str | None = None,
) -> dict[str, Any]:
    service_starts: list[dict[str, Any]] = []
    route_starts: list[dict[str, Any]] = []
    missing_routes: list[dict[str, Any]] = []
    payload_loads: list[dict[str, Any]] = []
    for (service, vehicle, tau), var in getattr(model, "h", {}).items():
        value = float(_safe_var_value(var, 0.0))
        if value > 0.5:
            service_starts.append({
                "vehicle": str(vehicle),
                "service": str(service),
                "start_step": int(tau),
                "value": value,
            })
    for (vehicle, arc_idx, start_step, q), var in getattr(model, "y_q", {}).items():
        value = float(_safe_var_value(var, 0.0))
        if value <= 0.5:
            continue
        route, missing = _route_record(
            data=data,
            vehicle=str(vehicle),
            arc_idx=int(arc_idx),
            start_step=int(start_step),
            q=str(q),
            source="pyomo_solver_solution",
        )
        if route is not None:
            route["value"] = value
            route_starts.append(route)
        if missing is not None:
            missing["value"] = value
            missing_routes.append(missing)
    for (vehicle, step), var in getattr(model, "payload_load_at_depot", {}).items():
        value = float(_safe_var_value(var, 0.0))
        if value <= 1e-6:
            continue
        payload_loads.append({
            "vehicle_id": str(vehicle),
            "step": int(step),
            "service_payload_loaded_kg": value,
            "source": "pyomo_solver_solution",
        })
    return _candidate_from_solution_records(
        data=data,
        service_starts=service_starts,
        route_starts=route_starts,
        missing_routes=missing_routes,
        resource_solution={"payload_load_at_depot": payload_loads},
        method=f"space_logistics_pyomo_{result_payload.get('solver', 'solver')}",
        result_payload=result_payload,
        schema_version=schema_version,
        objective_breakdown_path=objective_breakdown_path,
    )
