import pytest
from space_logistics_optimization.milp.gmcnf_physics import _failure_claim, _is_feasible_termination, _is_optimal_termination


@pytest.mark.parametrize("status", ["unknown", "timelimit", "infeasibleOrUnbounded", "unbounded", "error", "notOptimal"])
def test_inconclusive_status_is_not_a_proof(status):
    assert _failure_claim(status) == "unknown"
    assert not _is_feasible_termination(status, status)
    assert not _is_optimal_termination(status)


def test_exact_statuses():
    assert _failure_claim("infeasible") == "infeasible"
    assert _is_feasible_termination("feasible", "ok")
    assert _is_optimal_termination("optimal")
    assert not _is_optimal_termination("locallyOptimal")
