"""One fault at a time. The expected rejection is independent of either adapter."""
from copy import deepcopy
import json
import os
from pathlib import Path

import pytest
import gmcnf_interface as gi
from cpnz3.adapters.gmcnf_v1 import compile_gmcnf, verify_fixed_candidate
from space_logistics_optimization.adapters.gmcnf_v1 import compile_from_gmcnf
from space_logistics_optimization.milp.gmcnf_physics import solve_gmcnf_milp


@pytest.fixture(scope="module")
def mission():
    raw = Path(os.environ["CPN_VERIFICATION_ROOT"]) / "tests/independent/mission.json"
    data = json.loads(raw.read_bytes())
    data["verification"]["goals"] = [
        {"kind": "service_completed", "service_id": "deliver_payload", "step": 4}]
    p = gi.GmcnfProblem.model_validate(data)
    routes = gi.compile_route_table(p)
    return p, routes, gi.compile_ir(p, routes)


def plan():
    # Deliberately written out without a production trace or a solver witness.
    task = dict(vehicle_id="otv_1", node_id="customer_0", service_id="deliver_payload",
                start_step=3, finish_step=4)
    return [
        dict(kind="route", vehicle_id="otv_1", route_opportunity_id="outbound@t0001:direct",
             start_step=1, departure_step=1, finish_step=3, arrival_step=3, src="parking_0", dst="customer_0"),
        dict(kind="service", **task),
        dict(kind="transfer", **task, quantities={"payload_kg": 5},
             attrs={"direction": "vehicle_to_node", "transfer_index": 0})]


def run(backend, mission, rows):
    if backend == "grid":
        return verify_fixed_candidate(compile_gmcnf(*mission), {"actions": rows}).status
    bundle = compile_from_gmcnf(*mission[:2])
    return solve_gmcnf_milp(bundle, solver="pyscipopt", candidate_actions=rows).optimality_claim


@pytest.mark.parametrize("backend", ["grid", "milp"])
def test_explicit_candidate_control(backend, mission):
    assert run(backend, mission, plan()) == ("sat" if backend == "grid" else "feasible")


FAULTS = {
    "route-duplicate": (0, None), "service-duplicate": (1, None), "transfer-duplicate": (2, None),
    "route-fractional": (0, dict(start_step=1.5)), "route-bool": (0, dict(start_step=True)),
    "route-start": (0, dict(departure_step=0)), "route-arrival": (0, dict(arrival_step=2)),
    "route-end": (0, dict(finish_step=2)), "route-dst": (0, dict(dst="parking_0")),
    "service-node": (1, dict(node_id="parking_0")), "service-end": (1, dict(finish_step=5)),
    "transfer-node": (2, dict(node_id="parking_0")), "transfer-end": (2, dict(finish_step=5)),
    "transfer-owner": (2, dict(vehicle_id="other")), "transfer-start": (2, dict(start_step=2)),
    "transfer-commodity": (2, dict(quantities={"vehicle_bipropellant_kg": 5})),
    "transfer-index": (2, dict(attrs={"transfer_index": 1})),
    "transfer-bool": (2, dict(attrs={"transfer_index": False})),
    "transfer-direction": (2, dict(attrs={"transfer_index": 0, "direction": "node_to_vehicle"})),
}


@pytest.mark.parametrize("backend", ["grid", "milp"])
@pytest.mark.parametrize("fault", FAULTS)
def test_contradictory_fixed_candidate(backend, mission, fault):
    rows = plan()
    index, changes = FAULTS[fault]
    if changes is None:
        rows.append(deepcopy(rows[index]))
    else:
        rows[index].update(changes)
    with pytest.raises(ValueError, match="(?i)candidate|transfer|service|route|step"):
        run(backend, mission, rows)


@pytest.mark.parametrize("backend", ["grid", "milp"])
@pytest.mark.parametrize("case", ["constant", "missing", "zero"])
def test_constant_and_undetermined_amounts(backend, case, mission):
    p = mission[0].model_dump(mode="json")
    transfer = p["services"][0]["effect"]["variable_transfers"][0]
    if case != "constant":
        transfer.update(quantity=None, minimum=0, maximum=5)
    problem = gi.GmcnfProblem.model_validate(p)
    table = gi.compile_route_table(problem)
    models = problem, table, gi.compile_ir(problem, table)
    rows = plan()
    if case == "zero":
        rows[-1]["quantities"]["payload_kg"] = 0
    else:
        rows.pop()
    if case == "missing":
        with pytest.raises(ValueError, match="amount"):
            run(backend, models, rows)
    else:
        assert run(backend, models, rows) == ("sat" if backend == "grid" else "feasible")
