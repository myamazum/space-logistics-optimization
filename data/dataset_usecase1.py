from __future__ import annotations
from typing import Any, Dict


def dataset() -> Dict[str, Any]:
    """
    Use Case 1 (Short-Term) dataset, inspired by Thesis §4.3.3.

    - Customers: 10 GEO satellites
    - Services: 10 total (mix of Inspect / Refuel / StationKeeping), 1 per customer
    - Horizon: 100 days, Δt=2 days → 50 steps
    - Network: DEPOT<->customer star + customer ring + second-neighbor links
    - Servicers: 4 specialized (S1..S4), S4 pre-deployed at GALAXY28 (t=0)
    """
    N = [
        'DEPOT',
        'ECHO12','UFO2','ECHO14','GALAXY28','ANIKF1',
        'AMC10','AMC15','BRASILSATB4','NIMIQ5','INTELSAT14'
    ]
    loops = [(i, i) for i in N]
    star = []
    for c in N:
        if c == 'DEPOT': continue
        star += [('DEPOT', c), (c, 'DEPOT')]
    customers = [n for n in N if n != 'DEPOT']
    ring = []
    for i in range(len(customers)):
        a = customers[i]
        b = customers[(i+1) % len(customers)]
        ring += [(a,b), (b,a)]
    ring2 = []
    for i in range(len(customers)):
        a = customers[i]
        b = customers[(i+2) % len(customers)]
        ring2 += [(a,b), (b,a)]
    A = loops + star + ring + ring2

    T = list(range(0, 50))
    V = ['S1','S2','S3','S4']

    S = [
        'Inspect_ECHO12',
        'Refuel_ECHO14',
        'Inspect_UFO2',
        'StationKeep_GALAXY28',
        'Refuel_ANIKF1',
        'Inspect_AMC10',
        'Refuel_AMC15',
        'Inspect_BRASILSATB4',
        'Refuel_NIMIQ5',
        'Inspect_INTELSAT14',
    ]

    K_C = []
    K_I = ['T1','T2','T3']
    K_tools = ['T1','T2','T3']
    V_serv = V
    V_depot = []
    N_c = customers
    N_p = ['DEPOT']
    N_e = []
    Q = ['HT']

    dur = {'Inspect': 5, 'Refuel': 15, 'StationKeep': 90}
    tau_s = {
        'Inspect_ECHO12': 5,
        'Refuel_ECHO14': 10,
        'Inspect_UFO2': 8,
        'StationKeep_GALAXY28': 0,
        'Refuel_ANIKF1': 12,
        'Inspect_AMC10': 6,
        'Refuel_AMC15': 14,
        'Inspect_BRASILSATB4': 16,
        'Refuel_NIMIQ5': 18,
        'Inspect_INTELSAT14': 20,
    }
    Ws = {}
    for s, tau0 in tau_s.items():
        Ws[s] = list(range(tau0, min(tau0 + 15, T[-1] + 1)))
    beta = {}
    def _dur_for(sname: str) -> int:
        if sname.startswith('Inspect_'): return dur['Inspect']
        if sname.startswith('Refuel_'): return dur['Refuel']
        if sname.startswith('StationKeep_'): return dur['StationKeep']
        return 1
    for s in S:
        d = _dur_for(s)
        for tau in Ws[s]:
            for t in T:
                beta[(s, tau, t)] = 1 if (t >= tau and t < tau + d) else 0

    S_at_node = {
        'ECHO12': ['Inspect_ECHO12'],
        'ECHO14': ['Refuel_ECHO14'],
        'UFO2': ['Inspect_UFO2'],
        'GALAXY28': ['StationKeep_GALAXY28'],
        'ANIKF1': ['Refuel_ANIKF1'],
        'AMC10': ['Inspect_AMC10'],
        'AMC15': ['Refuel_AMC15'],
        'BRASILSATB4': ['Inspect_BRASILSATB4'],
        'NIMIQ5': ['Refuel_NIMIQ5'],
        'INTELSAT14': ['Inspect_INTELSAT14'],
    }

    Delta = {((i,j),t): 2.0 for (i,j) in A for t in T}

    r_s = {s: (10e6 if s.startswith('Inspect_') else (15e6 if s.startswith('Refuel_') else 20e6)) for s in S}
    c_delay_s = {s: (5_000.0 * 2.0 if s.startswith('Inspect_') else 100_000.0 * 2.0) for s in S}
    # gamma[(s,k)] = 1 if service s requires tool k
    gamma = {}
    for s in S:
        if s.startswith('Inspect_'): gamma[(s, 'T1')] = 1
        elif s.startswith('Refuel_'): gamma[(s, 'T2')] = 1
        elif s.startswith('StationKeep_'): gamma[(s, 'T3')] = 1
    c_serv_v = {v: 13_000.0 for v in V}
    q_avail = {((i,j),t,'HT'): 1 for (i,j) in A for t in T}
    q_cost  = {((i,j),'HT'): (0.0 if i==j else 5_000.0) for (i,j) in A}
    dprime = {('DEPOT', 0, 'S1'): 1, ('DEPOT', 0, 'S2'): 1, ('DEPOT', 0, 'S3'): 1, ('GALAXY28', 0, 'S4'): 1}

    params = {
        'S_at_node': S_at_node, 'Ws': Ws, 'beta': beta, 'gamma': gamma,
        'r_s': r_s, 'c_delay_s': c_delay_s, 'tau_s': tau_s,
        'Delta': Delta, 'q_avail': q_avail, 'q_cost': q_cost,
        'c_serv_v': c_serv_v, 'dprime': dprime,
    }
    sets = {
        'N': N, 'A': A, 'T': T, 'V': V,
        'S': S, 'K_C': K_C, 'K_I': K_I, 'K_tools': K_tools,
        'V_serv': V_serv, 'V_depot': V_depot,
        'N_c': N_c, 'N_p': N_p, 'N_e': N_e,
        'Q': Q,
    }
    return {'sets': sets, 'params': params}