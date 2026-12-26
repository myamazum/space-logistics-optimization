from __future__ import annotations
from typing import Any, Dict


def dataset(architecture: str = "versatile") -> Dict[str, Any]:
    """
    Use Case 2 (Long-Term) dataset, inspired by Thesis §4.3.4.

    - Customers: 20 GEO satellites
    - Services: 20 total (mix of Inspect / Refuel / StationKeeping), 1 per customer
    - Horizon: 3 years, Δt=1 week (7 days) -> ~156 steps
    - Network: DEPOT<->customer star + customer ring
    - Servicers: Architecture-dependent
        - versatile: 2 large servicers, each capable of all tasks
        - specialized: 6 smaller servicers, 2 for each task type
    """
    # --- Base Sets ---
    customers = [f'SAT_{i:02d}' for i in range(1, 21)]
    N = ['DEPOT'] + customers
    
    loops = [(i, i) for i in N]
    star = [(n, 'DEPOT') for n in customers] + [('DEPOT', n) for n in customers]
    ring = [(customers[i], customers[(i + 1) % len(customers)]) for i in range(len(customers))]
    A = loops + star + ring

    T = list(range(0, 157)) # 3 years * 52.14 weeks/year
    
    service_types = ['Inspect', 'Refuel', 'StationKeep']
    S = [f'{stype}_{c}' for i, c in enumerate(customers) for j, stype in enumerate(service_types) if i % 3 == j]

    K_C = []
    K_I = ['T_Inspect', 'T_Refuel', 'T_StationKeep']
    K_tools = K_I
    
    N_c = customers
    N_p = ['DEPOT']
    N_e = []
    Q = ['HT']

    # --- Architecture-dependent Sets & Params ---
    if architecture == "versatile":
        # §4.3.4: "a fleet of six versatile servicers"
        V = [f'V_Serv_{i}' for i in range(1, 7)]
        V_serv = V
        # Each versatile servicer can perform any task
        e_v = {
            (v, tool): 1 for v in V_serv for tool in K_tools
        }
        # Initial supply of all versatile servicers at the depot
        dprime = {( 'DEPOT', 0, v ): 1 for v in V_serv}
    elif architecture == "specialized":
        # §4.3.4: "a fleet of four specialized servicers (S1, S2, S3, S4)"
        V = ['S1', 'S2', 'S3', 'S4']
        V_serv = V
        V = V_serv
        # S1/S2 for Inspect (T1), S3 for Refuel (T2), S4 for StationKeep (T3)
        e_v = {
            ('S1', 'T_Inspect'): 1, ('S2', 'T_Inspect'): 1,
            ('S3', 'T_Refuel'): 1,
            ('S4', 'T_StationKeep'): 1,
        }
        # Initial supply of all specialized servicers at the depot
        dprime = {( 'DEPOT', 0, v ): 1 for v in V_serv}
    else:
        raise ValueError(f"Unknown architecture: {architecture}")

    V_depot = []

    # --- Parameters ---
    dur = {'Inspect': 2, 'Refuel': 4, 'StationKeep': 12} # Durations in weeks
    tau_s = {s: (i * 7) % T[-1] for i, s in enumerate(S)}

    Ws = {}
    for s, tau0 in tau_s.items():
        # Allow a 12-week window for each service
        Ws[s] = list(range(tau0, min(tau0 + 12, T[-1] + 1)))

    beta = {}
    def _dur_for(sname: str) -> int:
        if sname.startswith('Inspect_'): return dur['Inspect']
        if sname.startswith('Refuel_'): return dur['Refuel']
        if sname.startswith('StationKeep_'): return dur['StationKeep']
        return 1

    for s in S:
        d = _dur_for(s)
        for tau in Ws.get(s, []):
            for t in T:
                beta[(s, tau, t)] = 1 if (t >= tau and t < tau + d) else 0

    S_at_node = {c: [] for c in customers}
    for s in S:
        for c in customers:
            if s.endswith(f'_{c}'):
                S_at_node[c].append(s)
                break

    Delta = {((i,j),t): 7.0 for (i,j) in A for t in T} # 7 days per time step

    r_s = {s: (12e6 if s.startswith('Inspect_') else (20e6 if s.startswith('Refuel_') else 30e6)) for s in S}
    c_delay_s = {s: (10_000.0 * 7.0) for s in S} # $10k/day delay cost
    
    gamma = {}
    for s in S:
        if s.startswith('Inspect_'): gamma[(s, 'T_Inspect')] = 1
        elif s.startswith('Refuel_'): gamma[(s, 'T_Refuel')] = 1
        elif s.startswith('StationKeep_'): gamma[(s, 'T_StationKeep')] = 1

    # Operating cost per week
    if architecture == "versatile":
        # Higher cost for versatile servicers
        c_serv_v = {v: 25_000.0 for v in V}
    else:
        # Lower cost for specialized servicers
        c_serv_v = {v: 10_000.0 for v in V}

    q_avail = {((i,j),t,'HT'): 1 for (i,j) in A for t in T}
    q_cost  = {((i,j),'HT'): (0.0 if i==j else 10_000.0) for (i,j) in A}

    # Capacity (H) is high as this is a scheduling model, not a mass-flow one.
    # e_v is used to gate which vehicle can carry which tool.
    H = { (v, arc, tool): 1 for v in V for arc in A for tool in K_tools }

    params = {
        'S_at_node': S_at_node, 'Ws': Ws, 'beta': beta, 'gamma': gamma,
        'r_s': r_s, 'c_delay_s': c_delay_s, 'tau_s': tau_s,
        'Delta': Delta, 'q_avail': q_avail, 'q_cost': q_cost,
        'c_serv_v': c_serv_v, 'dprime': dprime,
        'H': H, 'e_v': e_v,
    }
    sets = {
        'N': N, 'A': A, 'T': T, 'V': V,
        'S': S, 'K_C': K_C, 'K_I': K_I, 'K_tools': K_tools,
        'V_serv': V_serv, 'V_depot': V_depot,
        'N_c': N_c, 'N_p': N_p, 'N_e': N_e,
        'Q': Q,
    }
    return {'sets': sets, 'params': params}