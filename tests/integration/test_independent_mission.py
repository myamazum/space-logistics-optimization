"""Cross-package source-level check, including independent fixed plan."""
from functools import lru_cache
import importlib.util
import os
from pathlib import Path

import pytest

from space_logistics_optimization.adapters.gmcnf_v1 import compile_from_gmcnf, lower_to_current_slo
from space_logistics_optimization.artifacts.gmcnf_trace import export_execution_trace
from space_logistics_optimization.milp.gmcnf_physics import solve_gmcnf_milp, build_gmcnf_physical_model


@lru_cache(maxsize=1)
def reference():
    root = Path(os.environ["CPN_VERIFICATION_ROOT"])
    spec = importlib.util.spec_from_file_location("source_fixture", root / "tests/independent/mission_case.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("kind", ["route_used", "service_completed"])
@pytest.mark.parametrize("deadline", ["omitted", 0, 1, 2, 3, 4, 5])
def test_milp_from_source(kind, deadline):
    run_milp(reference().source(kind, deadline))


@pytest.mark.parametrize("fuel,bound", [(8, None), (10, None), (100, 15), (100, 16)])
def test_fuel_and_inventory(fuel, bound):
    run_milp(reference().source("service_completed", 4, fuel=fuel, bound=bound))


def run_milp(raw):
    ref = reference()
    want = ref.oracle(raw)
    p, rt, _ = models = ref.prepare(raw)
    ref.check_input(raw, models, want)
    bundle = compile_from_gmcnf(p, rt)
    expected_claims = {"feasible", "optimal"} if want["status"] == "sat" else {"infeasible"}
    for fixed in (None, want["actions"]):
        result = solve_gmcnf_milp(bundle, solver="pyscipopt", candidate_actions=fixed)
        assert result.optimality_claim in expected_claims
        if want["status"] == "sat":
            trace = export_execution_trace(result, bundle=bundle)
            profit = ref.check_trace(models, want, trace, fixed=fixed is not None)
            assert result.objective_value == ref.near(profit)
            if fixed is None and result.optimality_claim == "optimal":
                assert result.objective_value == ref.near(max(x["profit"] for x in want["options"].values()))


@pytest.mark.parametrize("step", [-1, 6, True, 3.9, "4", None])
def test_direct_lowered_invalid_step(step):
    ref = reference()
    p, rt, _ = ref.prepare(ref.source("service_completed", 4))
    direct = lower_to_current_slo(compile_from_gmcnf(p, rt))
    direct["params"]["verification"]["goals"][0]["step"] = step
    with pytest.raises(ValueError, match="step must be an integer"):
        build_gmcnf_physical_model(direct)
