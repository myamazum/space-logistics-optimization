from __future__ import annotations
from typing import TYPE_CHECKING, Dict, Iterable
from pyomo.kernel import (
    objective,
    maximize,
    block,
)

if TYPE_CHECKING:
    from ..gmcnf_oos import OptModelBuilder

class Objective:
    def __init__(self, builder: OptModelBuilder) -> None:
        self.builder = builder

    def set_objective(self, m: block) -> block:
        params = self.builder.input_data.get('params', {})

        # Revenue parameters
        r_s = params.get('r_s', {})

        # Mass and cost parameters
        m_k = params.get('m_k', {})
        m_v = params.get('m_v', {})
        c_pdm_k = params.get('c_pdm_k', {})
        c_pdm_v = params.get('c_pdm_v', {})
        c_launch_v = params.get('c_launch_v', {}) or params.get('c_launch', {})
        c_rtrn_v = params.get('c_rtrn_v', {})

        # Delay parameters (rev3 introduces i,s specific mappings)
        c_delay_is = params.get('c_delay_is', {})
        c_delay_s = params.get('c_delay_s', {})
        tau_is = params.get('tau_is', {})
        tau_s = params.get('tau_s', {})

        # Operating costs
        c_inst_v = params.get('c_inst_v', {}) or params.get('c_depot_v', {})
        c_serv_v = params.get('c_serv_v', {})
        q_cost = params.get('q_cost', {})
        q_cost_time = params.get('q_cost_time', {})
        q_route_id = params.get('q_route_id', {})
        route_tiebreaker = str(params.get('route_tiebreaker', 'none'))
        route_tiebreaker_epsilon = float(params.get('route_tiebreaker_epsilon', 0.0) or 0.0)
        candidate_preferred_routes = set(params.get('route_tiebreaker_candidate_route_ids', []) or [])

        Delta = params.get('Delta', {})

        V_launch = set(getattr(m, 'V_launch', []))
        V_inst = set(getattr(m, 'V_inst', []))
        V_serv = set(getattr(m, 'V_serv', []))

        A_ep = set(getattr(m, 'A_ep_idx', []))
        A_pe = set(getattr(m, 'A_pe_idx', []))
        A_hold = set(getattr(m, 'A_hold_idx', []))
        A_trans = set(getattr(m, 'A_trans_idx', []))
        A_earth_out = {a for a in getattr(m, 'A_idx', []) if m.arc_dep[a] in getattr(m, 'N_e', [])}

        service_to_nodes: Dict[str, Iterable[str]] = getattr(m, 'service_to_nodes', {})
        primary_node = {
            s: (sorted(nodes)[0] if nodes else None)
            for s, nodes in service_to_nodes.items()
        }

        def _var(comp, *key):
            try:
                return comp[key]
            except KeyError:
                return 0

        def _delta(arc_idx: int, t_val) -> float:
            arc_tuple = m.arc_map[arc_idx]
            return float(Delta.get((arc_tuple, t_val), Delta.get((arc_idx, t_val), 1.0)))

        def _delay_cost(service: str) -> float:
            node = primary_node.get(service)
            if node is not None:
                nested = c_delay_is.get(node, {})
                if isinstance(nested, dict) and service in nested:
                    return float(nested[service])
                pair_val = c_delay_is.get((node, service)) if isinstance(c_delay_is, dict) else None
                if pair_val is not None:
                    return float(pair_val)
            return float(c_delay_s.get(service, 0.0))

        def _tau_ref(service: str) -> float:
            node = primary_node.get(service)
            if node is not None:
                nested = tau_is.get(node, {})
                if isinstance(nested, dict) and service in nested:
                    return float(nested[service])
                pair_val = tau_is.get((node, service)) if isinstance(tau_is, dict) else None
                if pair_val is not None:
                    return float(pair_val)
            return float(tau_s.get(service, 0.0))

        # --- Revenue term
        J_revenues = sum(
            float(r_s.get(s, 0.0)) * var
            for (s, v, tau), var in m.h.items()
        )

        # --- Launch and return costs ---
        J_launch = 0
        for v in V_launch:
            launch_coeff = float(self._dict_get(c_launch_v, v, default=0.0))
            if launch_coeff:
                for a in A_ep:
                    for t in m.T:
                        cont_flow = sum(_var(m.x_plus_c, v, a, t, k) for k in m.K_C)
                        int_flow = sum(float(m_k.get(k, 0.0)) * _var(m.x_plus_i, v, a, t, k) for k in m.K_I)
                        veh_flow = float(m_v.get(v, 0.0)) * _var(m.y_plus, v, a, t)
                        total_flow = cont_flow + int_flow + veh_flow
                        J_launch += launch_coeff * total_flow

            rtrn_coeff = float(self._dict_get(c_rtrn_v, v, default=0.0))
            if rtrn_coeff:
                for a in A_pe:
                    for t in m.T:
                        y_minus = _var(m.y_minus, v, a, t)
                        J_launch += rtrn_coeff * y_minus

        # --- PDM costs at Earth nodes ---
        J_pdm = 0
        for v in m.V:
            coeff_v = float(self._dict_get(c_pdm_v, v, default=0.0))
            if coeff_v:
                for a in A_earth_out:
                    for t in m.T:
                        J_pdm += coeff_v * _var(m.y_plus, v, a, t)

        for k in m.K_C:
            coeff_k = float(c_pdm_k.get(k, 0.0))
            if coeff_k:
                for v in m.V:
                    for a in A_earth_out:
                        for t in m.T:
                            J_pdm += coeff_k * _var(m.x_plus_c, v, a, t, k)

        for k in m.K_I:
            coeff_k = float(c_pdm_k.get(k, 0.0))
            if coeff_k:
                mass = float(m_k.get(k, 0.0))
                for v in m.V:
                    for a in A_earth_out:
                        for t in m.T:
                            J_pdm += coeff_k * mass * _var(m.x_plus_i, v, a, t, k)

        # --- Delay penalties ---
        J_delay = 0
        for (s, v, tau), var in m.h.items():
            coeff = _delay_cost(s)
            if coeff:
                tau_ref = _tau_ref(s)
                J_delay += coeff * (float(tau) - tau_ref) * var

        # --- Instrument operating costs (parking self-loops) ---
        J_inst = 0
        for v in V_inst:
            coeff = float(self._dict_get(c_inst_v, v, default=0.0))
            if not coeff:
                continue
            for a in set(getattr(m, 'A_p_idx', [])):
                for t in m.T:
                    J_inst += coeff * _delta(a, t) * _var(m.y_plus, v, a, t)

        # --- Servicer operating costs ---
        J_serv = 0
        for v in V_serv:
            coeff = float(self._dict_get(c_serv_v, v, default=0.0))
            if not coeff:
                continue
            for a in A_hold | A_trans:
                for t in m.T:
                    J_serv += coeff * _delta(a, t) * _var(m.y_plus, v, a, t)

        # --- Trajectory selection cost ---
        J_q = sum(
            float(q_cost_time.get((m.arc_map[a], t, q), q_cost.get((m.arc_map[a], q), 0.0))) * var
            for (v, a, t, q), var in m.y_q.items()
        )

        route_rank = {
            route_id: idx
            for idx, route_id in enumerate(sorted({str(route_id) for route_id in q_route_id.values()}), start=1)
        }

        def _route_tiebreak_weight(v, a, t, q) -> float:
            if route_tiebreaker == 'none' or route_tiebreaker_epsilon <= 0.0:
                return 0.0
            route_id = str(q_route_id.get((m.arc_map[a], t, q), ''))
            if route_tiebreaker == 'earliest_start':
                return float(t)
            if route_tiebreaker == 'lexicographic_route_id':
                return float(route_rank.get(route_id, len(route_rank) + 1))
            if route_tiebreaker == 'candidate_preferred':
                return 0.0 if route_id in candidate_preferred_routes else 1.0
            raise ValueError(f"unsupported route_tiebreaker: {route_tiebreaker!r}")

        J_route_tiebreak = route_tiebreaker_epsilon * sum(
            _route_tiebreak_weight(v, a, t, q) * var
            for (v, a, t, q), var in m.y_q.items()
        )

        primary_profit_expr = J_revenues - (J_launch + J_pdm + J_delay + J_inst + J_serv + J_q)
        profit_expr = primary_profit_expr - J_route_tiebreak

        m.obj_components = {
            "revenue": J_revenues,
            "launch_cost": J_launch,
            "pdm_cost": J_pdm,
            "delay_cost": J_delay,
            "depot_operating_cost": J_inst,
            "servicer_operating_cost": J_serv,
            "route_cost": J_q,
            "route_tiebreaker_penalty": J_route_tiebreak,
            "primary_profit": primary_profit_expr,
            "profit": profit_expr,
        }
        m.route_tiebreaker_metadata = {
            "policy": route_tiebreaker,
            "epsilon": route_tiebreaker_epsilon,
            "candidate_route_count": len(candidate_preferred_routes),
            "route_rank_count": len(route_rank),
        }

        # Attach the objective to the model.
        m.obj = objective(expr=profit_expr, sense=maximize)

        return m

    @staticmethod
    def _dict_get(dct: Dict, key, default=0.0):
        if isinstance(dct, dict):
            return dct.get(key, default)
        if dct is None:
            return default
        return dct
