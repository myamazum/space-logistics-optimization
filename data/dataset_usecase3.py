# data/dataset_usecase3.py
# Corresponds to Thesis §6.3.2: Use Case 3 (Fleet Sizing and Deployment)
# Reflects parameters from §6.3.1, Table 6.1, and Table 6.2
from typing import Any, Dict

def dataset(architecture="versatile") -> Dict[str, Any]:
    """
    Returns the dataset for Use Case 3: Fleet Sizing.
    This scenario focuses on determining the optimal number of servicers and their
    launch schedule over a 10-year horizon to maximize Net Present Value (NPV),
    The 'architecture' argument is accepted for compatibility but ignored, as this use
    case assumes a versatile fleet.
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
    N_e = [] # Earth is implicit via launch variables in this model version

    # Arcs (star + ring)
    A = [(i, i) for i in N]
    A += [('DEPOT', j) for j in N_c] + [(j, 'DEPOT') for j in N_c]
    A += [(N_c[k], N_c[k+1]) for k in range(len(N_c)-1)] + [(N_c[-1], N_c[0])]
    A += [(N_c[k], N_c[k-1]) for k in range(len(N_c))] # bi-directional ring

    # Vehicles (potential fleet of versatile servicers, Table 6.1)
    V = [f'Servicer_{i}' for i in range(1, 7)] # Up to 6 versatile servicers can be launched
    V_serv = V
    V_depot = []
    V_launch = V

    # Services (Homogeneous inspection services for this use case, Table 6.2)
    S = [f'Inspect_C{i}' for i in range(1, num_customers + 1)]
    S_at_node = {f'C{i}': [f'Inspect_C{i}'] for i in range(1, num_customers + 1)}
    S_at_node['DEPOT'] = []

    # Commodities (Tools)
    K_I = ['T_Inspect']
    K_C = []
    K_tools = K_I
    gamma = {(s, 'T_Inspect'): 1 for s in S}

    # Service Windows & Calendar
    Ws = {s: T for s in S} # Can be serviced anytime
    tau_s = {s: 0 for s in S} # Earliest start time
    beta = {}
    for s in S:
        duration_steps = 2 # 60 days
        for tau in Ws[s]:
            for t in range(tau, min(tau + duration_steps, n_steps)):
                beta[s, tau, t] = 1

    # Trajectory (High-Thrust)
    Q = ['HT']
    q_avail = {(i, j, t, 'HT'): 1 for i, j in A for t in T}
    q_cost = {((i,j), 'HT'): (0.0 if i==j else 10_000.0) for i,j in A}
    Delta = {((i,j), t): delta_t_days for i,j in A for t in T}

    # Economics (Chapter 6 parameters)
    # Service revenue and penalties (Table 6.2)
    r_s = {s: 10e6 for s in S} # 10M$ per inspection
    c_delay_s = {s: 5000 * delta_t_days for s in S} # 5k/day penalty
    # Servicer operating cost (Table 6.1)
    c_serv_v = {v: 15_000.0 for v in V} # 15k/day operating cost (per-day, will be scaled by Delta)

    # --- New parameters for Chapter 6 model ---
    # Discount rate (Thesis §6.3.1)
    discount_rate_annual = 0.08
    discount = {t: (1 / (1 + discount_rate_annual)) ** (t * delta_t_days / 365.0) for t in T}

    # Launch cost (Table 6.1)
    launch_cost = {v: 120e6 for v in V_launch} # 120M$ per launch
    fleet_init = {v: 0 for v in V} # No servicers initially in orbit
    dprime = {} # No initial supply on orbit

    # Initial tool supply at Depot
    d = {('DEPOT', 0, k): 100 for k in K_I}

    # Depot operating cost (Table 6.2)
    depot_op_cost = {i: 50000 * delta_t_days for i in N_p} # 50k/day fixed cost for active depot
    
    # Salvage value (Table 6.1)
    servicer_lifetime_years = 5
    value_salvage = {v: launch_cost[v] * max(0, 1 - horizon_years / servicer_lifetime_years) for v in V}
    
    # e_v and H for compatibility
    e_v = {(v, tool): 1 for v in V for tool in K_tools}
    H = {(v, arc, tool): 1 for v in V for arc in A for tool in K_tools}

    # Launch opportunities (Thesis §6.3.1)
    T_launch = [t for t in T if (t * delta_t_days) % 120 == 0] # Every 4 months
    T_depot = T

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