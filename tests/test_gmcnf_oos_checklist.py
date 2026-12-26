import sys
from pathlib import Path

import pytest
import pyomo.environ as pyo


# Make autocoder/src importable
THIS_DIR = Path(__file__).resolve().parent
SRC_DIR = THIS_DIR.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from gmcnf_oos import build_model, build_oos_sample_data  # noqa: E402


def _count(comp) -> int:
    """Robust count for Pyomo IndexedConstraint/ConstraintList."""
    try:
        return len(comp)
    except TypeError:
        try:
            return sum(1 for _ in comp.values())
        except Exception:
            return 0


def _get_solver():
    """Return an available MILP solver (Gurobi/HiGHS/GLPK) or None."""
    for name in ["gurobi", "gurobi_direct", "gurobi_persistent", "highs", "glpk"]:
        try:
            opt = pyo.SolverFactory(name)
            if opt is not None and opt.available():
                return opt, name
        except Exception:
            continue
    return None, None


def test_structure_counts_on_sample():
    data = build_oos_sample_data()
    m = build_model(data)

    N = list(data['sets']['N'])
    A = [tuple(a) for a in data['sets']['A']]
    T = list(data['sets']['T'])
    V = list(data['sets']['V'])
    S = list(data['sets']['S'])
    K_C = list(data['sets']['K_C'])
    K_I = list(data['sets']['K_I'])
    V_serv = list(data['sets']['V_serv'])
    N_c = list(data['sets']['N_c'])
    Q = list(data['sets'].get('Q', []))

    nN, nA, nT, nV, nS = len(N), len(A), len(T), len(V), len(S)
    nKC, nKI, nVserv, nNc, nQ = len(K_C), len(K_I), len(V_serv), len(N_c), len(Q)

    # Mass balance constraints
    assert _count(m.MassBalanceC) == nT * nN * nV * nKC
    assert _count(m.MassBalanceI) == nT * nN * nV * nKI
    assert _count(m.MassBalanceY) == nT * nN * nV

    # Transform (diagonal)
    assert _count(m.TransformI) == nV * nA * nT * nKI
    assert _count(m.TransformY) == nV * nA * nT

    # Concurrency
    assert _count(m.ConcurrencyI) == nV * nA * nT * nKI

    # Availability gating
    assert _count(m.AvailIPlus) == nV * nA * nT * nKI
    assert _count(m.AvailIMinus) == nV * nA * nT * nKI
    assert _count(m.AvailYPlus) == nV * nA * nT
    assert _count(m.AvailYMinus) == nV * nA * nT

    # b definition and scheduling
    assert _count(m.BDefine) == nS * nVserv * nT
    assert _count(m.AtMostOnce) == nS
    assert _count(m.AtMostOneServicePerVehicleTime) == nVserv * nT

    # Customer-time exclusivity (may be zero if no customer nodes)
    assert _count(m.AtMostOneService) == nNc * nT

    # Tool gating only when i in N_c and (i,i) in A; sample has exactly nVserv*nNc*nT*|K_tools|
    # For sample data: |K_tools| = 1
    assert _count(m.ToolGate) == nVserv * nNc * nT * 1

    # q selection
    assert _count(m.QLink) == nV * nA * nT
    assert _count(m.QAvail) == nV * nA * nT * nQ

    # Pre-travel buffer
    assert _count(m.PreTravelBuffer) == nVserv * max(nT - 1, 0)


@pytest.mark.skipif(_get_solver()[0] is None, reason="No MILP solver available")
def test_dispatch_and_tools_coupling_with_solve():
    data = build_oos_sample_data()
    m = build_model(data)
    opt, name = _get_solver()
    res = opt.solve(m)

    # One start chosen
    starts = []
    for s in m.S:
        for v in m.V_serv:
            for tau in m.T:
                val = m.h[s, v, tau].value or 0
                if val > 0.5:
                    starts.append((s, v, int(tau)))
    assert len(starts) == 1
    s, v, tau = starts[0]
    assert tau == 2  # sample window

    # b active at t in {2,3} (duration=2 in sample beta)
    active = [t for t in m.T if (m.b[s, v, t].value or 0) > 0.5]
    assert set(active) == {2, 3}

    # Tool gating: integer tool flow on self-loop at customer when b=1
    i = list(data['sets']['N_c'])[0]
    k = list(data['sets']['K_tools'])[0]
    for t in active:
        x = m.x_plus_i[v, (i, i), t, k].value
        assert x is not None and x >= 1 - 1e-6

    # Concurrency forces y_plus on the same self-loop when tools flow
    for t in active:
        y = m.y_plus[v, (i, i), t].value
        assert y is not None and y >= 1 - 1e-6


@pytest.mark.skipif(_get_solver()[0] is None, reason="No MILP solver available")
def test_delay_penalty_selects_earliest_tau():
    # Build a small instance with two start options and positive delay penalty
    N = [1, 2]
    A = [(1, 1), (1, 2), (2, 2), (2, 1)]
    T = list(range(0, 8))
    V = ['v1']
    S = ['s1']
    K_I = ['tool']
    data = {
        'sets': {
            'N': N, 'A': A, 'T': T, 'V': V,
            'S': S, 'K_C': [], 'K_I': K_I, 'K_tools': K_I,
            'V_serv': V, 'V_depot': [], 'N_c': [1], 'N_p': [2], 'N_e': [],
            'Q': [],
        },
        'params': {
            'S_at_node': {1: ['s1']},
            'Ws': {'s1': [2, 4]},
            'beta': {('s1', 2, 2): 1, ('s1', 2, 3): 1, ('s1', 4, 4): 1, ('s1', 4, 5): 1},
            'gamma': {('s1', 'tool'): 1},
            'r_s': {'s1': 100.0},
            'c_delay_s': {'s1': 10.0},
            'tau_s': {'s1': 2},
            'Delta': {((i, j), t): 1.0 for (i, j) in A for t in T},
        }
    }
    m = build_model(data)
    opt, _ = _get_solver()
    opt.solve(m)

    chosen = [tau for tau in m.T if (m.h['s1', 'v1', tau].value or 0) > 0.5]
    assert chosen == [2]


@pytest.mark.skipif(_get_solver()[0] is None, reason="No MILP solver available")
def test_time_gating_prefers_feasible_tau():
    # Two tau options, but disable self-loop (1,1) during the early option's active times
    N = [1, 2]
    A = [(1, 1), (1, 2), (2, 2), (2, 1)]
    T = list(range(0, 8))
    V = ['v1']
    S = ['s1']
    K_I = ['tool']
    avail = {((1, 1), t): (0.0 if t in (2, 3) else 1.0) for t in T}
    data = {
        'sets': {
            'N': N, 'A': A, 'T': T, 'V': V,
            'S': S, 'K_C': [], 'K_I': K_I, 'K_tools': K_I,
            'V_serv': V, 'V_depot': [], 'N_c': [1], 'N_p': [2], 'N_e': [],
            'Q': [],
        },
        'params': {
            'S_at_node': {1: ['s1']},
            'Ws': {'s1': [2, 4]},
            'beta': {('s1', 2, 2): 1, ('s1', 2, 3): 1, ('s1', 4, 4): 1, ('s1', 4, 5): 1},
            'gamma': {('s1', 'tool'): 1},
            'r_s': {'s1': 100.0},
            'c_delay_s': {'s1': 0.0},
            'tau_s': {'s1': 2},
            'Delta': {((i, j), t): 1.0 for (i, j) in A for t in T},
            'avail': avail,
        }
    }
    m = build_model(data)
    opt, _ = _get_solver()
    opt.solve(m)

    chosen = [tau for tau in m.T if (m.h['s1', 'v1', tau].value or 0) > 0.5]
    assert chosen == [4]


@pytest.mark.skipif(_get_solver()[0] is None, reason="No MILP solver available")
def test_conflicting_services_same_time_at_customer():
    # Two services at same node with same unique tau so they overlap; model must pick at most one.
    N = [1, 2]
    A = [(1, 1), (1, 2), (2, 2), (2, 1)]
    T = list(range(0, 8))
    V = ['v1']
    S = ['s1', 's2']
    K_I = ['tool']
    beta = {('s1', 2, 2): 1, ('s1', 2, 3): 1, ('s2', 2, 2): 1, ('s2', 2, 3): 1}
    data = {
        'sets': {
            'N': N, 'A': A, 'T': T, 'V': V,
            'S': S, 'K_C': [], 'K_I': K_I, 'K_tools': K_I,
            'V_serv': V, 'V_depot': [], 'N_c': [1], 'N_p': [2], 'N_e': [],
            'Q': [],
        },
        'params': {
            'S_at_node': {1: ['s1', 's2']},
            'Ws': {'s1': [2], 's2': [2]},
            'beta': beta,
            'gamma': {('s1', 'tool'): 1, ('s2', 'tool'): 1},
            'r_s': {'s1': 100.0, 's2': 100.0},
            'c_delay_s': {'s1': 0.0, 's2': 0.0},
            'tau_s': {'s1': 2, 's2': 2},
            'Delta': {((i, j), t): 1.0 for (i, j) in A for t in T},
        }
    }
    m = build_model(data)
    opt, _ = _get_solver()
    opt.solve(m)

    chosen_h = int((m.h['s1', 'v1', 2].value or 0) > 0.5) + int((m.h['s2', 'v1', 2].value or 0) > 0.5)
    # Only one of s1/s2 can start at tau=2
    assert chosen_h == 1


@pytest.mark.xfail(reason="Low-thrust piecewise and mass upper-bound gating not yet implemented in gmcnf_oos.py")
def test_piecewise_and_mass_upper_bound_placeholders():
    # Placeholder to be replaced when the trajectory plugin and piecewise (SOS2) are added.
    assert False
