"""Optional comparisons with the separately installed CPN-Z3 Grid adapter."""
from __future__ import annotations

import pytest

pytest.importorskip("pyomo")
pytest.importorskip("pyscipopt")
pytest.importorskip("cpnz3")
pytest.importorskip("z3")

from cpnz3.adapters.gmcnf_v1 import (
    GmcnfRunConfig,
    compile_gmcnf,
    search_free,
    verify_fixed_candidate,
)
from gmcnf_interface import compile_ir, validate_replay
from cpnz3.artifacts.gmcnf_trace import export_verification_traces
from space_logistics_optimization.artifacts.gmcnf_trace import export_execution_trace
from space_logistics_optimization.milp.gmcnf_physics import solve_gmcnf_milp
from tests.library.test_gmcnf_v1_adapter import physical_problem_payload
from tests.solver.test_gmcnf_physical_mode import _compile, _reservation_case


def _assert_pair(payload, feasible):
    problem, routes, bundle = _compile(payload)
    milp = solve_gmcnf_milp(bundle, solver="pyscipopt")
    ir = compile_ir(problem, routes)
    compiled = compile_gmcnf(problem, routes, ir)
    result = search_free(compiled, config=GmcnfRunConfig(mode="free_search", model_limit=1))
    assert milp.optimality_claim in ({"feasible", "optimal"} if feasible else {"infeasible"})
    assert result.status == ("sat" if feasible else "unsat")
    if feasible:
        trace = export_execution_trace(milp, bundle=bundle)
        grid_trace, = export_verification_traces(compiled, result)
        report = validate_replay(problem, routes, ir, [trace, grid_trace], comparison_mode="free_search")
        assert [(x.level, x.status) for x in report.levels] == [
            *((f"L{i}", "pass") for i in range(5)), ("L5", "alternative")
        ], [(x.level, x.diagnostics) for x in report.levels if x.status == "fail"]
        fixed = verify_fixed_candidate(
            compile_gmcnf(problem, routes, compile_ir(problem, routes)), trace,
            config=GmcnfRunConfig(mode="fixed_candidate", model_limit=1),
        )
        assert fixed.status == "sat"


@pytest.mark.parametrize("fixed", [False, True])
@pytest.mark.parametrize("initial,feasible", [(10.0, False), (12.0, True)])
def test_shared_stock_reservations(initial, feasible, fixed):
    _assert_pair(_reservation_case(initial, fixed=fixed), feasible)


@pytest.mark.parametrize("bound,feasible", [(15, True), (16, False)])
def test_shared_inventory_invariants(bound, feasible):
    payload = physical_problem_payload()
    payload["verification"]["invariants"].append({"inventory_bound": {
        "scope": "vehicle", "id": "otv_1", "commodity": "payload_kg", "op": "ge", "value": bound}})
    _assert_pair(payload, feasible)


@pytest.mark.parametrize("second_start,feasible", [(1, False), (2, True)])
def test_service_intervals_on_one_vehicle(second_start, feasible):
    # [0,2) and [1,2) overlap, while [0,2) and [2,3) share no occupied step.
    payload = physical_problem_payload()
    payload["machines"] = []
    payload["services"] = [
        dict(id=name, node_id="parking_0", service_kind="inspection", duration_steps=duration,
             window_start_step=start, window_end_step=start, required_vehicle_types=["otv_type"])
        for name, start, duration in [("first", 0, 2), ("second", second_start, 1)]
    ]
    payload["verification"]["goals"] = [
        {"kind": "service_completed", "service_id": name} for name in ("first", "second")]
    _assert_pair(payload, feasible)


@pytest.mark.parametrize("first,second,same_vehicle", [
    ((0, 2), (1, 2), True),   # nested
    ((0, 2), (1, 3), True),   # partial intersection
    ((0, 2), (0, 2), True),   # equal
    ((0, 2), (2, 3), True),   # adjacent
    ((1, 3), (0, 2), False),  # concurrent work on different vehicles
])
def test_fixed_vehicle_intervals(first, second, same_vehicle):
    payload = physical_problem_payload()
    payload["machines"] = []
    payload["vehicles"].append(dict(payload["vehicles"][0], id="otv_2"))
    payload["services"] = []
    payload["verification"]["goals"] = []
    rows = []
    for name, vehicle, (start, end) in [
        ("a", "otv_1", first), ("b", "otv_1" if same_vehicle else "otv_2", second)
    ]:
        payload["services"].append(dict(id=name, node_id="parking_0", service_kind="inspection",
            duration_steps=end-start, window_start_step=start, window_end_step=start,
            required_vehicle_types=["otv_type"]))
        rows.append(dict(kind="service", service_id=name, node_id="parking_0", vehicle_id=vehicle,
                         start_step=start, finish_step=end))
    slots = [(r["vehicle_id"], t) for r in rows for t in range(r["start_step"], r["finish_step"])]
    possible = len(slots) == len(set(slots))
    problem, routes, bundle = _compile(payload)
    compiled = compile_gmcnf(problem, routes, compile_ir(problem, routes))
    fixed = verify_fixed_candidate(compiled, {"actions": rows})
    milp = solve_gmcnf_milp(bundle, solver="pyscipopt", candidate_actions=rows)
    assert fixed.status == ("sat" if possible else "unsat")
    assert milp.optimality_claim == ("feasible" if possible else "infeasible")
