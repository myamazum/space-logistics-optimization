# data/dataset_usecase4.py
# Corresponds to Thesis §6.3.3: Use Case 4 (Infrastructure Value Assessment)
# Reflects parameters from §6.3.1, Table 6.1, and Table 6.2
from typing import Any, Dict

def dataset(architecture="versatile") -> Dict[str, Any]:
    """
    Returns the dataset for Use Case 4: Architecture Comparison.
    This scenario compares two fleet architectures:
    1. 'versatile': A fleet of six identical, capable servicers.
    2. 'specialized': A fleet of servicers specialized for different tasks.
    The parameters are based on the assumptions in Chapter 6.
    """
    # Time horizon (Thesis §6.3.1)
    delta_t_days = 30
    horizon_years = 10
    n_steps = int(horizon_years * 365 / delta_t_days)
    T = list(range(n_steps))

    # Network (Thesis §6.3.1)
    num_customers = 30
    customers = [f'C{i}' for i in range(1, num_customers + 1)]
    N = ['DEPOT'] + customers
    N_p = ['DEPOT']
    N_c = customers
    N_e = []

    # Arcs
    A = [(i, i) for i in N]
    A += [('DEPOT', j) for j in N_c] + [(j, 'DEPOT') for j in N_c]
    A += [(N_c[k], N_c[k+1]) for k in range(len(N_c)-1)] + [(N_c[-1], N_c[0])]
    A += [(N_c[k], N_c[k-1]) for k in range(len(N_c))]

    # Services (mix of types for 30 customers, Table 6.2)
    S_inspect = [f'Inspect_C{i}' for i in range(1, 11)]
    S_refuel = [f'Refuel_C{i}' for i in range(11, 21)]
    S_sk = [f'StationKeep_C{i}' for i in range(21, 31)]
    S = S_inspect + S_refuel + S_sk
    
    S_at_node = {f'C{i}': [] for i in range(1, num_customers + 1)}
    for s in S:
        node = s.split('_')[1]
        S_at_node[node].append(s)
    S_at_node['DEPOT'] = []

    # Commodities (Tools)
    K_I = ['T_Inspect', 'T_Refuel', 'T_SK']
    K_C = []
    K_tools = K_I

    gamma = {**{(s, 'T_Inspect'): 1 for s in S_inspect},
             **{(s, 'T_Refuel'): 1 for s in S_refuel},
             **{(s, 'T_SK'): 1 for s in S_sk}}

    # Service Windows & Calendar
    Ws = {s: T for s in S}
    tau_s = {s: 0 for s in S}
    beta = {}
    for s in S:
        if 'Inspect' in s: duration_steps = 2 # 60 days
        elif 'Refuel' in s: duration_steps = 3 # 90 days
        else: duration_steps = 5 # 150 days
        for tau in Ws[s]:
            for t in range(tau, min(tau + duration_steps, n_steps)):
                beta[s, tau, t] = 1

    # Trajectory (High-Thrust)
    Q = ['HT']
    q_avail = {((i, j), t, 'HT'): 1 for i, j in A for t in T}
    q_cost = {((i,j), 'HT'): (0.0 if i==j else 10_000.0) for i,j in A}
    Delta = {((i,j), t): delta_t_days for i,j in A for t in T}

    # Economics (Chapter 6 parameters)
    # Service revenue and penalties (Table 6.2)
    r_s = {}
    for s in S_inspect: r_s[s] = 10e6
    for s in S_refuel: r_s[s] = 15e6
    for s in S_sk: r_s[s] = 20e6

    c_delay_s = {s: 5000 * delta_t_days for s in S_inspect}
    for s in S_refuel + S_sk: c_delay_s[s] = 100_000 * delta_t_days

    # Discount rate (Thesis §6.3.1)
    discount_rate_annual = 0.08
    discount = {t: (1 / (1 + discount_rate_annual)) ** (t * delta_t_days / 365.0) for t in T}

    # Depot operating cost (Table 6.2)
    depot_op_cost = {i: 50000 * delta_t_days for i in N_p}
    # Launch opportunities (Thesis §6.3.1)
    T_launch = [t for t in T if (t * delta_t_days) % 120 == 0] # Every 4 months
    T_depot = T

    # --- Architecture-specific parameters (Table 6.1) ---
    if architecture == "versatile":
        V = [f'VServ{i}' for i in range(1, 7)] # 6 versatile servicers
        V_serv = V
        V_launch = V
        c_serv_v = {v: 15_000.0 for v in V} # 15k/day (per-day cost)
        launch_cost = {v: 120e6 for v in V_launch}
        fleet_init = {v: 0 for v in V}
        dprime = {}
        e_v = {(v, tool): 1 for v in V for tool in K_tools}
        servicer_lifetime_years = 5
        value_salvage = {v: launch_cost[v] * max(0, 1 - horizon_years / servicer_lifetime_years) for v in V}

    elif architecture == "specialized":
        V_insp = ['S_Insp_1', 'S_Insp_2']       # 2 for inspection
        V_refuel = ['S_Refuel_1', 'S_Refuel_2'] # 2 for refueling
        V_sk = ['S_SK_1', 'S_SK_2']             # 2 for station-keeping
        V = V_insp + V_refuel + V_sk
        V_serv = V
        V_launch = V

        c_serv_v = {}
        for v in V_insp: c_serv_v[v] = 8_000.0
        for v in V_refuel: c_serv_v[v] = 10_000.0
        for v in V_sk: c_serv_v[v] = 12_000.0

        launch_cost = {}
        for v in V_insp: launch_cost[v] = 80e6
        for v in V_refuel: launch_cost[v] = 100e6
        for v in V_sk: launch_cost[v] = 110e6

        e_v = {
            **{(v, 'T_Inspect'): 1 for v in V_insp},
            **{(v, 'T_Refuel'): 1 for v in V_refuel},
            **{(v, 'T_SK'): 1 for v in V_sk},
        }
        fleet_init = {v: 0 for v in V}
        dprime = {}
        servicer_lifetime_years = 5
        value_salvage = {v: launch_cost[v] * max(0, 1 - horizon_years / servicer_lifetime_years) for v in V}

    else:
        raise ValueError(f"Unknown architecture: {architecture}")

    V_depot = []
    d = {('DEPOT', 0, k): 100 for k in K_I}
    H = {(v, arc, tool): 1 for v in V for arc in A for tool in K_tools}

    sets = {
        'N': N, 'A': A, 'T': T, 'V': V, 'S': S, 'K_I': K_I, 'K_C': K_C,
        'V_serv': V_serv, 'V_depot': V_depot, 'N_c': N_c, 'N_p': N_p, 'N_e': N_e, 'Q': Q,
        'K_tools': K_tools, 'S_at_node': S_at_node,
        'V_launch': V_launch, 'T_launch': T_launch, 'T_depot': T_depot,
    }
    params = {
        'd': d, 'dprime': dprime, 'Ws': Ws, 'beta': beta, 'tau_s': tau_s, 'S_at_node': S_at_node,
        'gamma': gamma, 'r_s': r_s, 'c_delay_s': c_delay_s, 'c_serv_v': c_serv_v,
        'Delta': Delta, 'q_avail': q_avail, 'q_cost': q_cost, 'H': H, 'e_v': e_v,
        'launch_cost': launch_cost, 'fleet_init': fleet_init,
        'depot_op_cost': depot_op_cost, 'discount': discount,
        'value_salvage': value_salvage,
    }
    return {'sets': sets, 'params': params}