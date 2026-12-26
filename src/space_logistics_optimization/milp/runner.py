"""Solver backend selection and execution for OOS MILP datasets."""

from __future__ import annotations

from pathlib import Path
import tempfile
from typing import Any

from space_logistics_optimization.milp.extract import (
    objective_breakdown_from_payload,
    selected_routes_from_candidate,
    selected_services_from_candidate,
)
from space_logistics_optimization.milp.schemas import MilpSolveResult


def run_oos_milp(
    dataset: dict[str, Any],
    *,
    solver: str = "pyscipopt",
    time_limit_s: float | None = None,
    mip_gap: float | None = None,
    candidate_schema: str = "v4",
    keep_lp_path: Path | None = None,
    show_solver_output: bool = False,
    random_seed: int = 0,
) -> MilpSolveResult:
    """Build and solve an OOS MILP dataset with the package runner."""
    del mip_gap
    try:
        from space_logistics_optimization._backend.gmcnf_oos_rev2 import build_model
        from space_logistics_optimization.milp.sarton_runner import (
            _candidate_from_pyomo_values,
            _candidate_from_symbolic_vars,
            _component_counts,
            _objective_breakdown_from_pyomo_values,
            _objective_breakdown_from_symbolic_vars,
            _objective_value,
            _primary_objective_value,
            _solve_lp_with_pyscipopt,
            _write_lp,
        )
        from pyomo.environ import SolverFactory
        from pyomo.kernel import block
    except ImportError as exc:
        raise RuntimeError("MILP solving requires the solver optional dependencies. Install with: pip install -e '.[solver]'") from exc

    model = build_model(dataset)
    if not isinstance(model, block):
        raise TypeError("gmcnf_oos_rev2.build_model(data) must return a pyomo.kernel block")
    stats = _component_counts(model)
    stats.update(
        {
            "scenario_id": dataset.get("meta", {}).get("scenario_id"),
            "service_selection_policy": dataset.get("params", {}).get("service_selection_policy", "optional"),
            "route_filter": dataset.get("params", {}).get("route_filter", "full"),
            "route_model": dataset.get("meta", {}).get("route_model", {}),
        }
    )

    solver_name = solver.lower()
    if solver_name == "pyscipopt":
        with tempfile.NamedTemporaryFile(prefix="slopt-oos-", suffix=".lp", delete=False) as fh:
            lp_path = Path(fh.name)
        if keep_lp_path is not None:
            lp_path = keep_lp_path
        _write_lp(model, lp_path, symbolic_labels=True)
        collect_prefixes = ("h(", "y_q(", "y_plus(", "payload_load_at_depot(")
        result_payload = _solve_lp_with_pyscipopt(
            lp_path,
            time_limit=time_limit_s,
            hide_output=not show_solver_output,
            collect_solution_vars=True,
            collect_prefixes=collect_prefixes,
            random_seed=random_seed,
        )
        result_payload["model_stats"] = stats
        objective = _objective_breakdown_from_symbolic_vars(
            result_payload.get("selected_variables", []),
            data=dataset,
            result_payload=result_payload,
        )
        result_payload["primary_objective_value"] = objective.get("components_usd", {}).get("primary_profit")
        candidate = _candidate_from_symbolic_vars(
            result_payload.get("selected_variables", []),
            data=dataset,
            result_payload=result_payload,
            schema_version=f"sarton_ch4_candidate_solution.{candidate_schema}",
        )
        return _result_from_payload(
            solver=solver_name,
            result_payload=result_payload,
            objective=objective,
            candidate=candidate,
            dt_days=float(dataset.get("meta", {}).get("time", {}).get("dt_days", 2.0)),
        )

    pyomo_solver = SolverFactory(solver)
    if time_limit_s is not None:
        if solver_name == "gurobi":
            pyomo_solver.options["TimeLimit"] = float(time_limit_s)
        elif solver_name == "scip":
            pyomo_solver.options["limits/time"] = float(time_limit_s)
    results = pyomo_solver.solve(model)
    result_payload = {
        "solver": solver,
        "termination_condition": str(getattr(results.solver, "termination_condition", "unknown")),
        "status": str(getattr(results.solver, "status", "unknown")),
        "objective_value": _objective_value(model),
        "primary_objective_value": _primary_objective_value(model),
        "model_stats": stats,
    }
    objective = _objective_breakdown_from_pyomo_values(model, data=dataset, result_payload=result_payload)
    candidate = _candidate_from_pyomo_values(
        model,
        data=dataset,
        result_payload=result_payload,
        schema_version=f"sarton_ch4_candidate_solution.{candidate_schema}",
    )
    return _result_from_payload(
        solver=solver_name,
        result_payload=result_payload,
        objective=objective,
        candidate=candidate,
        dt_days=float(dataset.get("meta", {}).get("time", {}).get("dt_days", 2.0)),
    )


def _result_from_payload(
    *,
    solver: str,
    result_payload: dict[str, Any],
    objective: dict[str, Any],
    candidate: dict[str, Any],
    dt_days: float,
) -> MilpSolveResult:
    status = str(result_payload.get("status") or result_payload.get("termination_condition") or "unknown")
    objective_model = objective_breakdown_from_payload(objective)
    return MilpSolveResult(
        status=status,
        solver=solver,
        objective_value=_optional_float(result_payload.get("objective_value")),
        objective_breakdown=objective_model,
        selected_services=selected_services_from_candidate(candidate, objective=objective, dt_days=dt_days),
        selected_routes=selected_routes_from_candidate(candidate, dt_days=dt_days),
        solver_stats={key: value for key, value in result_payload.items() if key not in {"selected_variables"}},
        raw_solver_log_path=result_payload.get("raw_solver_log_path"),
        raw_result=result_payload,
    )


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
