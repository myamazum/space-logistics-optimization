from __future__ import annotations

import pytest


def test_solver_oos_rev2_wrapper_reexports_compatibility_runner() -> None:
    pytest.importorskip("pyomo")

    import solver_oos_rev2
    from space_logistics_optimization.milp import sarton_runner

    assert callable(solver_oos_rev2.main)
    assert solver_oos_rev2._component_counts is sarton_runner._component_counts
