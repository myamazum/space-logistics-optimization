def dataset() -> dict:
    """
    Use Case 2 Mini dataset: A reduced, short-horizon version of the long-term
    infrastructure sizing problem for rapid testing and validation of Chapter 6 features.
    """
    # ---- Horizon & time step (short-term test) ----
    # 1 year horizon, Δt = 90 days -> 4 steps
    HORIZON_YEARS = 1
    DAYS_PER_STEP = 90
    T = list(range(int(HORIZON_YEARS * 365 / DAYS_PER_STEP)))  # 0..3
    ANNUAL_DISCOUNT_RATE = 0.08

    # ---- Nodes (2 customers + depot + earth) ----
    N = ['GEO_1', 'GEO_2', 'DEPOT', 'EARTH']
    N_c = ['GEO_1', 'GEO_2']
    N_p = ['DEPOT']
    N_e = ['EARTH']

    # ---- Arcs: self-loops + star (DEPOT<->cust) + launch arc ----
    A = [(i, i) for i in N] + \
        [('DEPOT', 'GEO_1'), ('GEO_1', 'DEPOT')] + \
        [('DEPOT', 'GEO_2'), ('GEO_2', 'DEPOT')] + \
        [('EARTH', 'DEPOT')]

    # ---- Servicers (2 versatile candidates) ----
    V = ['S1', 'S2']
    V_serv = V

    # ---- Services (one per customer) ----
    S = ['Refuel_GEO_1', 'Inspect_GEO_2']
    S_at_node = {'GEO_1': ['Refuel_GEO_1'], 'GEO_2': ['Inspect_GEO_2']}

    # ---- Tools ----
    K_I = ['T_Refuel', 'T_Inspect']
    K_tools = K_I
    gamma = {('Refuel_GEO_1', 'T_Refuel'): 1, ('Inspect_GEO_2', 'T_Inspect'): 1}

    # ---- Service timing ----
    Ws = {'Refuel_GEO_1': [1], 'Inspect_GEO_2': [2]}
    beta = {
        ('Refuel_GEO_1', 1, 1): 1, ('Refuel_GEO_1', 1, 2): 1,  # duration 2
        ('Inspect_GEO_2', 2, 2): 1,  # duration 1
    }
    tau_s = {'Refuel_GEO_1': 1, 'Inspect_GEO_2': 2}

    # ---- Economics ----
    r_s = {'Refuel_GEO_1': 15_000_000.0, 'Inspect_GEO_2': 10_000_000.0}
    c_delay_s = {s: 100_000.0 * DAYS_PER_STEP for s in S}
    c_serv_v = {v: 13_000.0 for v in V}  # Per day
    Delta = {((i, j), t): DAYS_PER_STEP for (i, j) in A for t in T}

    # ---- Chapter 6: Launch, Depot, and Long-Term Economics ----
    V_launch = V
    T_launch = [0, 1]  # Launch possible at t=0 or t=1
    T_depot = T

    fleet_init = {v: 0 for v in V}
    vehicles_init = {}  # No vehicles initially on orbit

    launch_cost = {v: 18_000_000.0 for v in V}
    depot_op_cost = {i: 50_000.0 * DAYS_PER_STEP for i in N_p}
    discount = {t: (1 / (1 + ANNUAL_DISCOUNT_RATE))**(t * DAYS_PER_STEP / 365.0) for t in T}
    value_salvage = {v: 9_000_000.0 for v in V}
    retire_cost = {v: 1_000_000.0 for v in V}

    params = {
        "S_at_node": S_at_node, "Ws": Ws, "beta": beta, "gamma": gamma,
        "r_s": r_s, "c_delay_s": c_delay_s, "tau_s": tau_s,
        "c_serv_v": c_serv_v, "Delta": Delta,
        "vehicles_init": vehicles_init,
        "fleet_init": fleet_init, "launch_cost": launch_cost,
        "depot_op_cost": depot_op_cost, "discount": discount,
        "value_salvage": value_salvage, "retire_cost": retire_cost,
        "q_cost": {}, "qr_avail": {}, "ToF": {}, "AQR": {}, "e_v": {},
    }

    sets = {
        "N": N, "A": A, "T": T, "V": V,
        "S": S, "K_C": [], "K_I": K_I, "K_tools": K_tools,
        "V_serv": V_serv, "V_depot": [],
        "N_c": N_c, "N_p": N_p, "N_e": N_e,
        "Q": [],  # No trajectory types
        "V_launch": V_launch, "T_launch": T_launch, "T_depot": T_depot,
    }
    return {"sets": sets, "params": params}