
def dataset() -> dict:
    # ---- Horizon & time step (long-term) ----
    # 3 years with Δt = 10 days -> 109 steps (approx)
    T = list(range(0, 110))  # 0..109
    delta_days_per_step = 10.0  # for scaling costs
    # ---- Nodes (GEO customers + depot) ----
    N = [
        "DEPOT",
        "ECHO12","UFO2","ECHO14","GALAXY28","ANIKF1","AMC10","AMC15",
        "BRASILSATB4","NIMIQ5","INTELSAT14","SES1","TELSTAR11N","ASTRA5B","HYLAS2",
        "EUTELSAT8","ECHOSTAR10","THOR7","ARABSAT5A","BADR7"
    ]
    customers = [n for n in N if n != "DEPOT"]

    # ---- Arcs: self-loops + star (DEPOT<->cust) + ring + second-neighbor ----
    loops = [(i,i) for i in N]
    star = []
    for c in customers:
        star += [("DEPOT", c), (c, "DEPOT")]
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

    # ---- Servicers (specialized), allow growth via launches ----
    V = ["S1","S2","S3","S4","S5","S6"]  # assume fleet up to 6 over 3 years
    V_serv = V
    V_depot = []

    # ---- Services: larger set (mix of Inspect/Refuel/StationKeep) ----
    # we define 20 services across 20 customers (1:1 mapping for clarity)
    S = [
        "Inspect_ECHO12",
        "Refuel_UFO2",
        "Inspect_ECHO14",
        "StationKeep_GALAXY28",
        "Refuel_ANIKF1",
        "Inspect_AMC10",
        "Refuel_AMC15",
        "Inspect_BRASILSATB4",
        "Refuel_NIMIQ5",
        "Inspect_INTELSAT14",
        "Refuel_SES1",
        "Inspect_TELSTAR11N",
        "Refuel_ASTRA5B",
        "Inspect_HYLAS2",
        "Refuel_EUTELSAT8",
        "Inspect_ECHOSTAR10",
        "Refuel_THOR7",
        "Inspect_ARABSAT5A",
        "Refuel_BADR7",
        "Inspect_DEPOT"  # dummy/rare maintenance at depot (optional)
    ]

    # Map service to node (1:1)
    S_at_node = {
        "ECHO12": ["Inspect_ECHO12"],
        "UFO2": ["Refuel_UFO2"],
        "ECHO14": ["Inspect_ECHO14"],
        "GALAXY28": ["StationKeep_GALAXY28"],
        "ANIKF1": ["Refuel_ANIKF1"],
        "AMC10": ["Inspect_AMC10"],
        "AMC15": ["Refuel_AMC15"],
        "BRASILSATB4": ["Inspect_BRASILSATB4"],
        "NIMIQ5": ["Refuel_NIMIQ5"],
        "INTELSAT14": ["Inspect_INTELSAT14"],
        "SES1": ["Refuel_SES1"],
        "TELSTAR11N": ["Inspect_TELSTAR11N"],
        "ASTRA5B": ["Refuel_ASTRA5B"],
        "HYLAS2": ["Inspect_HYLAS2"],
        "EUTELSAT8": ["Refuel_EUTELSAT8"],
        "ECHOSTAR10": ["Inspect_ECHOSTAR10"],
        "THOR7": ["Refuel_THOR7"],
        "ARABSAT5A": ["Inspect_ARABSAT5A"],
        "BADR7": ["Refuel_BADR7"],
        # optional depot maintenance
        "DEPOT": ["Inspect_DEPOT"],
    }

    # ---- Tools (capability tokens) ----
    K_C = []            # continuous commodities not used here
    K_I = ["T1","T2","T3"]
    K_tools = ["T1","T2","T3"]

    # ---- Time-of-flight model and trajectory types (Chapter 5 style) ----
    Q = ["HT","LT"]  # high-thrust, low-thrust
    # Availability for (arc,time,trajectory)
    qr_avail = {((i,j), t, q): 1 for (i,j) in A for t in T for q in Q}

    # Nominal time-of-flight in steps for each arc & trajectory
    # HT is faster; LT is ~3x slower.
    ToF = {}
    for (i,j) in A:
        if i == j:
            ToF[((i,j),"HT")] = 1
            ToF[((i,j),"LT")] = 1
        elif i == "DEPOT" or j == "DEPOT":
            ToF[((i,j),"HT")] = 2
            ToF[((i,j),"LT")] = 6
        elif (i,j) in ring:
            ToF[((i,j),"HT")] = 3
            ToF[((i,j),"LT")] = 9
        elif (i,j) in ring2:
            ToF[((i,j),"HT")] = 4
            ToF[((i,j),"LT")] = 12
        else:
            ToF[((i,j),"HT")] = 5
            ToF[((i,j),"LT")] = 15

    # Per-arc trajectory "activation" cost (e.g., delta-v/fuel, ops burden) - simplified
    q_cost = {}
    for (i,j) in A:
        if i == j:
            q_cost[((i,j),"HT")] = 0.0
            q_cost[((i,j),"LT")] = 0.0
        elif i == "DEPOT" or j == "DEPOT":
            q_cost[((i,j),"HT")] = 150_000.0
            q_cost[((i,j),"LT")] = 60_000.0
        else:
            q_cost[((i,j),"HT")] = 120_000.0
            q_cost[((i,j),"LT")] = 40_000.0

    # Optional AQR (arc-trajectory) adjacency convenience (not strictly required by all models)
    AQR = [((i,j),q) for (i,j) in A for q in Q]

    # ---- Service timing (windows) & durations ----
    # Durations (in steps, Δt=10d): Inspect=1 (10d), Refuel=3 (30d), StationKeep=18 (180d)
    dur = {"Inspect": 1, "Refuel": 3, "StationKeep": 18}
    # Earliest start per service (spread across 3 years)
    tau_s = {
        "Inspect_ECHO12": 3,    "Refuel_UFO2": 5,     "Inspect_ECHO14": 7,
        "StationKeep_GALAXY28": 0,  "Refuel_ANIKF1": 12,  "Inspect_AMC10": 10,
        "Refuel_AMC15": 15,     "Inspect_BRASILSATB4": 20, "Refuel_NIMIQ5": 25,
        "Inspect_INTELSAT14": 28,"Refuel_SES1": 30,    "Inspect_TELSTAR11N": 35,
        "Refuel_ASTRA5B": 40,   "Inspect_HYLAS2": 45, "Refuel_EUTELSAT8": 50,
        "Inspect_ECHOSTAR10": 55,"Refuel_THOR7": 60,   "Inspect_ARABSAT5A": 70,
        "Refuel_BADR7": 80,     "Inspect_DEPOT": 85
    }
    # 6-month windows ~ 18 steps; SK window also limited for planning
    Ws = {}
    for s, tau0 in tau_s.items():
        Ws[s] = list(range(tau0, min(tau0 + 18, T[-1] + 1)))

    # beta[s,tau,t] activity indicator
    beta = {}
    def _dur_for(sname: str) -> int:
        if sname.startswith("Inspect_"): return dur["Inspect"]
        if sname.startswith("Refuel_"): return dur["Refuel"]
        if sname.startswith("StationKeep_"): return dur["StationKeep"]
        return 1
    for s in S:
        d = _dur_for(s)
        for tau in Ws[s]:
            for t in T:
                beta[(s, tau, t)] = 1 if (t >= tau and t < tau + d) else 0

    # ---- Economics ----
    # Revenues
    r_s = {}
    for s in S:
        if s.startswith("Inspect_"): r_s[s] = 10_000_000.0
        elif s.startswith("Refuel_"): r_s[s] = 15_000_000.0
        elif s.startswith("StationKeep_"): r_s[s] = 20_000_000.0
        else: r_s[s] = 5_000_000.0

    # Delay penalty per step (per-day * Δt)
    c_delay_s = {}
    for s in S:
        if s.startswith("Inspect_"): c_delay_s[s] = 5_000.0 * delta_days_per_step
        else: c_delay_s[s] = 100_000.0 * delta_days_per_step  # Refuel & SK

    # Tools required
    gamma = {}
    for s in S:
        if s.startswith("Inspect_"): gamma[(s,"T1")] = 1
        elif s.startswith("Refuel_"): gamma[(s,"T2")] = 1
        elif s.startswith("StationKeep_"): gamma[(s,"T3")] = 1

    # Ops cost per servicer per step = c_serv_v[v] * Delta
    c_serv_v = {v: 13_000.0 for v in V}
    # Delta over arcs/time (days per step)
    Delta = {((i,j),t): delta_days_per_step for (i,j) in A for t in T}

    # ---- Launch & depot ----
    # Allow launches at specific windows; cost per launch (per vehicle id)
    launch_windows = [0, 12, 24, 36, 48, 60, 72, 84, 96]  # roughly every ~4 months (12 steps = 120 days)
    launch_avail_t = {t: 1 for t in launch_windows}
    launch_cost_v = {v: 18_000_000.0 for v in V}  # nominal capex per servicer launch
    # Depot operations fixed cost per step (long-term overheads)
    depot_op_cost_per_day = 50_000.0
    depot_op_cost = {t: depot_op_cost_per_day * delta_days_per_step for t in T}

    # ---- Initial placements (some predeployed assets) ----
    dprime = {
        ("DEPOT", 0, "S1"): 1,
        ("DEPOT", 0, "S2"): 1,
        ("GALAXY28", 0, "S3"): 1,  # on-orbit asset
        ("AMC15", 0, "S4"): 1,     # on-orbit asset
        # S5, S6 are not yet launched at t=0
    }

    # ---- Groupings for solver convenience ----
    N_c = customers
    N_p = ["DEPOT"]
    N_e = []
    K_C = K_C  # already defined

    params = {
        "S_at_node": S_at_node,
        "Ws": Ws, "beta": beta, "gamma": gamma,
        "r_s": r_s, "c_delay_s": c_delay_s, "tau_s": tau_s,
        "Delta": Delta,
        "q_cost": q_cost, "qr_avail": qr_avail, "ToF": ToF, "AQR": AQR,
        "c_serv_v": c_serv_v,
        "dprime": dprime,
        # long-term extras
        "launch_avail_t": launch_avail_t, "launch_cost_v": launch_cost_v,
        "depot_op_cost": depot_op_cost,
    }
    sets = {
        "N": N, "A": A, "T": T, "V": V,
        "S": S, "K_C": K_C, "K_I": K_I, "K_tools": K_tools,
        "V_serv": V_serv, "V_depot": V_depot,
        "N_c": N_c, "N_p": N_p, "N_e": N_e,
        "Q": Q,
    }
    return {"sets": sets, "params": params}
