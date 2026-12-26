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

        # In pyomo.kernel, we build variable_dict entries in loops.
        # The indices for these variables are based on the sets defined in Indices class.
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
            q_set = self._available_trajectories(m, v, arc_tuple)
            for q in q_set:
                m.y_q[v, a, t, q] = variable(domain=Binary)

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

    def _available_trajectories(self, m: block, v, arc_tuple) -> list:
        """Return the list of admissible trajectory types for (v, arc)."""
        by_va = getattr(m, 'Q_by_va', {})
        if by_va:
            return by_va.get((v, arc_tuple), [])
        by_v = getattr(m, 'Q_by_v', {})
        if by_v:
            return by_v.get(v, [])
        return list(getattr(m, 'Q', []))
