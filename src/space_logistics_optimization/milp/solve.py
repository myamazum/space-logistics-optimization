"""Public MILP solve entry point."""

from __future__ import annotations

from typing import Any

from space_logistics_optimization.milp.runner import run_oos_milp
from space_logistics_optimization.milp.schemas import MilpSolveResult


def solve_oos_milp(
    dataset: dict[str, Any],
    *,
    solver: str = "pyscipopt",
    time_limit_s: float | None = None,
    mip_gap: float | None = 0.0,
    random_seed: int = 0,
) -> MilpSolveResult:
    return run_oos_milp(
        dataset,
        solver=solver,
        time_limit_s=time_limit_s,
        mip_gap=mip_gap,
        random_seed=random_seed,
    )
