"""Export MILP producer results as a stable cross-repository bundle."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from space_logistics_optimization import __version__
from space_logistics_optimization.core.schemas import MilpResultBundle


def build_milp_result_bundle(
    *,
    case_id: str,
    scenario_id: str,
    candidate: dict[str, Any],
    objective: dict[str, Any],
    solve_result: dict[str, Any],
    dt_days: float = 2.0,
    planning_horizon_days: float | None = 100.0,
    dataset_metadata: dict[str, Any] | None = None,
    raw_paths: dict[str, str] | None = None,
    reproducibility: dict[str, Any] | None = None,
    allow_empty_action_set: bool = False,
) -> MilpResultBundle:
    _validate_export_inputs(
        case_id=case_id,
        scenario_id=scenario_id,
        candidate=candidate,
        objective=objective,
        solve_result=solve_result,
        allow_empty_action_set=allow_empty_action_set,
    )
    solver_payload = (
        solve_result.get("solver")
        if isinstance(solve_result.get("solver"), dict)
        else {}
    )
    solver_name = (
        solver_payload.get("name")
        or solve_result.get("solver")
        or solve_result.get("solver_name")
        or "unknown"
    )
    normalized_dataset_metadata = dict(dataset_metadata or {})
    if isinstance(candidate.get("commodity_constraints"), dict):
        normalized_dataset_metadata.setdefault(
            "commodity_constraints", dict(candidate["commodity_constraints"])
        )

    bundle = MilpResultBundle(
        case_id=case_id,
        scenario_id=scenario_id,
        dt_days=dt_days,
        planning_horizon_days=planning_horizon_days,
        dataset_metadata=normalized_dataset_metadata,
        solver={
            "name": str(solver_name),
            "solver": str(solver_name),
            "status": str(solve_result.get("status") or "unknown"),
            "objective_value": _optional_float(solve_result.get("objective_value")),
            "gap": _optional_float(solve_result.get("gap")),
            "solving_time_sec": _optional_float(
                solve_result.get("solving_time") or solve_result.get("solving_time_sec")
            ),
            "node_count": _optional_int(
                solve_result.get("nodes") or solve_result.get("node_count")
            ),
        },
        objective={
            "objective_usd": _objective_usd(objective, solve_result),
            "components_usd": {
                str(key): float(value)
                for key, value in (objective.get("components_usd") or {}).items()
            },
            "route_cost_usd_by_vehicle": {
                str(key): float(value)
                for key, value in (
                    objective.get("route_cost_usd_by_vehicle") or {}
                ).items()
            },
            "service_delay_cost_usd": {
                str(key): float(value)
                for key, value in (
                    objective.get("service_delay_cost_usd") or {}
                ).items()
            },
            "function_id": str(
                objective.get("function_id") or "sarton_ch4_shortterm_profit.v1"
            ),
            "sense": str(objective.get("sense") or "maximize"),
            "unit": str(objective.get("unit") or "USD"),
            "coverage": _objective_coverage(objective),
            "notes": _objective_notes(objective),
        },
        selected_routes=[
            _normalize_route(row, dt_days=dt_days)
            for row in candidate.get("selected_routes", [])
        ],
        selected_services=[
            _normalize_service(row, objective=objective, dt_days=dt_days)
            for row in candidate.get("selected_services", [])
        ],
        raw_paths=raw_paths or {},
        producer={
            "tool": "space-logistics-optimization",
            "package_version": __version__,
            "schema_version": "space_logistics.milp_result_bundle.v1",
        },
        reproducibility={
            "scenario_sha256": None,
            "milp_candidate_sha256": None,
            "route_table_sha256": None,
            "objective_contract_sha256": None,
            "solver_name": str(solver_name),
            "solver_version": solve_result.get("solver_version"),
            "random_seed": solve_result.get("random_seed"),
            "constraint_order_hash": solve_result.get("constraint_order_hash"),
            **(reproducibility or {}),
        },
    )
    return bundle


def _validate_export_inputs(
    *,
    case_id: str,
    scenario_id: str,
    candidate: dict[str, Any],
    objective: dict[str, Any],
    solve_result: dict[str, Any],
    allow_empty_action_set: bool,
) -> None:
    if not case_id:
        raise ValueError("case_id is required")
    if not scenario_id:
        raise ValueError("scenario_id is required")
    schema_version = str(candidate.get("schema_version") or "")
    recognized = (
        schema_version.startswith("sarton_ch4_candidate_solution.")
        or schema_version == "cpnz3.milp_candidate.v1"
    )
    if not recognized:
        raise ValueError(
            f"unrecognized candidate schema_version: {schema_version or '<missing>'}"
        )

    routes = list(candidate.get("selected_routes") or [])
    services = list(candidate.get("selected_services") or [])
    if not allow_empty_action_set and (not routes or not services):
        raise ValueError(
            "candidate JSON must contain non-empty selected_routes and selected_services"
        )
    missing_route_ids = [
        idx for idx, row in enumerate(routes) if not row.get("route_id")
    ]
    missing_service_ids = [
        idx for idx, row in enumerate(services) if not row.get("service_id")
    ]
    if missing_route_ids:
        raise ValueError(
            f"candidate selected_routes missing route_id at rows {missing_route_ids}"
        )
    if missing_service_ids:
        raise ValueError(
            f"candidate selected_services missing service_id at rows {missing_service_ids}"
        )

    diagnostics = (
        candidate.get("diagnostics")
        if isinstance(candidate.get("diagnostics"), dict)
        else {}
    )
    expected_route_count = diagnostics.get("route_start_count")
    expected_service_count = diagnostics.get("service_start_count")
    if expected_route_count is not None and int(expected_route_count) != len(routes):
        raise ValueError(
            f"route_count mismatch: diagnostics={expected_route_count}, selected_routes={len(routes)}"
        )
    if expected_service_count is not None and int(expected_service_count) != len(
        services
    ):
        raise ValueError(
            f"service_count mismatch: diagnostics={expected_service_count}, selected_services={len(services)}"
        )

    components = (
        objective.get("components_usd")
        if isinstance(objective.get("components_usd"), dict)
        else {}
    )
    has_objective_component = any(
        key in components for key in ("objective", "profit", "primary_profit")
    )
    has_explicit_null_reason = objective.get("objective_value") is None and bool(
        objective.get("objective_unavailable_reason")
    )
    if not has_objective_component and not has_explicit_null_reason:
        raise ValueError(
            "objective breakdown must contain objective/profit/primary_profit or objective_unavailable_reason"
        )
    if solve_result.get("status") is None and not isinstance(
        solve_result.get("solver"), dict
    ):
        raise ValueError("solve_result must contain status or solver diagnostics")


def export_milp_result_bundle(
    bundle: MilpResultBundle | dict[str, Any], output_path: str | Path
) -> Path:
    model = (
        bundle
        if isinstance(bundle, MilpResultBundle)
        else MilpResultBundle.model_validate(bundle)
    )
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(model.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def _normalize_route(row: dict[str, Any], *, dt_days: float) -> dict[str, Any]:
    start = _optional_int(row.get("start_step"))
    arrival = _optional_int(row.get("arrival_step"))
    duration = _optional_int(row.get("duration_steps"))
    if arrival is None and start is not None and duration is not None:
        arrival = start + duration
    return {
        "route_id": str(row.get("route_id")),
        "vehicle_id": str(row.get("vehicle_id") or row.get("vehicle")),
        "src": str(row.get("src")),
        "dst": str(row.get("dst")),
        "start_step": start,
        "arrival_step": arrival,
        "duration_steps": duration,
        "start_day": None if start is None else start * dt_days,
        "arrival_day": None if arrival is None else arrival * dt_days,
        "route_cost_usd": _optional_float(row.get("route_cost_usd")),
        "propellant_kg": _optional_float(row.get("propellant_kg")),
    }


def _normalize_service(
    row: dict[str, Any], *, objective: dict[str, Any], dt_days: float
) -> dict[str, Any]:
    start = _optional_int(row.get("start_step"))
    finish = _optional_int(row.get("finish_step"))
    duration = _optional_int(row.get("duration_steps"))
    if finish is None and start is not None and duration is not None:
        finish = start + duration
    service_id = str(row.get("service_id"))
    service_delay = objective.get("service_delay_cost_usd") or {}
    return {
        "service_id": service_id,
        "vehicle_id": str(row.get("vehicle_id") or row.get("vehicle")),
        "node_id": str(row.get("node_id") or row.get("node")),
        "service_kind": row.get("service_kind") or row.get("kind"),
        "start_step": start,
        "finish_step": finish,
        "duration_steps": duration,
        "start_day": None if start is None else start * dt_days,
        "finish_day": None if finish is None else finish * dt_days,
        "revenue_usd": _optional_float(row.get("revenue_usd")),
        "delay_cost_usd": _optional_float(
            service_delay.get(service_id, row.get("delay_cost_usd"))
        ),
        "delivered_propellant_kg": _optional_float(row.get("delivered_propellant_kg")),
    }


def _objective_coverage(objective: dict[str, Any]) -> dict[str, Any]:
    coverage = objective.get("coverage")
    if isinstance(coverage, dict):
        return dict(coverage)
    return {
        "full_milp_objective_reconstructed": True,
        "action_terms_supported": True,
        "route_cost_terms_supported": bool(objective.get("route_cost_usd_by_vehicle")),
        "service_revenue_terms_supported": "revenue"
        in (objective.get("components_usd") or {}),
        "service_delay_terms_supported": bool(objective.get("service_delay_cost_usd")),
        "resource_terms_supported": False,
        "long_horizon_terms_supported": False,
        "cpnz3_optimizes_objective": False,
        "unsupported_terms": [],
    }


def _objective_notes(objective: dict[str, Any]) -> list[str]:
    notes = objective.get("notes")
    if isinstance(notes, list):
        return [str(note) for note in notes]
    return [
        "MILP owns the optimization objective.",
        "CPN-Z3 viewer values should be interpreted as post-scores under this MILP objective, not as SMT optimization results.",
    ]


def _objective_usd(
    objective: dict[str, Any], solve_result: dict[str, Any]
) -> float | None:
    explicit = _optional_float(
        objective.get("objective_usd")
        or objective.get("objective_value")
        or solve_result.get("objective_value")
    )
    if explicit is not None:
        return explicit
    components = (
        objective.get("components_usd")
        if isinstance(objective.get("components_usd"), dict)
        else {}
    )
    for key in ("objective", "profit", "primary_profit"):
        value = _optional_float(components.get(key))
        if value is not None:
            return value
    return None


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
