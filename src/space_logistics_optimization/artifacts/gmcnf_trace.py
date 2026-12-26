"""Canonical GMCNF execution-trace and Rev7 dual export."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

try:
    from gmcnf_interface import ExecutionTrace
    from gmcnf_interface.replay import finalize_execution_trace
except ImportError as exc:  # pragma: no cover - clean-install audit
    raise ImportError(
        "GMCNF trace export requires the canonical gmcnf-interface 0.2.2 wheel"
    ) from exc

from space_logistics_optimization import __version__
from space_logistics_optimization.adapters.gmcnf_v1 import lower_to_current_slo
from space_logistics_optimization.core.schemas import MilpResultBundle
from space_logistics_optimization.milp.gmcnf_physics import GmcnfMilpResult


@dataclass(frozen=True, slots=True)
class GmcnfDualExport:
    """The publication trace plus the compatibility Rev7 result bundle."""

    execution_trace: ExecutionTrace
    legacy_bundle: MilpResultBundle


def export_execution_trace(
    raw_result: GmcnfMilpResult | Mapping[str, Any],
    *,
    bundle: Mapping[str, Any] | Any,
    trace_id: str | None = None,
) -> ExecutionTrace:
    """Convert a physical MILP result to the sole canonical trace model."""

    result = raw_result.to_dict() if isinstance(raw_result, GmcnfMilpResult) else dict(raw_result)
    lowered = lower_to_current_slo(bundle)
    source = lowered["source"]
    actions = [_canonical_action(row) for row in result.get("actions") or []]
    states = list(result.get("states") or [])
    horizon = int(lowered["params"]["horizon_steps"])
    if result.get("optimality_claim") in {"optimal", "feasible"}:
        expected_steps = list(range(horizon + 1))
        actual_steps = [int(row["step"]) for row in states]
        if actual_steps != expected_steps:
            raise ValueError(
                "publication trace requires a full state snapshot at every step: "
                f"expected {expected_steps}, got {actual_steps}"
            )

    objective = source.get("objective") or lowered["params"].get("objective") or {}
    objective_contract = None
    if objective:
        coverage = dict(objective.get("coverage") or {})
        coverage.pop("additional_terms", None)
        objective_contract = {
            "function_id": str(objective.get("function_id") or "profit.v1"),
            "sense": str(objective.get("sense") or "maximize"),
            "unit": str(objective.get("unit") or "USD"),
            "coverage": {str(key): bool(value) for key, value in coverage.items()},
        }

    ir = source.get("ir") if isinstance(source.get("ir"), Mapping) else {}
    ir_hash = ir.get("ir_hash") or ir.get("result_hash")
    payload: dict[str, Any] = {
        "schema_version": "gmcnf.execution_trace.v1",
        "interface_revision": 2,
        "trace_id": trace_id or f"milp:{lowered['problem_id']}",
        "problem_id": lowered["problem_id"],
        "problem_hash": lowered["problem_hash"],
        "route_table_hash": lowered["route_table_hash"],
        "ir_hash": ir_hash,
        "solver": {
            "solver_family": "milp",
            "tool": "space-logistics-optimization",
            "package_version": __version__,
            "status": str(result.get("status") or "unknown"),
            "optimality_claim": _safe_claim(result),
            "objective_value": result.get("objective_value"),
            "mip_gap": result.get("gap"),
            "wall_time_s": result.get("wall_time_s"),
            "random_seed": result.get("random_seed"),
            "termination_reason": result.get("termination_condition"),
            "attrs": {
                "solver": result.get("solver"),
                "solver_version": result.get("solver_version"),
                **dict(result.get("diagnostics") or {}),
            },
        },
        "actions": actions,
        "states": states,
        "objective_breakdown": {
            str(key): float(value)
            for key, value in (result.get("objective_breakdown") or {}).items()
        },
        "objective_contract": objective_contract,
        "state_encoding": "full",
        "base_snapshot_step": 0,
        "snapshot_period": 1,
        "wet_mass_derivation": {
            "formula_id": "dry_plus_mass_equivalent_load.v1",
            "input_hash": lowered["ir_hash"],
            "computed_by": f"space-logistics-optimization {__version__}",
            "physics_record_ids": tuple(
                sorted(
                    {
                        str(row.get("physics_record_id"))
                        for row in actions
                        if row.get("physics_record_id")
                    }
                )
            ),
        },
        "verification": {
            "producer_replay_required": True,
            "candidate_mode": (result.get("diagnostics") or {}).get(
                "candidate_mode", "free_search"
            ),
        },
        "attrs": {
            "legacy_dual_export_available": True,
            "state_semantics": "step-boundary-full-snapshot.v1",
        },
    }
    return finalize_execution_trace(ExecutionTrace.model_validate(payload))


def export_dual_artifacts(
    raw_result: GmcnfMilpResult | Mapping[str, Any],
    *,
    bundle: Mapping[str, Any] | Any,
    trace_id: str | None = None,
) -> GmcnfDualExport:
    """Export the canonical trace and a loss-compatible Rev7 bundle."""

    result = raw_result.to_dict() if isinstance(raw_result, GmcnfMilpResult) else dict(raw_result)
    lowered = lower_to_current_slo(bundle)
    trace = export_execution_trace(result, bundle=bundle, trace_id=trace_id)
    params = lowered["params"]
    time = params["time"]
    dt = float(time.get("dt", 1.0))

    selected_routes: list[dict[str, Any]] = []
    selected_services: list[dict[str, Any]] = []
    for action in trace.actions:
        if action.kind == "route":
            route = params["routes"][str(action.route_id)]
            selected_routes.append(
                {
                    "route_id": action.route_id,
                    "vehicle_id": action.vehicle_id,
                    "src": action.src,
                    "dst": action.dst,
                    "start_step": action.start_step,
                    "arrival_step": action.finish_step,
                    "duration_steps": action.finish_step - action.start_step,
                    "start_day": action.start_step * dt,
                    "arrival_day": action.finish_step * dt,
                    "route_cost_usd": float(route.get("cost", 0.0)),
                    "propellant_kg": float(
                        (action.attrs or {}).get("propellant_consumed_kg", 0.0)
                    ),
                }
            )
        elif action.kind == "service":
            service = params["services"][str(action.service_id)]
            delivered = sum(
                sum(candidate.quantities.values())
                for candidate in trace.actions
                if candidate.kind == "transfer"
                and candidate.service_id == action.service_id
                and candidate.vehicle_id == action.vehicle_id
                and candidate.start_step == action.start_step
                and (candidate.attrs or {}).get("direction") == "vehicle_to_node"
            )
            selected_services.append(
                {
                    "service_id": action.service_id,
                    "vehicle_id": action.vehicle_id,
                    "node_id": action.node_id,
                    "service_kind": service.get("service_kind"),
                    "start_step": action.start_step,
                    "finish_step": action.finish_step,
                    "duration_steps": action.finish_step - action.start_step,
                    "start_day": action.start_step * dt,
                    "finish_day": action.finish_step * dt,
                    "revenue_usd": float(service.get("revenue", 0.0)),
                    "delay_cost_usd": float(
                        service.get("delay_cost_per_step", 0.0)
                    )
                    * (action.start_step - int(service["window_start_step"])),
                    "delivered_propellant_kg": delivered,
                }
            )

    objective_contract = trace.objective_contract
    objective_value = result.get("objective_value")
    legacy = MilpResultBundle(
        case_id=lowered["problem_id"],
        scenario_id=lowered["problem_id"],
        dt_days=dt,
        planning_horizon_days=dt * int(params["horizon_steps"]),
        dataset_metadata={
            "problem_hash": lowered["problem_hash"],
            "route_table_hash": lowered["route_table_hash"],
            "physical_mode": True,
        },
        solver={
            "name": str(result.get("solver") or "unknown"),
            "solver": str(result.get("solver") or "unknown"),
            "status": str(result.get("status") or "unknown"),
            "objective_value": objective_value,
            "gap": result.get("gap"),
            "solving_time_sec": result.get("wall_time_s"),
        },
        objective={
            "objective_usd": float(objective_value or 0.0),
            "components_usd": {
                str(key): float(value)
                for key, value in (result.get("objective_breakdown") or {}).items()
            },
            "function_id": (
                objective_contract.function_id if objective_contract else "profit.v1"
            ),
            "sense": objective_contract.sense if objective_contract else "maximize",
            "unit": objective_contract.unit if objective_contract else "USD",
            "coverage": (
                dict(objective_contract.coverage) if objective_contract else {}
            ),
            "notes": [
                "Rev8 physical-mode dual export; canonical execution trace is authoritative."
            ],
        },
        selected_routes=selected_routes,
        selected_services=selected_services,
        producer={
            "tool": "space-logistics-optimization",
            "package_version": __version__,
            "schema_version": "space_logistics.milp_result_bundle.v1",
        },
        reproducibility={
            "solver_name": result.get("solver"),
            "solver_version": result.get("solver_version"),
            "random_seed": result.get("random_seed"),
            "route_table_sha256": lowered["route_table_hash"],
            "canonical_trace_result_hash": trace.result_hash,
        },
    )
    return GmcnfDualExport(execution_trace=trace, legacy_bundle=legacy)


def write_dual_artifacts(
    artifacts: GmcnfDualExport,
    *,
    trace_path: str | Path,
    legacy_path: str | Path,
) -> tuple[Path, Path]:
    """Write deterministic JSON files for a dual export."""

    trace_output = Path(trace_path)
    legacy_output = Path(legacy_path)
    trace_output.parent.mkdir(parents=True, exist_ok=True)
    legacy_output.parent.mkdir(parents=True, exist_ok=True)
    trace_output.write_text(
        json.dumps(
            artifacts.execution_trace.model_dump(mode="json", exclude_none=True),
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    legacy_output.write_text(
        json.dumps(
            artifacts.legacy_bundle.model_dump(mode="json", exclude_none=True),
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return trace_output, legacy_output


def _canonical_action(row: Mapping[str, Any]) -> dict[str, Any]:
    value = dict(row)
    canonical_id = value.pop("canonical_opportunity_id", None)
    if value.get("kind") == "route":
        value["route_opportunity_id"] = (
            value.get("route_opportunity_id") or value.get("route_id") or canonical_id
        )
        value["route_id"] = value["route_opportunity_id"]
        value["departure_step"] = int(
            value.get("departure_step", value["start_step"])
        )
        value["arrival_step"] = int(
            value.get("arrival_step", value["finish_step"])
        )
        attrs = dict(value.get("attrs") or {})
        value["route_template_id"] = value.get("route_template_id") or attrs.get(
            "route_template_id"
        )
        value["physics_record_id"] = value.get("physics_record_id") or attrs.get(
            "physics_record_id"
        )
    return value


def _safe_claim(result: Mapping[str, Any]) -> str:
    claim = str(result.get("optimality_claim") or "unknown")
    status = str(result.get("status") or "unknown").lower()
    if claim == "optimal" and status not in {"optimal", "proven_optimal"}:
        return "feasible" if "feasible" in status else "unknown"
    if claim not in {"optimal", "feasible", "infeasible", "unknown", "not_applicable"}:
        return "unknown"
    return claim


__all__ = [
    "GmcnfDualExport",
    "export_dual_artifacts",
    "export_execution_trace",
    "write_dual_artifacts",
]
