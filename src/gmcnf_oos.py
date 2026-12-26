"""
GMCNF-OOS (Pyomo) — Generalized Multi-Commodity Network Flow for On-Orbit Service

This module implements an OOS scheduling MILP inspired by:
  - autocoder/doc/gmcnf-oos-model.md (based on Sarton du Jonchay, 2022)

Scope and intent:
  - Captures core dynamic network MILP structure with per-arc commodity flows.
  - Adds OOS-specific binaries for service assignment/dispatch and calendar coupling.
  - Provides simple trajectory-type selection per arc (q), akin to "multiarc".
  - Objective maximizes profit: revenues minus operating and penalty costs.

Notes:
  - This is a schedule-level model. Detailed time-of-flight coupling and low-thrust
    piecewise fuel models are left as future extensions via additional parameters/sets.
  - All data are provided via a single Python dict `data = { 'sets': {...}, 'params': {...} }`.
  - Missing parameters default to reasonable identities or zeros so users can start small
    and progressively add fidelity.
"""
from __future__ import annotations
from typing import Any, Dict, Tuple

import pyomo.environ as pyo


def build_model(data: Dict[str, Any]) -> pyo.ConcreteModel:
    m = pyo.ConcreteModel()
    sets = data.get('sets', {})
    par = data.get('params', {})

    # ---- Sets ----
    N = list(sets.get('N', []))                 # nodes
    A = [tuple(a) for a in sets.get('A', [])]   # arcs over nodes (self-loops allowed)
    T = list(sets.get('T', []))                 # time steps (ordered)
    V = list(sets.get('V', []))                 # vehicles

    S = list(sets.get('S', []))                 # service needs
    K_C = list(sets.get('K_C', []))             # continuous non-vehicle commodities
    K_I = list(sets.get('K_I', []))             # integer non-vehicle commodities
    K_tools = set(sets.get('K_tools', []))      # subset of K_I used as tools

    V_serv = set(sets.get('V_serv', V))         # servicer vehicles
    V_depot = set(sets.get('V_depot', []))      # depot vehicles
    N_c = set(sets.get('N_c', []))              # customer nodes
    N_p = set(sets.get('N_p', []))              # parking/depot nodes
    N_e = set(sets.get('N_e', []))              # Earth nodes

    # Trajectory types per arc (multiarc proxy). Optional and independent of time-of-flight here.
    Q_types = list(sets.get('Q', []))           # trajectory types q (e.g., HT/LT)

    m.N = pyo.Set(initialize=N, ordered=True)
    m.A = pyo.Set(initialize=A, dimen=2, ordered=True)
    m.T = pyo.Set(initialize=T, ordered=True)
    m.V = pyo.Set(initialize=V, ordered=True)
    m.S = pyo.Set(initialize=S, ordered=True)
    m.K_C = pyo.Set(initialize=K_C, ordered=True)
    m.K_I = pyo.Set(initialize=K_I, ordered=True)
    m.K_tools = pyo.Set(initialize=list(K_tools), ordered=True)
    m.V_serv = pyo.Set(initialize=list(V_serv), within=m.V)
    m.V_depot = pyo.Set(initialize=list(V_depot), within=m.V)
    m.N_c = pyo.Set(initialize=list(N_c), within=m.N)
    m.N_p = pyo.Set(initialize=list(N_p), within=m.N)
    m.N_e = pyo.Set(initialize=list(N_e), within=m.N)
    m.Q = pyo.Set(initialize=Q_types, ordered=True)
    # Optional trajectory plugin combos (i,j,q,r)
    raw_AQR = par.get('AQR', [])
    AQR_list = []
    for entry in raw_AQR:
        tpl = tuple(entry)
        if len(tpl) == 4:
            AQR_list.append(tuple(tpl))
        elif len(tpl) == 3:
            first = tpl[0]
            if isinstance(first, (tuple, list)) and len(first) == 2:
                i, j = first[0], first[1]
            else:
                continue
            q = tpl[1]
            r = tpl[2]
            AQR_list.append((i, j, q, r))
        elif len(tpl) == 2 and isinstance(tpl[0], (tuple, list)):
            arc = tuple(tpl[0])
            if len(arc) == 2:
                AQR_list.append((arc[0], arc[1], tpl[1], None))
    m.AQR = pyo.Set(initialize=AQR_list, dimen=4, ordered=True)

    # Outgoing/incoming arc sets per node
    def out_arcs_init(model, i):
        return [a for a in A if a[0] == i]

    def in_arcs_init(model, i):
        return [a for a in A if a[1] == i]

    m.OutArcs = pyo.Set(m.N, within=m.A, initialize=out_arcs_init)
    m.InArcs = pyo.Set(m.N, within=m.A, initialize=in_arcs_init)
    m.SelfArcs = pyo.Set(initialize=[a for a in A if a[0] == a[1]], dimen=2)

    # Node->services mapping (S_i) and service windows (W_s)
    S_at_node: Dict[Any, list] = par.get('S_at_node', {})
    Ws_map: Dict[Any, list] = par.get('Ws', {})

    # ---- Parameters ----
    # Demand/supply (defaults 0)
    d_init = par.get('d', {})
    dprime_init = par.get('dprime', {})
    m.d = pyo.Param(m.N, m.T, m.K_C | m.K_I, default=0.0, initialize=lambda model, i, t, k: float(d_init.get((i, t, k), 0.0)))
    m.dprime = pyo.Param(m.N, m.T, m.V, default=0.0, initialize=lambda model, i, t, v: float(dprime_init.get((i, t, v), 0.0)))

    # Linear costs on flows (optional; defaults 0)
    c_plus_init = par.get('c_plus', {})
    cprime_plus_init = par.get('cprime_plus', {})
    m.c_plus = pyo.Param(m.V, m.A, m.T, m.K_C | m.K_I, default=0.0,
                         initialize=lambda model, v, i, j, t, k: float(c_plus_init.get((v, i, j, t, k), 0.0)))
    m.cprime_plus = pyo.Param(m.V, m.A, m.T, default=0.0,
                              initialize=lambda model, v, i, j, t: float(cprime_plus_init.get((v, i, j, t), 0.0)))

    # Transform and concurrency (identity/pass-through defaults)
    Qx_diag_init = par.get('Qx_diag', {})  # x_minus = Qx * x_plus (per k)
    m.Qx = pyo.Param(m.V, m.A, m.T, m.K_C | m.K_I, default=1.0,
                     initialize=lambda model, v, i, j, t, k: float(Qx_diag_init.get((v, i, j, t, k), 1.0)))
    H_init = par.get('H', {})              # x_plus <= H * e_v * y_plus
    e_v_init = par.get('e_v', {})
    _H_default = 1e6
    m.H = pyo.Param(m.V, m.A, m.K_C | m.K_I, default=_H_default,
                    initialize=lambda model, v, i, j, k: float(H_init.get((v, i, j, k), _H_default)))
    m.e_v = pyo.Param(m.V, m.K_C | m.K_I, default=1.0,
                      initialize=lambda model, v, k: float(e_v_init.get((v, k), 1.0)))

    # Availability per arc-time; durations for objective accounting
    avail_init = par.get('avail', {})
    m.avail = pyo.Param(m.A, m.T, default=1.0, initialize=lambda model, i, j, t: float(avail_init.get((i, j, t), 1.0)))
    Delta_init = par.get('Delta', {})
    m.Delta = pyo.Param(m.A, m.T, default=1.0, initialize=lambda model, i, j, t: float(Delta_init.get((i, j, t), 1.0)))

    # Trajectory type availability and cost per arc/time/type
    q_avail_init = par.get('q_avail', {})  # key ((i,j),t,q) -> 0/1
    q_cost_init = par.get('q_cost', {})    # key ((i,j),q) -> cost
    m.q_avail = pyo.Param(m.A, m.T, m.Q, default=1.0,
                           initialize=lambda model, i, j, t, q: float(q_avail_init.get(((i, j), t, q), 1.0)))
    m.q_cost = pyo.Param(m.A, m.Q, default=0.0,
                          initialize=lambda model, i, j, q: float(q_cost_init.get(((i, j), q), 0.0)))
    # Plugin-specific (q,r) availability/cost and ToF/Mub (all optional)
    qr_avail_init = par.get('qr_avail', {})  # key ((i,j),t,q,r) -> 0/1
    qr_cost_init = par.get('qr_cost', {})    # key ((i,j),q,r) -> cost
    ToF_init = par.get('ToF', {})            # key ((i,j),q,r) -> Δt (int)
    Mub_init = par.get('Mub', {})            # key ((i,j),q,r) -> mass upper bound
    if len(AQR_list) > 0:
        m.qr_avail = pyo.Param(m.AQR, m.T, default=1.0,
                               initialize=lambda model, i, j, q, r, t: float(qr_avail_init.get(((i, j), t, q, r), 1.0)))
        m.qr_cost = pyo.Param(m.AQR, default=0.0,
                              initialize=lambda model, i, j, q, r: float(qr_cost_init.get(((i, j), q, r), 0.0)))
        m.ToF = pyo.Param(m.AQR, default=0,
                          initialize=lambda model, i, j, q, r: int(ToF_init.get(((i, j), q, r), 0)))
        m.Mub = pyo.Param(m.AQR, default=0.0,
                          initialize=lambda model, i, j, q, r: float(Mub_init.get(((i, j), q, r), 0.0)))

    # OOS calendar and mapping
    r_s_init = par.get('r_s', {})
    beta_map: Dict[Tuple[Any, Any, Any], int] = par.get('beta', {})  # (s,tau,t)->0/1
    gamma_init = par.get('gamma', {})
    m.r_s = pyo.Param(m.S, default=0.0, initialize=lambda model, s: float(r_s_init.get(s, 0.0)))

    # Delay/operating/launch/PDM cost parameters (optional)
    c_pdm_k_init = par.get('c_pdm_k', {})
    c_pdm_v_init = par.get('c_pdm_v', {})
    c_launch = float(par.get('c_launch', 0.0))
    m_k_init = par.get('m_k', {})
    m_v_init = par.get('m_v', {})
    c_delay_s_init = par.get('c_delay_s', {})
    tau_s_init = par.get('tau_s', {})
    c_depot_v_init = par.get('c_depot_v', {})
    c_serv_v_init = par.get('c_serv_v', {})

    # ---- Variables ----
    # Vehicle commodity and non-vehicle commodities on arcs per time
    m.y_plus = pyo.Var(m.V, m.A, m.T, domain=pyo.NonNegativeIntegers)
    m.y_minus = pyo.Var(m.V, m.A, m.T, domain=pyo.NonNegativeIntegers)

    m.x_plus_c = pyo.Var(m.V, m.A, m.T, m.K_C, domain=pyo.NonNegativeReals)
    m.x_minus_c = pyo.Var(m.V, m.A, m.T, m.K_C, domain=pyo.NonNegativeReals)
    m.x_plus_i = pyo.Var(m.V, m.A, m.T, m.K_I, domain=pyo.NonNegativeIntegers)
    m.x_minus_i = pyo.Var(m.V, m.A, m.T, m.K_I, domain=pyo.NonNegativeIntegers)

    # OOS binaries: assignment and dispatch
    m.h = pyo.Var(m.S, m.V_serv, m.T, domain=pyo.Binary)  # constrained to tau in Ws via equalities below
    m.b = pyo.Var(m.S, m.V_serv, m.T, domain=pyo.Binary)

    # Arc trajectory-type selection
    m.y_q = pyo.Var(m.V, m.A, m.T, m.Q, domain=pyo.Binary)
    if len(AQR_list) > 0:
        m.y_qr = pyo.Var(m.V, m.AQR, m.T, domain=pyo.Binary)
        m.z_tran_plus = pyo.Var(m.V, m.AQR, m.T, domain=pyo.NonNegativeReals)

    # ---- Core constraints (mass balance, transform, capacity, availability) ----
    def mass_balance_c_rule(model, t, i, v, k):
        out_sum = sum(model.x_plus_c[v, (i, j), t, k] for (i2, j) in model.OutArcs[i])
        in_sum = sum(model.x_minus_c[v, (j, i), t, k] for (j, i2) in model.InArcs[i])
        return out_sum - in_sum <= model.d[i, t, k]
    m.MassBalanceC = pyo.Constraint(m.T, m.N, m.V, m.K_C, rule=mass_balance_c_rule)

    def mass_balance_i_rule(model, t, i, v, k):
        out_sum = sum(model.x_plus_i[v, (i, j), t, k] for (i2, j) in model.OutArcs[i])
        in_sum = sum(model.x_minus_i[v, (j, i), t, k] for (j, i2) in model.InArcs[i])
        return out_sum - in_sum <= model.d[i, t, k]
    m.MassBalanceI = pyo.Constraint(m.T, m.N, m.V, m.K_I, rule=mass_balance_i_rule)

    def mass_balance_y_rule(model, t, i, v):
        out_sum = sum(model.y_plus[v, (i, j), t] for (i2, j) in model.OutArcs[i])
        in_sum = sum(model.y_minus[v, (j, i), t] for (j, i2) in model.InArcs[i])
        return out_sum - in_sum <= model.dprime[i, t, v]
    m.MassBalanceY = pyo.Constraint(m.T, m.N, m.V, rule=mass_balance_y_rule)

    # Transform (diagonal default): x_minus = Qx * x_plus; y_minus = y_plus
    def transform_c_rule(model, v, i, j, t, k):
        return model.x_minus_c[v, (i, j), t, k] == model.Qx[v, (i, j), t, k] * model.x_plus_c[v, (i, j), t, k]
    m.TransformC = pyo.Constraint(m.V, m.A, m.T, m.K_C, rule=transform_c_rule)

    def transform_i_rule(model, v, i, j, t, k):
        return model.x_minus_i[v, (i, j), t, k] == model.Qx[v, (i, j), t, k] * model.x_plus_i[v, (i, j), t, k]
    m.TransformI = pyo.Constraint(m.V, m.A, m.T, m.K_I, rule=transform_i_rule)

    def transform_y_rule(model, v, i, j, t):
        return model.y_minus[v, (i, j), t] == model.y_plus[v, (i, j), t]
    m.TransformY = pyo.Constraint(m.V, m.A, m.T, rule=transform_y_rule)

    # Concurrency/capacity: H x_plus <= e_v * y_plus (component-wise)
    def concurrency_c_rule(model, v, i, j, t, k):
        return model.x_plus_c[v, (i, j), t, k] <= model.H[v, (i, j), k] * model.e_v[v, k] * model.y_plus[v, (i, j), t]
    m.ConcurrencyC = pyo.Constraint(m.V, m.A, m.T, m.K_C, rule=concurrency_c_rule)

    def concurrency_i_rule(model, v, i, j, t, k):
        return model.x_plus_i[v, (i, j), t, k] <= model.H[v, (i, j), k] * model.e_v[v, k] * model.y_plus[v, (i, j), t]
    m.ConcurrencyI = pyo.Constraint(m.V, m.A, m.T, m.K_I, rule=concurrency_i_rule)

    # Availability gating by arc-time and trajectory type
    # Smaller Big-M to reduce numerical range; prefer avail-based variable suppression where possible
    BIGM = 1e6

    def avail_c_plus_rule(model, v, i, j, t, k):
        return model.x_plus_c[v, (i, j), t, k] <= BIGM * model.avail[(i, j), t]
    m.AvailCPlus = pyo.Constraint(m.V, m.A, m.T, m.K_C, rule=avail_c_plus_rule)

    def avail_c_minus_rule(model, v, i, j, t, k):
        return model.x_minus_c[v, (i, j), t, k] <= BIGM * model.avail[(i, j), t]
    m.AvailCMinus = pyo.Constraint(m.V, m.A, m.T, m.K_C, rule=avail_c_minus_rule)

    def avail_i_plus_rule(model, v, i, j, t, k):
        return model.x_plus_i[v, (i, j), t, k] <= BIGM * model.avail[(i, j), t]
    m.AvailIPlus = pyo.Constraint(m.V, m.A, m.T, m.K_I, rule=avail_i_plus_rule)

    def avail_i_minus_rule(model, v, i, j, t, k):
        return model.x_minus_i[v, (i, j), t, k] <= BIGM * model.avail[(i, j), t]
    m.AvailIMinus = pyo.Constraint(m.V, m.A, m.T, m.K_I, rule=avail_i_minus_rule)

    def avail_y_plus_rule(model, v, i, j, t):
        return model.y_plus[v, (i, j), t] <= BIGM * model.avail[(i, j), t]
    m.AvailYPlus = pyo.Constraint(m.V, m.A, m.T, rule=avail_y_plus_rule)

    def avail_y_minus_rule(model, v, i, j, t):
        return model.y_minus[v, (i, j), t] <= BIGM * model.avail[(i, j), t]
    m.AvailYMinus = pyo.Constraint(m.V, m.A, m.T, rule=avail_y_minus_rule)

    # Trajectory type selection: sum_q y_q <= y_plus; y_q <= q_avail
    def q_link_rule(model, v, i, j, t):
        if len(Q_types) == 0:
            return pyo.Constraint.Skip
        return sum(model.y_q[v, (i, j), t, q] for q in model.Q) <= model.y_plus[v, (i, j), t]
    m.QLink = pyo.Constraint(m.V, m.A, m.T, rule=q_link_rule)

    def q_match_rule(model, v, i, j, t):
        if len(Q_types) == 0 or i == j:
            return pyo.Constraint.Skip
        return model.y_plus[v, (i, j), t] == sum(model.y_q[v, (i, j), t, q] for q in model.Q)
    m.QMatch = pyo.Constraint(m.V, m.A, m.T, rule=q_match_rule)

    def q_avail_rule(model, v, i, j, t, q):
        if len(Q_types) == 0:
            return pyo.Constraint.Skip
        return model.y_q[v, (i, j), t, q] <= model.q_avail[(i, j), t, q]
    m.QAvail = pyo.Constraint(m.V, m.A, m.T, m.Q, rule=q_avail_rule)

    # ---- Δt arrival consistency (when trajectory plugin AQR/ToF present) ----
    if len(AQR_list) > 0:
        # Equality between travel arc presence and (q,r) selections on non-self arcs
        def travel_arc_eq_rule(model, v, i, j, t):
            if i == j:
                return pyo.Constraint.Skip
            s = sum(model.y_qr[v, (ii, jj, q, r), t]
                    for (ii, jj, q, r) in model.AQR if ii == i and jj == j)
            return model.y_plus[v, (i, j), t] == s
        m.TravelArcEq = pyo.Constraint(m.V, m.A, m.T, rule=travel_arc_eq_rule)

        # Arrival link at service start only: for tau in W_s, enforce existence of an arrival at tau
        m.StartArrival = pyo.ConstraintList()
        T_list = list(T)
        T_set = set(T_list)
        for s in S:
            # destination node for service s
            dest_nodes = [i for i, sv in S_at_node.items() if s in sv]
            if not dest_nodes:
                continue
            j = dest_nodes[0]
            taus = Ws_map.get(s, [])
            for v in V_serv:
                for tau in taus:
                    arr_terms = []
                    for (ii, jj, q, r) in AQR_list:
                        if jj != j:
                            continue
                        dt = int(pyo.value(m.ToF[(ii, jj, q, r)])) if hasattr(m, 'ToF') else 0
                        u = tau - dt
                        if u in T_set:
                            arr_terms.append(m.y_qr[v, (ii, jj, q, r), u])
                    if len(arr_terms) == 0:
                        m.StartArrival.add(m.h[s, v, tau] == 0)
                    else:
                        m.StartArrival.add(m.h[s, v, tau] <= sum(arr_terms))

        # No service during transit window: for each departure (i,j,q,r) at u
        m.NoServiceInTransit = pyo.ConstraintList()
        # Optionally suppress any arc presence during mid-flight (for clearer logs)
        m.NoPresenceInTransit = pyo.ConstraintList()
        A_len = len(A)
        for v in V_serv:
            for (i, j, q, r) in AQR_list:
                dt = int(pyo.value(m.ToF[(i, j, q, r)])) if hasattr(m, 'ToF') else 0
                if dt <= 0:
                    continue
                for u in T_list:
                    # Transit mid-steps: (u, u+dt) exclusive of arrival time
                    mid_times = [tau for tau in T_list if (tau > u) and (tau < u + dt)]
                    if not mid_times:
                        continue
                    for tau in mid_times:
                        # Sum of active services at tau must be 0 if y_qr[u]==1
                        lhs_b = sum(m.b[ss, v, tau] for ss in S)
                        m.NoServiceInTransit.add(lhs_b <= (1 - m.y_qr[v, (i, j, q, r), u]))
                        # Sum of arc presences at tau must be 0 if y_qr[u]==1 (except potentially the travel arc at u)
                        lhs_y = sum(m.y_plus[v, (ii, jj), tau] for (ii, jj) in A)
                        m.NoPresenceInTransit.add(lhs_y <= A_len * (1 - m.y_qr[v, (i, j, q, r), u]))

        # Ensure presence on destination self-loop at arrival time
        m.ArrivalHoldover = pyo.ConstraintList()
        for v in V_serv:
            for (i, j, q, r) in AQR_list:
                dt = int(pyo.value(m.ToF[(i, j, q, r)])) if hasattr(m, 'ToF') else 0
                if dt < 0:
                    continue
                for u in T_list:
                    t_arr = u + dt
                    if t_arr in T_set and (j, j) in A:
                        m.ArrivalHoldover.add(m.y_plus[v, (j, j), t_arr] >= m.y_qr[v, (i, j, q, r), u])

    # ---- Presence and role gating ----
    # Non-servicers (targets etc.) have no decision presence; leave visualization to plotting layer
    if len(V) > len(V_serv):
        m.NoPresenceForNonServ = pyo.ConstraintList()
        for v in V:
            if v in V_serv:
                continue
            for (i, j) in A:
                for t in T:
                    m.NoPresenceForNonServ.add(m.y_plus[v, (i, j), t] == 0)
                    m.NoPresenceForNonServ.add(m.y_minus[v, (i, j), t] == 0)
            if len(AQR_list) > 0:
                for (i, j, q, r) in AQR_list:
                    for t in T:
                        m.NoPresenceForNonServ.add(m.y_qr[v, (i, j, q, r), t] == 0)

    # One-arc-per-time per servicer (SOS1-like)
    m.OneArcPerTime = pyo.ConstraintList()
    for v in V_serv:
        for t in T:
            m.OneArcPerTime.add(sum(m.y_plus[v, (i, j), t] for (i, j) in A) <= 1)

    # Hold on customer self-loop while servicing
    m.HoldDuringService = pyo.ConstraintList()
    for v in V_serv:
        for i in N_c:
            if (i, i) not in A:
                continue
            services = S_at_node.get(i, [])
            for t in T:
                if services:
                    m.HoldDuringService.add(m.y_plus[v, (i, i), t] >= sum(m.b[s, v, t] for s in services))

    # Optional initial presence at vehicles_init (if provided)
    vehicles_init = par.get('vehicles_init', {})
    if vehicles_init and len(T) > 0:
        t0 = list(T)[0]
        m.InitialPresence = pyo.ConstraintList()
        for v in V_serv:
            i0 = vehicles_init.get(v, None)
            if i0 is not None and (i0, i0) in A:
                m.InitialPresence.add(m.y_plus[v, (i0, i0), t0] == 1)

    # Trajectory plugin links and feasibility gating
    if len(AQR_list) > 0:
        # y_qr <= y_q, and sum_{q,r} y_qr <= y_plus
        def qr_link_q_rule(model, v, i, j, q, r, t):
            return model.y_qr[v, (i, j, q, r), t] <= model.y_q[v, (i, j), t, q]
        m.QRLinkQ = pyo.Constraint(m.V, m.AQR, m.T, rule=qr_link_q_rule)

        def qr_link_arc_rule(model, v, i, j, t):
            s = sum(model.y_qr[v, (i, j, q, r), t] for (ii, jj, q, r) in m.AQR if ii == i and jj == j)
            return s <= model.y_plus[v, (i, j), t]
        m.QRLinkArc = pyo.Constraint(m.V, m.A, m.T, rule=qr_link_arc_rule)

        def qr_avail_rule(model, v, i, j, q, r, t):
            return model.y_qr[v, (i, j, q, r), t] <= model.qr_avail[(i, j, q, r), t]
        m.QRAvail = pyo.Constraint(m.V, m.AQR, m.T, rule=qr_avail_rule)

        # Feasibility gating: z_tran_plus <= Mub * y_qr
        def mub_gate_rule(model, v, i, j, q, r, t):
            return model.z_tran_plus[v, (i, j, q, r), t] <= model.Mub[(i, j, q, r)] * model.y_qr[v, (i, j, q, r), t]
        m.MubGate = pyo.Constraint(m.V, m.AQR, m.T, rule=mub_gate_rule)

    # ---- OOS-specific constraints ----
    # b_{s,v,t} = sum_{tau in Ws[s]} h_{s,v,tau} * beta_{s,tau,t}
    def b_def_rule(model, s, v, t):
        if s not in Ws_map:
            return model.b[s, v, t] == 0
        return model.b[s, v, t] == sum(model.h[s, v, tau] * float(beta_map.get((s, tau, t), 0)) for tau in Ws_map[s])
    m.BDefine = pyo.Constraint(m.S, m.V_serv, m.T, rule=b_def_rule)

    # At-most-once per service across all vehicles and start times
    def at_most_once_rule(model, s):
        taus = Ws_map.get(s, [])
        if len(taus) == 0:
            return pyo.Constraint.Feasible
        return sum(model.h[s, v, tau] for v in model.V_serv for tau in taus) <= 1
    if len(S) > 0:
        m.AtMostOnce = pyo.Constraint(m.S, rule=at_most_once_rule)

    # At most one service at a customer node per time
    def at_most_one_service_rule(model, i, t):
        services = S_at_node.get(i, [])
        if len(services) == 0:
            return pyo.Constraint.Feasible
        return sum(model.b[s, v, t] for v in model.V_serv for s in services) <= 1
    if len(N_c) > 0:
        m.AtMostOneService = pyo.Constraint(m.N_c, m.T, rule=at_most_one_service_rule)

    # Tool presence requirement (Eq. 4.18) on customer self-loops
    def tools_gate_rule(model, v, i, t, k):
        if i not in N_c or (i, i) not in A:
            return pyo.Constraint.Skip
        services = S_at_node.get(i, [])
        return model.x_plus_i[v, (i, i), t, k] >= sum(float(gamma_init.get((s, k), 0)) * model.b[s, v, t] for s in services)
    if len(K_tools) > 0:
        m.ToolGate = pyo.Constraint(m.V_serv, m.N_c, m.T, m.K_tools, rule=tools_gate_rule)

    # Servicer exclusivity: no multitasking
    def at_most_one_per_vehicle_time_rule(model, v, t):
        return sum(model.b[s, v, t] for s in model.S) <= 1
    m.AtMostOneServicePerVehicleTime = pyo.Constraint(m.V_serv, m.T, rule=at_most_one_per_vehicle_time_rule)

    # Optional pre-travel buffer: forbid starting at t+1 if active at t (simplified travel time proxy)
    m.PreTravelBuffer = pyo.ConstraintList()
    try:
        t_sorted = sorted(list(T))
        if t_sorted:
            t_last = t_sorted[-1]
            for v in V_serv:
                for t in t_sorted:
                    if t == t_last:
                        continue
                    lhs = sum(m.b[s, v, t] for s in S) + sum(m.h[s, v, t + 1] for s in S)
                    m.PreTravelBuffer.add(lhs <= 1)
    except Exception:
        pass

    # ---- Objective: maximize profit ----
    # Revenues at assigned starts
    J_revenues = sum(m.r_s[s] * m.h[s, v, tau]
                     for v in V_serv for i in N_c for s in S_at_node.get(i, []) for tau in Ws_map.get(s, []))

    # PDM costs at Earth nodes
    J_pdm = sum(float(c_pdm_k_init.get(k, 0.0)) * m.x_plus_c[v, (i, j), t, k]
                for v in V for (i, j) in A for t in T for k in K_C if i in N_e) \
            + sum(float(c_pdm_k_init.get(k, 0.0)) * float(m_k_init.get(k, 0.0)) * m.x_plus_i[v, (i, j), t, k]
                  for v in V for (i, j) in A for t in T for k in K_I if i in N_e) \
            + sum(float(c_pdm_v_init.get(v, 0.0)) * m.y_plus[v, (i, j), t]
                  for v in V for (i, j) in A for t in T if i in N_e)

    # Launch cost
    J_launch = float(c_launch) * (
        sum(m.x_plus_c[v, (i, j), t, k] for v in V for (i, j) in A for t in T for k in K_C if i in N_e)
        + sum(float(m_k_init.get(k, 0.0)) * m.x_plus_i[v, (i, j), t, k]
              for v in V for (i, j) in A for t in T for k in K_I if i in N_e)
        + sum(float(m_v_init.get(v, 0.0)) * m.y_plus[v, (i, j), t]
              for v in V for (i, j) in A for t in T if i in N_e)
    )

    # Delay costs at chosen start times
    J_delay = sum(float(c_delay_s_init.get(s, 0.0)) * (float(tau) - float(tau_s_init.get(s, 0.0))) * m.h[s, v, tau]
                  for v in V_serv for i in N_c for s in S_at_node.get(i, []) for tau in Ws_map.get(s, []))

    # Depot operating cost (on self-loops at depot nodes)
    J_depots = sum(float(c_depot_v_init.get(v, 0.0)) * m.Delta[(i, i), t] * m.y_plus[v, (i, i), t]
                   for v in V_depot for i in N_p for t in T if (i, i) in A)

    # Servicer operating cost (all arcs from depot/customer nodes)
    J_serv = sum(float(c_serv_v_init.get(v, 0.0)) * m.Delta[(i, j), t] * m.y_plus[v, (i, j), t]
                 for v in V_serv for (i, j) in A for t in T if (i in N_c or i in N_p))

    # Trajectory-type cost for selected q
    J_q = sum(m.q_cost[(i, j), q] * m.y_q[v, (i, j), t, q]
              for v in V for (i, j) in A for t in T for q in Q_types)
    if len(AQR_list) > 0:
        J_q += sum(m.qr_cost[(i, j, q, r)] * m.y_qr[v, (i, j, q, r), t]
                   for v in V for (i, j, q, r) in AQR_list for t in T)

    m.OBJ = pyo.Objective(expr=J_revenues - J_pdm - J_launch - J_delay - J_depots - J_serv - J_q,
                          sense=pyo.maximize)

    # Metadata for downstream analysis
    m.meta = {
        'S_at_node': S_at_node,
        'Ws': Ws_map,
        # pass-through optional helpers for visualization
        'targets_init': par.get('targets_init', {}),
        'vehicles_init': par.get('vehicles_init', {}),
    }
    return m
