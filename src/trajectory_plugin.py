from __future__ import annotations
from typing import Any, Dict, List, Tuple


def build_simple_plugin_for_scenario_A(sets: Dict[str, Any]) -> Dict[str, Any]:
    """Return a minimal trajectory plugin payload for Scenario A.

    Provides:
      - AQR: list of (i,j,q,r)
      - ToF: Δt per (i,j,q,r)
      - Mub: mass upper bound per (i,j,q,r)
      - qr_avail: availability mask per ((i,j),t,q,r)
      - qr_cost: optional per (i,j,q,r) cost (defaults 0)

    Notes: This is a light, static example. Replace with a real astrodynamics backend as needed.
    """
    N = list(sets.get('N', []))
    A = [tuple(a) for a in sets.get('A', [])]
    T = list(sets.get('T', []))
    Q = list(sets.get('Q', [])) or ['HT']

    # Define r-types for HT (Δt categories)
    # For Scenario A: 1->2 and 2->1 take 2 steps; 2->3 and 3->1 take 1 step.
    # We encode a single r per arc for simplicity: 'r2' or 'r1'.
    AQR: List[Tuple[int, int, str, str]] = []
    ToF: Dict[Tuple[Tuple[int, int], str, str], int] = {}
    Mub: Dict[Tuple[Tuple[int, int], str, str], float] = {}
    qr_avail: Dict[Tuple[Tuple[int, int], int, str, str], int] = {}
    qr_cost: Dict[Tuple[Tuple[int, int], str, str], float] = {}

    def add(i, j, q: str, r: str, dt: int, mub: float = 2000.0, cost: float = 0.0):
        AQR.append((i, j, q, r))
        ToF[((i, j), q, r)] = int(dt)
        Mub[((i, j), q, r)] = float(mub)
        qr_cost[((i, j), q, r)] = float(cost)
        for t in T:
            qr_avail[((i, j), t, q, r)] = 1

    # Determine arcs of interest (exclude self-loops)
    non_self = [(i, j) for (i, j) in A if i != j]
    q = Q[0]
    for (i, j) in non_self:
        if (i, j) in [(1, 2), (2, 1)]:
            add(i, j, q, 'r2', 2)
        elif (i, j) in [(2, 3), (3, 1)]:
            add(i, j, q, 'r1', 1)
        else:
            # default 1-step for any other arcs
            add(i, j, q, 'r1', 1)

    return {
        'AQR': AQR,
        'ToF': ToF,
        'Mub': Mub,
        'qr_avail': qr_avail,
        'qr_cost': qr_cost,
    }

