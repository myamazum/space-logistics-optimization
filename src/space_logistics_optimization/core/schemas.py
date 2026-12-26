"""Public producer artifact schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class SelectedRoute(BaseModel):
    route_id: str
    vehicle_id: str
    src: str
    dst: str
    start_step: int
    arrival_step: int | None = None
    duration_steps: int | None = None
    start_day: float | None = None
    arrival_day: float | None = None
    route_cost_usd: float | None = None
    propellant_kg: float | None = None


class SelectedService(BaseModel):
    service_id: str
    vehicle_id: str
    node_id: str
    service_kind: str | None = None
    start_step: int
    finish_step: int | None = None
    duration_steps: int | None = None
    start_day: float | None = None
    finish_day: float | None = None
    revenue_usd: float | None = None
    delay_cost_usd: float | None = None
    delivered_propellant_kg: float | None = None


class ObjectiveBreakdown(BaseModel):
    objective_usd: float | None = None
    components_usd: dict[str, float]
    route_cost_usd_by_vehicle: dict[str, float] = Field(default_factory=dict)
    service_delay_cost_usd: dict[str, float] = Field(default_factory=dict)
    function_id: str = "sarton_ch4_shortterm_profit.v1"
    sense: Literal["maximize", "minimize"] | str = "maximize"
    unit: str = "USD"
    coverage: dict[str, Any] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _require_objective_value(self) -> "ObjectiveBreakdown":
        if self.objective_usd is None:
            for key in ("objective", "profit", "primary_profit"):
                if key in self.components_usd:
                    self.objective_usd = float(self.components_usd[key])
                    break
        if self.objective_usd is None:
            raise ValueError("objective.objective_usd is required")
        return self


class SolverDiagnostics(BaseModel):
    name: str | None = None
    solver: str | None = None
    status: str
    objective_value: float | None = None
    gap: float | None = None
    solving_time_sec: float | None = None
    node_count: int | None = None

    @model_validator(mode="after")
    def _sync_solver_names(self) -> "SolverDiagnostics":
        if self.name is None and self.solver is not None:
            self.name = self.solver
        if self.solver is None and self.name is not None:
            self.solver = self.name
        if not self.name:
            raise ValueError("solver.name is required")
        return self


class MilpResultBundle(BaseModel):
    schema_version: Literal["space_logistics.milp_result_bundle.v1"] = "space_logistics.milp_result_bundle.v1"
    case_id: str
    scenario_id: str
    dt_days: float
    planning_horizon_days: float | None = None
    dataset_metadata: dict[str, Any] = Field(default_factory=dict)
    solver: SolverDiagnostics
    objective: ObjectiveBreakdown
    selected_routes: list[SelectedRoute]
    selected_services: list[SelectedService]
    raw_paths: dict[str, str] = Field(default_factory=dict)
    producer: dict[str, Any] = Field(default_factory=dict)
    reproducibility: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_contract(self) -> "MilpResultBundle":
        if not self.producer.get("tool"):
            raise ValueError("producer.tool is required")
        if not (self.producer.get("package_version") or self.producer.get("git_commit")):
            raise ValueError("producer.package_version or producer.git_commit is required")
        route_keys = [(row.vehicle_id, row.route_id, row.start_step) for row in self.selected_routes]
        if len(route_keys) != len(set(route_keys)):
            raise ValueError("duplicate route action tuple in selected_routes")
        service_keys = [(row.vehicle_id, row.service_id, row.node_id, row.start_step) for row in self.selected_services]
        if len(service_keys) != len(set(service_keys)):
            raise ValueError("duplicate service action tuple in selected_services")
        return self
