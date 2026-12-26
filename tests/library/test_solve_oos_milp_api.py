from __future__ import annotations

from typing import Any

from space_logistics_optimization.core.schemas import ObjectiveBreakdown
from space_logistics_optimization.milp.schemas import MilpSolveResult
from space_logistics_optimization.milp.solve import solve_oos_milp


def test_solve_oos_milp_delegates_to_runner(monkeypatch) -> None:
    calls: dict[str, Any] = {}

    def fake_runner(dataset: dict[str, Any], **kwargs: Any) -> MilpSolveResult:
        calls["dataset"] = dataset
        calls["kwargs"] = kwargs
        return MilpSolveResult(
            status="optimal",
            solver=str(kwargs["solver"]),
            objective_value=1.0,
            objective_breakdown=ObjectiveBreakdown(components_usd={"profit": 1.0}),
            selected_services=[],
            selected_routes=[],
            solver_stats={},
        )

    monkeypatch.setattr("space_logistics_optimization.milp.solve.run_oos_milp", fake_runner)

    result = solve_oos_milp({"meta": {"scenario_id": "synthetic"}}, solver="pyscipopt", time_limit_s=10)

    assert result.status == "optimal"
    assert result.solver == "pyscipopt"
    assert calls["kwargs"]["time_limit_s"] == 10
    assert calls["kwargs"]["random_seed"] == 0
