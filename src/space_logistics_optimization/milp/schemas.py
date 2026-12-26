"""MILP solve request/result schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from space_logistics_optimization import __version__
from space_logistics_optimization.core.schemas import MilpResultBundle, ObjectiveBreakdown, SelectedRoute, SelectedService, SolverDiagnostics


class MilpSolveResult(BaseModel):
    schema_version: str = "space_logistics.milp_solve_result.v1"
    status: str
    solver: str
    objective_value: float | None = None
    objective_breakdown: ObjectiveBreakdown
    selected_services: list[SelectedService] = Field(default_factory=list)
    selected_routes: list[SelectedRoute] = Field(default_factory=list)
    solver_stats: dict[str, Any] = Field(default_factory=dict)
    raw_solver_log_path: str | None = None
    raw_result: dict[str, Any] = Field(default_factory=dict)

    def to_milp_result_bundle(
        self,
        *,
        case_id: str,
        scenario_id: str,
        dt_days: float = 2.0,
        planning_horizon_days: float | None = 100.0,
        dataset_metadata: dict[str, Any] | None = None,
        raw_paths: dict[str, str] | None = None,
    ) -> MilpResultBundle:
        return MilpResultBundle(
            case_id=case_id,
            scenario_id=scenario_id,
            dt_days=dt_days,
            planning_horizon_days=planning_horizon_days,
            dataset_metadata=dataset_metadata or {},
            solver=SolverDiagnostics(
                name=self.solver,
                solver=self.solver,
                status=self.status,
                objective_value=self.objective_value,
                gap=_optional_float(self.solver_stats.get("gap")),
                solving_time_sec=_optional_float(self.solver_stats.get("solving_time") or self.solver_stats.get("solving_time_sec")),
                node_count=_optional_int(self.solver_stats.get("nodes") or self.solver_stats.get("node_count")),
            ),
            objective=self.objective_breakdown,
            selected_routes=self.selected_routes,
            selected_services=self.selected_services,
            raw_paths=raw_paths or {},
            producer={
                "tool": "space-logistics-optimization",
                "package_version": __version__,
                "schema_version": "space_logistics.milp_result_bundle.v1",
            },
            reproducibility={
                "solver_name": self.solver,
                "solver_version": self.solver_stats.get("solver_version"),
                "random_seed": self.solver_stats.get("random_seed"),
                "constraint_order_hash": self.solver_stats.get(
                    "constraint_order_hash"
                ),
                "constraint_order_hash_scope": self.solver_stats.get(
                    "constraint_order_hash_scope"
                ),
                "lp_model_sha256": self.solver_stats.get("lp_model_sha256"),
            },
        )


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
