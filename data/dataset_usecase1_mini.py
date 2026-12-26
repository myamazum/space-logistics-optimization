
def dataset() -> dict:
    """Use-Case-1 mini dataset following a simplified OOS (Chapter 4) setup.
    Horizon: 100 days, Δt = 2 days → T = 50 steps
    Nodes: DEPOT + 3 GEO customers
    Services: Inspection at ECHO12, Refueling at ECHO14
    Servicers: 4 specialized, but only S1 (T1) & S2 (T2) are necessary for these services
    """
    # ---- sets ----
    N = ['DEPOT', 'ECHO12', 'UFO2', 'ECHO14']
    loops = [(i, i) for i in N]
    transfers = [('DEPOT','ECHO12'), ('ECHO12','DEPOT'),
                 ('DEPOT','UFO2'),   ('UFO2','DEPOT'),
                 ('DEPOT','ECHO14'), ('ECHO14','DEPOT')]
    A = loops + transfers
    T = list(range(0, 50))                 # 100 days with Δt=2 days
    V = ['S1','S2','S3','S4']              # specialized
    S = ['Inspect_ECHO12', 'Refuel_ECHO14']
    K_C = []                               # keep minimal
    K_I = ['T1','T2','T3','T4']
    K_tools = ['T1','T2']
    V_serv = V
    V_depot = []                           # not using depot vehicles
    N_c = ['ECHO12','UFO2','ECHO14']
    N_p = ['DEPOT']
    N_e = []                               # no Earth node in this mini
    Q = ['HT']                             # Chapter 4 high-thrust only

    # ---- service windows & beta (durations scaled by Δt=2) ----
    # Inspection: duration 10 days → 5 steps; window 30 days → 15 steps; earliest start τ*=10 days → step 5
    # Refueling:  duration 30 days → 15 steps; window 30 days → 15 steps; earliest start τ*=20 days → step 10
    Ws = {
        'Inspect_ECHO12': list(range(5, 5+15)),   # steps 5..19
        'Refuel_ECHO14':  list(range(10,10+15)),  # steps 10..24
    }
    def beta_for(dur, tau, t):
        return 1 if (t >= tau and t < tau+dur) else 0
    beta = {}
    for tau in Ws['Inspect_ECHO12']:
        for t in T:
            beta[('Inspect_ECHO12', tau, t)] = beta_for(5, tau, t)
    for tau in Ws['Refuel_ECHO14']:
        for t in T:
            beta[('Refuel_ECHO14', tau, t)] = beta_for(15, tau, t)

    # ---- mapping services to nodes (S_i) ----
    S_at_node = {
        'ECHO12': ['Inspect_ECHO12'],
        'ECHO14': ['Refuel_ECHO14'],
    }

    # ---- costs & parameters ----
    # Each step corresponds to Δt=2 days. Use Delta to scale per-day operating costs in the objective.
    Delta = {((i,j),t): 2.0 for (i,j) in A for t in T}  # 2 days/step

    # Revenues (in dollars)
    r_s = {'Inspect_ECHO12': 10_000_000.0,
           'Refuel_ECHO14':  15_000_000.0}

    # Delay penalties per step (per-day × 2)
    c_delay_s = {'Inspect_ECHO12': 5_000.0 * 2.0,
                 'Refuel_ECHO14': 100_000.0 * 2.0}
    # Earliest start (in steps)
    tau_s = {'Inspect_ECHO12': 5, 'Refuel_ECHO14': 10}

    # Tool requirements (γ_{s,k})
    gamma = {('Inspect_ECHO12','T1'): 1,
             ('Refuel_ECHO14','T2'): 1}

    # Specialized servicer operating costs (per day). They will be multiplied by Delta in the objective.
    c_serv_v = {'S1': 13_000.0, 'S2': 13_000.0, 'S3': 13_000.0, 'S4': 13_000.0}

    # Trajectory-type availability/cost (HT only in this minimal dataset)
    q_avail = {((i,j),t,'HT'): 1 for (i,j) in A for t in T}
    q_cost  = {((i,j),'HT'): (0.0 if i==j else 5_000.0) for (i,j) in A}  # small per-transfer fee

    params = {
        'S_at_node': S_at_node,
        'Ws': Ws, 'beta': beta, 'gamma': gamma,
        'r_s': r_s, 'c_delay_s': c_delay_s, 'tau_s': tau_s,
        'Delta': Delta,
        'q_avail': q_avail, 'q_cost': q_cost,
        'c_serv_v': c_serv_v,
        # Optional: place servicers initially by setting dprime[(i,t,v)] = 1
        # Example: dprime = {('DEPOT', 0, 'S1'): 1, ('DEPOT', 0, 'S2'): 1}
        # Add to params if your model consumes it.
    }
    sets = {
        'N': N, 'A': A, 'T': T, 'V': V,
        'S': S, 'K_C': K_C, 'K_I': K_I, 'K_tools': K_tools,
        'V_serv': V_serv, 'V_depot': V_depot,
        'N_c': N_c, 'N_p': N_p, 'N_e': N_e,
        'Q': Q,
    }
    return {'sets': sets, 'params': params}
