from __future__ import annotations
from typing import TYPE_CHECKING

from pyomo.kernel import (
    variable,
    variable_dict,
    block,
    NonNegativeIntegers,
    NonNegativeReals,
    Reals,
    Binary,
)

from itertools import product

if TYPE_CHECKING:
    from ..gmcnf_oos import OptModelBuilder

class Variables:
    def __init__(self, builder: OptModelBuilder) -> None:
        self.builder = builder

    def set_variables(self, m: block) -> block:
        self._set_commodity_vars(m)
        return m

    def _set_commodity_vars(self, m: block) -> None:
        """Define commodity variables"""
        params = self.builder.input_data.get('params', {})

        # Vehicle commodity and non-vehicle commodities on arcs per time.
        # These are the core flow variables.
        m.y_plus = variable_dict()
        m.y_minus = variable_dict()
        m.x_plus_c = variable_dict()
        m.x_minus_c = variable_dict()
        m.x_plus_i = variable_dict()
        m.x_minus_i = variable_dict()

        # OOS binaries: assignment and dispatch
        m.h = variable_dict()
        m.b = variable_dict()

        # Arc trajectory-type selection
        m.y_q = variable_dict()

        if bool(params.get('enable_service_payload_constraints', False)):
            m.payload_onboard = variable_dict()
            m.payload_load_at_depot = variable_dict()
            m.payload_delivered = variable_dict()
            m.depot_payload_inventory = variable_dict()
            m.customer_received_payload = variable_dict()

        # In pyomo.kernel, we build variable_dict entries in loops.
        # The indices for these variables are based on the sets defined in Indices class.
        if 'sparse_yq' in params:
            sparse_yq = bool(params.get('sparse_yq'))
        else:
            sparse_yq = float(params.get('q_avail_default', 1.0)) == 0.0 and bool(params.get('q_avail'))
        q_avail_param = params.get('q_avail', {})
        q_avail_default = float(params.get('q_avail_default', 1.0))
        q_allowed_vehicles = params.get('q_allowed_vehicles', {})
        yq_index: list[tuple] = []
        dense_upper_bound = 0

        for v, a, t in product(m.V, m.A_idx, m.T):
            arc_tuple = m.arc_map[a]
            m.y_plus[v, a, t] = variable(domain=NonNegativeIntegers)
            m.y_minus[v, a, t] = variable(domain=NonNegativeIntegers)
            for k in m.K_C:
                m.x_plus_c[v, a, t, k] = variable(domain=NonNegativeReals)
                m.x_minus_c[v, a, t, k] = variable(domain=NonNegativeReals)
            for k in m.K_I:
                m.x_plus_i[v, a, t, k] = variable(domain=NonNegativeIntegers)
                m.x_minus_i[v, a, t, k] = variable(domain=NonNegativeIntegers)
            if m.arc_dep[a] != m.arc_arr[a]:
                q_set = self._available_trajectories(m, v, arc_tuple)
                dense_upper_bound += len(q_set)
                for q in q_set:
                    if sparse_yq:
                        key = (arc_tuple, t, q)
                        if float(q_avail_param.get(key, q_avail_default)) < 1.0:
                            continue
                        allowed = q_allowed_vehicles.get(key)
                        if allowed is not None and str(v) not in {str(item) for item in allowed}:
                            continue
                    m.y_q[v, a, t, q] = variable(domain=Binary)
                    yq_index.append((v, a, t, q))

        m.YQ_INDEX = sorted(yq_index, key=lambda item: (str(item[0]), int(item[1]), int(item[2]), str(item[3])))
        m.YQ_DENSE_UPPER_BOUND = int(dense_upper_bound)
        m.YQ_SPARSE = bool(sparse_yq)
        m.YQ_BY_VAT = {}
        for key in m.YQ_INDEX:
            v, a, t, q = key
            m.YQ_BY_VAT.setdefault((v, a, t), []).append(key)
        m.NONSELF_ARC_TIME_SLOTS_WITH_NO_ROUTE = sum(
            1
            for v, a, t in product(m.V, m.A_idx, m.T)
            if m.arc_dep[a] != m.arc_arr[a] and not m.YQ_BY_VAT.get((v, a, t))
        )

        # OOS binaries: assignment (h) and dispatch (b)
        # h_svτ is 1 if service s is assigned to vehicle v to start at time τ.
        # It is only defined for valid start times τ in the service window Ws_map.
        for s in m.S:
            tau_list = m.Ws_map.get(s, [])
            if not tau_list:
                continue
            for v, tau in product(m.V_serv, tau_list):
                m.h[s, v, tau] = variable(domain=Binary)

        # b_svt is 1 if vehicle v is busy performing service s at time t.
        # It is defined for all time steps and linked to h via constraints.
        for s, v, t in product(m.S, m.V_serv, m.T):
            m.b[s, v, t] = variable(domain=Binary)

        if bool(params.get('enable_service_payload_constraints', False)):
            for v, t in product(m.V_serv, m.T):
                m.payload_onboard[v, t] = variable(domain=NonNegativeReals)
                m.payload_load_at_depot[v, t] = variable(domain=NonNegativeReals)
            for s in m.S:
                tau_list = m.Ws_map.get(s, [])
                for v, tau in product(m.V_serv, tau_list):
                    m.payload_delivered[s, v, tau] = variable(domain=NonNegativeReals)
            for node, t in product(params.get('service_payload_depot_nodes', []) or [], m.T):
                m.depot_payload_inventory[str(node), t] = variable(domain=NonNegativeReals)
            for node, t in product(m.N_c, m.T):
                m.customer_received_payload[node, t] = variable(domain=NonNegativeReals)

    def _available_trajectories(self, m: block, v, arc_tuple) -> list:
        """Return the list of admissible trajectory types for (v, arc)."""
        by_va = getattr(m, 'Q_by_va', {})
        if by_va:
            return by_va.get((v, arc_tuple), [])
        by_v = getattr(m, 'Q_by_v', {})
        if by_v:
            return by_v.get(v, [])
        return list(getattr(m, 'Q', []))
