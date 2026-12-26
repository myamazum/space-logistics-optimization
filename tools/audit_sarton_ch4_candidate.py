"""Audit a Sarton Ch.4 MILP candidate against the reconstructed dataset."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from solver_oos_rev2 import load_dataset_module  # noqa: E402


def _read_json(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _service_node_map(data: dict[str, Any]) -> dict[str, str]:
    result: dict[str, str] = {}
    for node, services in data.get("params", {}).get("S_at_node", {}).items():
        for service in services:
            result[str(service)] = str(node)
    return result


def _required_tools(data: dict[str, Any], service: str) -> set[str]:
    gamma = data.get("params", {}).get("gamma", {})
    return {str(tool) for (service_id, tool), enabled in gamma.items() if str(service_id) == service and enabled}


def _vehicle_tools(data: dict[str, Any], vehicle: str) -> set[str]:
    e_v = data.get("params", {}).get("e_v", {})
    return {str(tool) for (vehicle_id, tool), enabled in e_v.items() if str(vehicle_id) == vehicle and enabled}


def _route_cost(data: dict[str, Any], route: dict[str, Any]) -> float:
    if "route_cost_usd" in route:
        return float(route["route_cost_usd"])
    route_id = str(route.get("route_id") or route.get("route"))
    params = data.get("params", {})
    for key, candidate_route_id in params.get("q_route_id", {}).items():
        if str(candidate_route_id) == route_id:
            return float(params.get("q_cost_time", {}).get(key, 0.0))
    return 0.0


def _candidate_routes(candidate: dict[str, Any]) -> list[dict[str, Any]]:
    routes = candidate.get("route_starts", []) or candidate.get("selected_routes", [])
    normalized: list[dict[str, Any]] = []
    for route in routes:
        item = dict(route)
        if "vehicle" not in item and "vehicle_id" in item:
            item["vehicle"] = item["vehicle_id"]
        if "route" not in item and "route_id" in item:
            item["route"] = item["route_id"]
        normalized.append(item)
    return normalized


def _candidate_services(candidate: dict[str, Any]) -> list[dict[str, Any]]:
    services = candidate.get("service_starts", []) or candidate.get("selected_services", [])
    normalized: list[dict[str, Any]] = []
    for service in services:
        item = dict(service)
        if "vehicle" not in item and "vehicle_id" in item:
            item["vehicle"] = item["vehicle_id"]
        if "service" not in item and "service_id" in item:
            item["service"] = item["service_id"]
        normalized.append(item)
    return normalized


def _timeline_events(candidate: dict[str, Any], data: dict[str, Any]) -> list[dict[str, Any]]:
    service_nodes = _service_node_map(data)
    duration_s = data.get("params", {}).get("duration_s", {})
    events: list[dict[str, Any]] = []
    for route in _candidate_routes(candidate):
        events.append({
            "kind": "route",
            "vehicle": str(route["vehicle"]),
            "step": int(route["start_step"]),
            "src": str(route["src"]),
            "dst": str(route["dst"]),
            "arrival_step": int(route["arrival_step"]),
            "route_id": str(route.get("route_id") or route.get("route")),
            "route": route,
        })
    for service in _candidate_services(candidate):
        service_id = str(service["service"])
        events.append({
            "kind": "service",
            "vehicle": str(service["vehicle"]),
            "step": int(service["start_step"]),
            "service": service_id,
            "node": service_nodes.get(service_id),
            "duration_steps": int(duration_s.get(service_id, 1)),
        })
    return sorted(events, key=lambda item: (item["vehicle"], item["step"], item["kind"], item.get("route_id", "")))


def audit_candidate(
    *,
    candidate: dict[str, Any],
    data: dict[str, Any],
    results: dict[str, Any],
    model_stats: dict[str, Any],
    objective_breakdown: dict[str, Any],
) -> dict[str, Any]:
    del model_stats
    params = data.get("params", {})
    initial_positions = params.get("vehicles_init", {})
    service_nodes = _service_node_map(data)
    service_windows = params.get("Ws", {})
    duration_s = params.get("duration_s", {})

    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    route_cost_total = 0.0
    selected_services = {str(item["service"]) for item in _candidate_services(candidate)}

    by_vehicle: dict[str, list[dict[str, Any]]] = {}
    for event in _timeline_events(candidate, data):
        by_vehicle.setdefault(event["vehicle"], []).append(event)

    for vehicle, events in sorted(by_vehicle.items()):
        node = str(initial_positions.get(vehicle, ""))
        free_step = 0
        for event in events:
            step = int(event["step"])
            if event["kind"] == "route":
                route_cost_total += _route_cost(data, event["route"])
                if step < free_step:
                    errors.append({
                        "vehicle": vehicle,
                        "kind": "route_overlap",
                        "route_id": event["route_id"],
                        "start_step": step,
                        "available_step": free_step,
                    })
                if node and event["src"] != node:
                    errors.append({
                        "vehicle": vehicle,
                        "kind": "route_continuity",
                        "route_id": event["route_id"],
                        "expected_src": node,
                        "actual_src": event["src"],
                        "start_step": step,
                    })
                node = event["dst"]
                free_step = max(free_step, int(event["arrival_step"]))
                continue

            service = event["service"]
            required_node = service_nodes.get(service)
            if step < free_step:
                errors.append({
                    "vehicle": vehicle,
                    "kind": "service_overlap",
                    "service": service,
                    "start_step": step,
                    "available_step": free_step,
                })
            if required_node is not None and node and required_node != node:
                errors.append({
                    "vehicle": vehicle,
                    "kind": "service_node_continuity",
                    "service": service,
                    "expected_node": node,
                    "actual_node": required_node,
                    "start_step": step,
                })
            if step not in set(service_windows.get(service, [])):
                errors.append({
                    "vehicle": vehicle,
                    "kind": "service_window",
                    "service": service,
                    "start_step": step,
                    "allowed_start_steps": list(service_windows.get(service, [])),
                })
            missing_tools = sorted(_required_tools(data, service) - _vehicle_tools(data, vehicle))
            if missing_tools:
                errors.append({
                    "vehicle": vehicle,
                    "kind": "service_tool_compatibility",
                    "service": service,
                    "missing_tools": missing_tools,
                })
            node = required_node or node
            free_step = max(free_step, step + int(duration_s.get(service, event["duration_steps"])))

    positive_revenue_services = {
        str(service)
        for service, revenue in params.get("r_s", {}).items()
        if float(revenue) > 0.0
    }
    unselected_positive = sorted(positive_revenue_services - selected_services)
    if unselected_positive:
        warnings.append({
            "kind": "unselected_positive_revenue_services",
            "services": unselected_positive,
        })

    breakdown_route_cost = objective_breakdown.get("components_usd", {}).get("route_cost")
    route_cost_matches = (
        breakdown_route_cost is None
        or abs(route_cost_total - float(breakdown_route_cost)) <= 1e-4
    )
    if not route_cost_matches:
        errors.append({
            "kind": "route_cost_mismatch",
            "route_cost_recomputed_usd": route_cost_total,
            "objective_breakdown_route_cost_usd": breakdown_route_cost,
        })

    components = objective_breakdown.get("components_usd", {})
    reconstructed_profit = None
    objective_matches_components = None
    if components:
        reconstructed_profit = (
            float(components.get("revenue", 0.0))
            - float(components.get("launch_cost", 0.0))
            - float(components.get("pdm_cost", 0.0))
            - float(components.get("delay_cost", 0.0))
            - float(components.get("depot_operating_cost", 0.0))
            - float(components.get("servicer_operating_cost", 0.0))
            - float(components.get("route_cost", 0.0))
        )
        objective_value = objective_breakdown.get("objective_value", results.get("objective_value"))
        objective_matches_components = (
            objective_value is None
            or abs(reconstructed_profit - float(objective_value)) <= 1e-4
        )
        if not objective_matches_components:
            errors.append({
                "kind": "objective_component_mismatch",
                "reconstructed_profit": reconstructed_profit,
                "objective_value": objective_value,
            })

    no_candidate_solution = (
        str(candidate.get("status", "")).lower() in {"infeasible", "no_solution"}
        and not _candidate_services(candidate)
        and not _candidate_routes(candidate)
    )
    service_resource_demands = params.get("service_resource_demands", {}) or candidate.get("service_resource_demands", {})
    customer_delivered_propellant_kg: dict[str, float] = {}
    commodity_provenance: dict[str, str] = {}
    for service in _candidate_services(candidate):
        service_id = str(service["service"])
        delivered = service.get("delivered_propellant_kg")
        provenance = service.get("delivered_propellant_provenance")
        if delivered is None:
            demand = service_resource_demands.get(service_id, {})
            delivered = demand.get("delivered_propellant_kg")
            provenance = provenance or demand.get("provenance")
        if delivered is None:
            continue
        node = service.get("node_id") or service_nodes.get(service_id) or service_id
        customer_delivered_propellant_kg[str(node)] = customer_delivered_propellant_kg.get(str(node), 0.0) + float(delivered)
        commodity_provenance[service_id] = str(provenance or "unknown")

    audit_status = "SKIP_INFEASIBLE" if no_candidate_solution else ("FAIL" if errors else ("WARN" if warnings else "PASS"))
    return {
        "schema_version": "sarton_ch4_candidate_audit.v1",
        "candidate_schema_version": candidate.get("schema_version"),
        "candidate_status": candidate.get("status"),
        "solver_status": results.get("status") or results.get("termination_condition"),
        "vehicle_timeline_valid": not any(item["kind"] in {"route_overlap", "service_overlap"} for item in errors),
        "route_arrival_continuity_valid": not any(
            item["kind"] in {"route_continuity", "service_node_continuity"} for item in errors
        ),
        "service_duration_valid": not any(item["kind"] == "service_overlap" for item in errors),
        "service_tool_compatibility_valid": not any(item["kind"] == "service_tool_compatibility" for item in errors),
        "service_window_valid": not any(item["kind"] == "service_window" for item in errors),
        "route_cost_recomputed_usd": route_cost_total,
        "route_cost_matches_objective": route_cost_matches,
        "objective_matches_components": objective_matches_components,
        "objective_reconstructed_profit_usd": reconstructed_profit,
        "unselected_positive_revenue_services": unselected_positive,
        "errors": errors,
        "warnings": warnings,
        "audit_status": audit_status,
        "commodity_policy": "audit_only_refueling_delivery" if customer_delivered_propellant_kg else "service_task_abstraction",
        "commodity_policy_note": (
            "Refueling delivery is audited from candidate/service_resource_demands fields only; "
            "it is not enforced as a solver commodity-flow constraint in Rev4.1."
        ),
        "customer_delivered_propellant_kg": customer_delivered_propellant_kg,
        "service_delivery_provenance": commodity_provenance,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-json", type=Path, required=True)
    parser.add_argument("--results-json", type=Path, default=None)
    parser.add_argument("--model-stats-json", type=Path, default=None)
    parser.add_argument("--objective-breakdown-json", type=Path, default=None)
    parser.add_argument("--dataset-module", default="data.dataset_sarton_ch4_shortterm_visible")
    parser.add_argument("--architecture", default="distributed")
    parser.add_argument("--horizon-steps", type=int, default=62)
    parser.add_argument("--canonical-route-table", type=str, default=None)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)

    candidate = _read_json(args.candidate_json)
    results = _read_json(args.results_json)
    model_stats = _read_json(args.model_stats_json)
    objective_path = args.objective_breakdown_json
    if objective_path is None and candidate.get("objective_breakdown_path"):
        candidate_path = Path(str(candidate["objective_breakdown_path"]))
        objective_path = candidate_path if candidate_path.is_absolute() else REPO_ROOT / candidate_path
    objective_breakdown = _read_json(objective_path)

    ds_mod = load_dataset_module(args.dataset_module)
    data = ds_mod.dataset(
        architecture=args.architecture,
        horizon_steps=args.horizon_steps,
        canonical_route_table=args.canonical_route_table,
    )
    payload = audit_candidate(
        candidate=candidate,
        data=data,
        results=results,
        model_stats=model_stats,
        objective_breakdown=objective_breakdown,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
