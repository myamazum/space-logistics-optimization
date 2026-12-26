from __future__ import annotations
from typing import TYPE_CHECKING, Dict, Any, Iterable, List
from itertools import product
from pyomo.kernel import (
    constraint,
    constraint_dict,
    block,
)

if TYPE_CHECKING:
    from ..gmcnf_oos import OptModelBuilder


class Constraints:
    """
    Defines and sets all constraints for the GMCNF-OOS model using pyomo.kernel.
    Rev3 extends the rev2 structure with launch/parking/customer sequencing rules.
    """

    def __init__(self, builder: OptModelBuilder) -> None:
        self.builder = builder

    def set_constraints(self, m: block) -> block:
        """Orchestrate the creation of all constraint groups."""
        params = self.builder.input_data.get('params', {})

        self._set_mass_balance_constraints(m, params)
        self._set_transform_constraints(m, params)
        self._set_concurrency_constraints(m, params)
        self._set_availability_constraints(m, params)
        self._set_trajectory_type_constraints(m, params)
        self._set_presence_and_gating_constraints(m, params)
        self._set_oos_constraints(m, params)
        self._set_service_payload_constraints(m, params)
        self._set_launch_and_return_constraints(m, params)
        self._set_parking_node_constraints(m, params)
        self._set_instrument_constraints(m, params)
        self._set_customer_node_constraints(m, params)

        # OOS trajectory plug-ins (AQR) still omitted pending variable support.
        return m

    # ------------------------------------------------------------------
    # Core flow constraints
    # ------------------------------------------------------------------

    def _set_mass_balance_constraints(self, m: block, params: Dict[str, Any]) -> None:
        """Sets mass balance constraints for all commodities and vehicles at each node."""
        m.mass_balance_c = constraint_dict()
        m.mass_balance_i = constraint_dict()
        m.mass_balance_y = constraint_dict()

        d = params.get('d', {})
        dprime = params.get('dprime', {})

        use_dynamic_vehicle_presence = bool(self._initial_vehicle_positions(m, params))

        for t, i, v in product(m.T, m.N, m.V):
            if not use_dynamic_vehicle_presence:
                # Compatibility same-time vehicle balance.  Datasets with explicit
                # initial positions use vehicle_flow_continuity instead because
                # this inequality blocks multi-step departures after t0.
                out_sum_y = sum(m.y_plus.get((v, a, t), 0) for a in m.OutArcs.get(i, []))
                in_sum_y = sum(m.y_minus.get((v, a, t), 0) for a in m.InArcs.get(i, []))
                demand_y = float(dprime.get((i, t, v), 0.0))
                m.mass_balance_y[t, i, v] = constraint(out_sum_y - in_sum_y <= demand_y)

            # Commodity balances
            for k in m.K_C:
                out_sum_c = sum(m.x_plus_c.get((v, a, t, k), 0) for a in m.OutArcs.get(i, []))
                in_sum_c = sum(m.x_minus_c.get((v, a, t, k), 0) for a in m.InArcs.get(i, []))
                demand_c = float(d.get((i, t, k), 0.0))
                m.mass_balance_c[t, i, v, k] = constraint(out_sum_c - in_sum_c <= demand_c)
            for k in m.K_I:
                out_sum_i = sum(m.x_plus_i.get((v, a, t, k), 0) for a in m.OutArcs.get(i, []))
                in_sum_i = sum(m.x_minus_i.get((v, a, t, k), 0) for a in m.InArcs.get(i, []))
                demand_i = float(d.get((i, t, k), 0.0))
                m.mass_balance_i[t, i, v, k] = constraint(out_sum_i - in_sum_i <= demand_i)

    def _set_transform_constraints(self, m: block, params: Dict[str, Any]) -> None:
        """Sets flow transformation constraints on each arc."""
        m.transform_c = constraint_dict()
        m.transform_i = constraint_dict()
        m.transform_y = constraint_dict()

        Qx_diag = params.get('Qx_diag', {})

        for v, a, t in product(m.V, m.A_idx, m.T):
            # Vehicle transform (y_minus = y_plus)
            m.transform_y[v, a, t] = constraint(m.y_minus[v, a, t] == m.y_plus[v, a, t])

            # Commodity transform (x_minus = Qx * x_plus)
            arc_tuple = m.arc_map[a]
            for k in m.K_C:
                qx_val = float(Qx_diag.get((v, arc_tuple, t, k), 1.0))
                m.transform_c[v, a, t, k] = constraint(
                    m.x_minus_c[v, a, t, k] == qx_val * m.x_plus_c[v, a, t, k]
                )
            for k in m.K_I:
                qx_val = float(Qx_diag.get((v, arc_tuple, t, k), 1.0))
                m.transform_i[v, a, t, k] = constraint(
                    m.x_minus_i[v, a, t, k] == qx_val * m.x_plus_i[v, a, t, k]
                )

    def _set_concurrency_constraints(self, m: block, params: Dict[str, Any]) -> None:
        """Links commodity flows to vehicle flows (capacity)."""
        m.concurrency_c = constraint_dict()
        m.concurrency_i = constraint_dict()

        H = params.get('H', {})
        e_v = params.get('e_v', {})
        _H_default = 1e6

        for v, a, t in product(m.V, m.A_idx, m.T):
            arc_tuple = m.arc_map[a]
            for k in m.K_C:
                h_val = float(H.get((v, arc_tuple, k), _H_default))
                ev_val = float(e_v.get((v, k), 1.0))
                m.concurrency_c[v, a, t, k] = constraint(
                    m.x_plus_c[v, a, t, k] <= h_val * ev_val * m.y_plus[v, a, t]
                )
            for k in m.K_I:
                h_val = float(H.get((v, arc_tuple, k), _H_default))
                ev_val = float(e_v.get((v, k), 1.0))
                m.concurrency_i[v, a, t, k] = constraint(
                    m.x_plus_i[v, a, t, k] <= h_val * ev_val * m.y_plus[v, a, t]
                )

    def _set_availability_constraints(self, m: block, params: Dict[str, Any]) -> None:
        """Gates flows based on arc-time availability using Big-M."""
        m.avail_y_plus = constraint_dict()
        avail = params.get('avail', {})
        BIGM = 1e6  # Reasonable default

        for v, a, t in product(m.V, m.A_idx, m.T):
            avail_val = float(avail.get((m.arc_map[a], t), 1.0))
            m.avail_y_plus[v, a, t] = constraint(m.y_plus[v, a, t] <= BIGM * avail_val)

    def _set_trajectory_type_constraints(self, m: block, params: Dict[str, Any]) -> None:
        """Links trajectory selection binaries (y_q) to vehicle presence (y_plus)."""
        if not (getattr(m, 'Q', None) or getattr(m, 'Q_by_v', None) or getattr(m, 'Q_by_va', None)):
            return

        m.q_link = constraint_dict()
        m.q_match = constraint_dict()
        m.q_avail = constraint_dict()
        q_avail_param = params.get('q_avail', {})
        q_avail_default = float(params.get('q_avail_default', 1.0))

        for v, a, t in product(m.V, m.A_idx, m.T):
            if m.arc_dep[a] == m.arc_arr[a]:
                continue
            yq_keys = list(getattr(m, 'YQ_BY_VAT', {}).get((v, a, t), []))
            if yq_keys:
                sum_yq = sum(m.y_q[key] for key in yq_keys)
            else:
                sum_yq = 0

            m.q_match[v, a, t] = constraint(m.y_plus[v, a, t] == sum_yq)

            for _v, _a, _t, q in yq_keys:
                q_avail_val = float(q_avail_param.get((m.arc_map[a], t, q), q_avail_default))
                yq_var = m.y_q.get((v, a, t, q))
                if yq_var is not None and q_avail_val < 1.0:
                    m.q_avail[v, a, t, q] = constraint(yq_var <= q_avail_val)

    def _trajectory_options(self, m: block, v, a_idx) -> list:
        """Return trajectory options defined for a vehicle/arc pair."""
        arc_tuple = m.arc_map[a_idx]
        by_va = getattr(m, 'Q_by_va', {})
        if by_va:
            return by_va.get((v, arc_tuple), [])
        by_v = getattr(m, 'Q_by_v', {})
        if by_v:
            options = by_v.get(v)
            if options is not None:
                return options
        return list(getattr(m, 'Q', []))

    def _route_duration(self, m: block, params: Dict[str, Any], a_idx, t_start, q) -> int:
        """Return the discrete duration for a selected non-self transfer."""
        arc_tuple = m.arc_map[a_idx]
        q_duration = params.get('q_duration', {})
        duration = q_duration.get((arc_tuple, t_start, q))
        if duration is None:
            arrival = params.get('q_arrival_step', {}).get((arc_tuple, t_start, q))
            if arrival is not None:
                duration = int(arrival) - int(t_start)
        if duration is None:
            return 1
        return max(1, int(duration))

    def _initial_vehicle_positions(self, m: block, params: Dict[str, Any]) -> Dict[Any, Any]:
        """Return explicit vehicle-node initial positions.

        Newer Sarton-derived datasets provide vehicles_init.  Older datasets
        often encode the same information as dprime[(node, t0, vehicle)] = 1.
        """
        vehicles_init = dict(params.get('vehicles_init', {}) or {})
        if vehicles_init or not m.T:
            return vehicles_init

        dprime = params.get('dprime', {})
        t0 = m.T[0]
        for key, value in dprime.items():
            try:
                node, t, vehicle = key
            except Exception:
                continue
            if t == t0 and float(value) > 0:
                vehicles_init[vehicle] = node
        return vehicles_init

    def _set_presence_and_gating_constraints(self, m: block, params: Dict[str, Any]) -> None:
        """Enforce vehicle route occupancy and one-step location continuity."""
        m.one_arc_per_time = constraint_dict()
        for v, t in product(m.V_serv, m.T):
            sum_yplus = sum(m.y_plus.get((v, a, t), 0) for a in m.A_idx)
            m.one_arc_per_time[v, t] = constraint(sum_yplus <= 1)

        vehicles_init = self._initial_vehicle_positions(m, params)
        if vehicles_init and m.T:
            t0 = m.T[0]
            m.initial_location = constraint_dict()
            for v in m.V_serv:
                init_node = vehicles_init.get(v)
                for i in m.N:
                    sum_out = sum(m.y_plus.get((v, a, t0), 0) for a in m.OutArcs.get(i, []))
                    rhs = 1 if init_node == i else 0
                    m.initial_location[v, i] = constraint(sum_out == rhs)

            m.vehicle_flow_continuity = constraint_dict()
            times = sorted(m.T)
            self_arcs_by_node = {m.arc_dep[a]: a for a in m.SelfArcs}
            incoming_transfers = {
                i: [a for a in m.InArcs.get(i, []) if m.arc_dep[a] != m.arc_arr[a]]
                for i in m.N
            }
            prior_times_by_t = {t: [tau for tau in times if tau < t] for t in times}
            for idx in range(1, len(times)):
                t_prev = times[idx - 1]
                t = times[idx]
                for v, i in product(m.V_serv, m.N):
                    out_now = sum(m.y_plus.get((v, a, t), 0) for a in m.OutArcs.get(i, []))
                    arrivals = 0

                    self_arc = self_arcs_by_node.get(i)
                    if self_arc is not None:
                        arrivals += m.y_plus.get((v, self_arc, t_prev), 0)

                    for a in incoming_transfers.get(i, []):
                        for tau in prior_times_by_t[t]:
                            for _v, _a, _tau, q in getattr(m, 'YQ_BY_VAT', {}).get((v, a, tau), []):
                                yq_var = m.y_q.get((v, a, tau, q))
                                if yq_var is None:
                                    continue
                                if int(tau) + self._route_duration(m, params, a, tau, q) == int(t):
                                    arrivals += yq_var

                    m.vehicle_flow_continuity[v, i, t] = constraint(out_now == arrivals)

        m.hold_during_service = constraint_dict()
        customer_self_arcs = {a for a in m.SelfArcs if m.arc_dep[a] in m.N_c}
        for v, a, t in product(m.V_serv, customer_self_arcs, m.T):
            i = m.arc_dep[a]
            services = m.S_at_node.get(i, [])
            if not services:
                continue
            sum_b = sum(m.b.get((s, v, t), 0) for s in services)
            m.hold_during_service[v, a, t] = constraint(m.y_plus[v, a, t] >= sum_b)

    def _set_oos_constraints(self, m: block, params: Dict[str, Any]) -> None:
        """Sets On-Orbit Servicing specific constraints (rev2 baseline)."""
        m.service_completion_guard = constraint_dict()
        duration_s = params.get('duration_s', {})
        if duration_s and m.T:
            last_t = max(m.T)
            for (s, v, tau), h_var in m.h.items():
                duration = int(duration_s.get(s, 0))
                if duration > 0 and int(tau) + duration - 1 > last_t:
                    m.service_completion_guard[s, v, tau] = constraint(h_var == 0)

        m.b_define = constraint_dict()
        for s, v, t in product(m.S, m.V_serv, m.T):
            if s not in m.Ws_map:
                m.b_define[s, v, t] = constraint(m.b[s, v, t] == 0)
                continue
            sum_h_beta = sum(
                m.h.get((s, v, tau), 0) * float(m.beta_map.get((s, tau, t), 0))
                for tau in m.Ws_map[s]
            )
            m.b_define[s, v, t] = constraint(m.b[s, v, t] == sum_h_beta)

        m.at_most_once = constraint_dict()
        for s in m.S:
            taus = m.Ws_map.get(s, [])
            if not taus:
                continue
            sum_h = sum(m.h.get((s, v, tau), 0) for v in m.V_serv for tau in taus)
            m.at_most_once[s] = constraint(sum_h <= 1)

        m.mandatory_service = constraint_dict()
        policy = str(params.get('service_selection_policy', 'optional'))
        if policy == 'mandatory_all':
            mandatory_services = list(m.S)
        else:
            mandatory_services = list(params.get('mandatory_services', []) or [])
        if policy not in {'optional', 'mandatory_list', 'mandatory_all'}:
            raise ValueError(f"Unsupported service_selection_policy: {policy!r}")
        if policy == 'mandatory_list' or policy == 'mandatory_all' or mandatory_services:
            for s in mandatory_services:
                if s not in m.S:
                    raise ValueError(f"mandatory service {s!r} is not in model service set")
                taus = m.Ws_map.get(s, [])
                sum_h = sum(m.h.get((s, v, tau), 0) for v in m.V_serv for tau in taus)
                m.mandatory_service[s] = constraint(sum_h == 1)

        m.at_most_one_service = constraint_dict()
        for i, t in product(m.N_c, m.T):
            services = m.S_at_node.get(i, [])
            if not services:
                continue
            sum_b = sum(m.b.get((s, v, t), 0) for v in m.V_serv for s in services)
            m.at_most_one_service[i, t] = constraint(sum_b <= 1)

        m.tool_gate = constraint_dict()
        gamma = params.get('gamma', {})
        e_v = params.get('e_v', {})
        customer_self_arcs = {a for a in m.SelfArcs if m.arc_dep[a] in m.N_c}
        for v, a, t, k in product(m.V_serv, customer_self_arcs, m.T, m.K_tools):
            i = m.arc_dep[a]
            services = m.S_at_node.get(i, [])
            if not services:
                continue
            required_tools = sum(float(gamma.get((s, k), 0)) * m.b.get((s, v, t), 0) for s in services)
            if (v, a, t, k) in m.x_plus_i:
                m.tool_gate[v, a, t, k] = constraint(m.x_plus_i[v, a, t, k] >= required_tools)
            else:
                m.tool_gate[v, a, t, k] = constraint(required_tools <= float(e_v.get((v, k), 0.0)))

        m.at_most_one_service_per_vehicle_time = constraint_dict()
        for v, t in product(m.V_serv, m.T):
            sum_b = sum(m.b.get((s, v, t), 0) for s in m.S)
            m.at_most_one_service_per_vehicle_time[v, t] = constraint(sum_b <= 1)

    def _set_service_payload_constraints(self, m: block, params: Dict[str, Any]) -> None:
        """Track reconstructed refueling-service payload as a conserved resource.

        The commodity event is aligned with the CPN/Z3 resource model: a
        refueling service consumes vehicle payload and credits the customer node
        when the service finishes, i.e. at ``tau + duration_s``.
        """
        if not bool(params.get('enable_service_payload_constraints', False)):
            return

        m.payload_initial = constraint_dict()
        m.payload_capacity = constraint_dict()
        m.payload_delivery_link = constraint_dict()
        m.payload_vehicle_balance = constraint_dict()
        m.payload_load_gate = constraint_dict()
        m.payload_depot_initial = constraint_dict()
        m.payload_depot_balance = constraint_dict()
        m.payload_customer_initial = constraint_dict()
        m.payload_customer_balance = constraint_dict()

        times = sorted(m.T)
        if not times:
            return
        t0 = times[0]

        service_demands = params.get('service_resource_demands', {}) or {}
        duration_s = params.get('duration_s', {}) or {}
        service_node = params.get('service_node', {}) or {}
        capacity_by_vehicle = params.get('service_payload_capacity_kg', {}) or {}
        initial_by_vehicle = params.get('initial_service_payload_kg', {}) or {}
        depot_nodes = [str(item) for item in (params.get('service_payload_depot_nodes', []) or [])]
        depot_inventory = params.get('depot_service_payload_inventory_kg', {}) or {}

        for v in m.V_serv:
            initial = float(initial_by_vehicle.get(v, 0.0))
            capacity = float(capacity_by_vehicle.get(v, initial))
            m.payload_initial[v] = constraint(m.payload_onboard[v, t0] == initial)
            for t in times:
                m.payload_capacity[v, t] = constraint(m.payload_onboard[v, t] <= capacity)

        for s in m.S:
            demand = float((service_demands.get(s) or {}).get('delivered_propellant_kg', 0.0))
            for v, tau in product(m.V_serv, m.Ws_map.get(s, [])):
                h_var = m.h.get((s, v, tau), 0)
                m.payload_delivery_link[s, v, tau] = constraint(
                    m.payload_delivered[s, v, tau] == demand * h_var
                )

        refill_on_departure_only = (
            str(params.get('service_payload_refill_mode', 'none')) == 'instantaneous_refill_at_depot_departure'
        )
        depot_gate_arcs = [
            a for a in m.A_idx
            if str(m.arc_dep[a]) in set(depot_nodes)
            and (not refill_on_departure_only or str(m.arc_dep[a]) != str(m.arc_arr[a]))
        ]
        for v, t in product(m.V_serv, times):
            if depot_gate_arcs:
                presence_at_depot = sum(m.y_plus.get((v, a, t), 0) for a in depot_gate_arcs)
            else:
                presence_at_depot = 0
            capacity = float(capacity_by_vehicle.get(v, 0.0))
            m.payload_load_gate[v, t] = constraint(m.payload_load_at_depot[v, t] <= capacity * presence_at_depot)

        for idx in range(len(times) - 1):
            t = times[idx]
            t_next = times[idx + 1]
            for v in m.V_serv:
                delivered = sum(
                    m.payload_delivered.get((s, v, tau), 0)
                    for s in m.S
                    for tau in m.Ws_map.get(s, [])
                    if int(tau) + int(duration_s.get(s, 1)) == int(t_next)
                )
                m.payload_vehicle_balance[v, t] = constraint(
                    m.payload_onboard[v, t_next]
                    == m.payload_onboard[v, t] + m.payload_load_at_depot[v, t] - delivered
                )

        for depot in depot_nodes:
            if (depot, t0) not in m.depot_payload_inventory:
                continue
            m.payload_depot_initial[depot] = constraint(
                m.depot_payload_inventory[depot, t0] == float(depot_inventory.get(depot, 0.0))
            )
            for idx in range(len(times) - 1):
                t = times[idx]
                t_next = times[idx + 1]
                loads = sum(m.payload_load_at_depot[v, t] for v in m.V_serv)
                m.payload_depot_balance[depot, t] = constraint(
                    m.depot_payload_inventory[depot, t_next]
                    == m.depot_payload_inventory[depot, t] - loads
                )

        for node in m.N_c:
            m.payload_customer_initial[node] = constraint(m.customer_received_payload[node, t0] == 0.0)
            for idx in range(len(times) - 1):
                t = times[idx]
                t_next = times[idx + 1]
                deliveries = sum(
                    m.payload_delivered.get((s, v, tau), 0)
                    for s in m.S
                    for v in m.V_serv
                    for tau in m.Ws_map.get(s, [])
                    if str(service_node.get(s)) == str(node)
                    and int(tau) + int(duration_s.get(s, 1)) == int(t_next)
                )
                m.payload_customer_balance[node, t] = constraint(
                    m.customer_received_payload[node, t_next]
                    == m.customer_received_payload[node, t] + deliveries
                )

    # ------------------------------------------------------------------
    # Rev3 helper utilities
    # ------------------------------------------------------------------

    def _sum_h(
        self,
        m: block,
        services: Iterable[str],
        vehicles: Iterable[str],
        times: Iterable,
        node: str | None = None,
    ) -> tuple:
        times = list(times)
        expr = 0
        count = 0
        service_nodes = getattr(m, 'service_to_nodes', {})
        for s in services:
            if node is not None:
                nodes = service_nodes.get(s)
                if nodes:
                    if node not in nodes:
                        continue
                elif s not in m.S_at_node.get(node, []):
                    continue
            for v in vehicles:
                for t in times:
                    var = m.h.get((s, v, t))
                    if var is None:
                        continue
                    expr = expr + var
                    count += 1
        return expr, count

    def _sum_b(
        self,
        m: block,
        services: Iterable[str],
        vehicles: Iterable[str],
        times: Iterable,
        node: str | None = None,
    ) -> tuple:
        times = list(times)
        expr = 0
        count = 0
        for s in services:
            if node is not None and s not in m.S_at_node.get(node, []):
                continue
            for v in vehicles:
                for t in times:
                    var = m.b.get((s, v, t))
                    if var is None:
                        continue
                    expr = expr + var
                    count += 1
        return expr, count

    def _service_times(self, m: block, service: str, node: str | None = None) -> List:
        if node is not None:
            node_windows = getattr(m, 'W_is', {}).get(node, {})
            if service in node_windows:
                return sorted(node_windows[service])
        return sorted(getattr(m, 'Ws_map', {}).get(service, []))

    # ------------------------------------------------------------------
    # Rev3 constraint groups
    # ------------------------------------------------------------------

    def _set_launch_and_return_constraints(self, m: block, params: Dict[str, Any]) -> None:
        launch_names = params.get('launch_services', ['Launch'])
        return_names = params.get('return_services', ['Return'])

        launchers = [v for v in m.V_serv if v in set(getattr(m, 'V_launch', []))]
        if not launchers:
            return

        T_sorted = sorted(m.T)

        m.launch_balance_lower = constraint_dict()
        m.launch_balance_upper = constraint_dict()
        m.launch_prefix = constraint_dict()
        m.earth_launch_limit = constraint_dict()

        for v in launchers:
            launch_expr, launch_count = self._sum_h(m, launch_names, [v], T_sorted)
            return_expr, return_count = self._sum_h(m, return_names, [v], T_sorted)
            if not launch_count and not return_count:
                continue
            diff_expr = launch_expr - return_expr
            m.launch_balance_lower[v] = constraint(diff_expr >= 0)
            m.launch_balance_upper[v] = constraint(diff_expr <= 1)

            if not T_sorted:
                continue
            for tau in T_sorted:
                prefix_times = [t for t in T_sorted if t <= tau]
                pre_launch, pre_launch_count = self._sum_h(m, launch_names, [v], prefix_times)
                pre_return, pre_return_count = self._sum_h(m, return_names, [v], prefix_times)
                if not pre_launch_count and not pre_return_count:
                    continue
                m.launch_prefix[v, tau] = constraint(pre_launch >= pre_return)

        for i in getattr(m, 'N_e', []):
            services = m.S_at_node.get(i, [])
            if not services:
                continue
            for t in T_sorted:
                expr, count = self._sum_b(m, services, launchers, [t], node=i)
                if not count:
                    continue
                m.earth_launch_limit[i, t] = constraint(expr <= 1)

    def _set_parking_node_constraints(self, m: block, params: Dict[str, Any]) -> None:
        if not getattr(m, 'N_p', []):
            return

        T_sorted = sorted(m.T)
        launchers = [v for v in m.V_serv if v in set(getattr(m, 'V_launch', []))]
        instruments = [v for v in m.V_serv if v in set(getattr(m, 'V_inst', []))]
        servicers = list(m.V_serv)

        alpha_param = params.get('alpha', {}) or params.get('alpha_node', {})

        m.parking_vehicle_limit = constraint_dict()
        m.parking_capacity = constraint_dict()
        m.parking_service_sync = constraint_dict()

        for i in getattr(m, 'N_p', []):
            services = m.S_at_node.get(i, [])
            if not services:
                continue
            for t in T_sorted:
                for label, vehicles in (
                    ('launch', launchers),
                    ('instrument', instruments),
                    ('servicer', servicers),
                ):
                    expr, count = self._sum_b(m, services, vehicles, [t], node=i)
                    if not count:
                        continue
                    m.parking_vehicle_limit[i, t, label] = constraint(expr <= 1)

                combined_expr, combined_count = self._sum_b(m, services, servicers, [t], node=i)
                if combined_count:
                    rhs = 2.0 + float(alpha_param.get(i, 0.0))
                    m.parking_capacity[i, t] = constraint(combined_expr <= rhs)

                sync_specs = [
                    ('Install', launchers, instruments),
                    ('Refilling', launchers, instruments),
                    ('Install', launchers, servicers),
                    ('Refueling', servicers, instruments),
                ]
                for service, group_a, group_b in sync_specs:
                    expr_a, count_a = self._sum_h(m, [service], group_a, [t], node=i)
                    expr_b, count_b = self._sum_h(m, [service], group_b, [t], node=i)
                    if not count_a and not count_b:
                        continue
                    m.parking_service_sync[i, t, service] = constraint(expr_a == expr_b)

    def _set_instrument_constraints(self, m: block, params: Dict[str, Any]) -> None:
        instruments = [v for v in m.V_serv if v in set(getattr(m, 'V_inst', []))]
        if not instruments:
            return

        big_m = float(params.get('bigM', params.get('M', 1e6)))
        T_sorted = sorted(m.T)
        parking_nodes = getattr(m, 'N_p', [])

        m.instrument_install_limit = constraint_dict()
        m.instrument_keeping_bigM = constraint_dict()
        m.instrument_balance_lower = constraint_dict()
        m.instrument_balance_upper = constraint_dict()
        m.instrument_keeping_precede_deorbit = constraint_dict()
        m.instrument_keeping_precede_refill = constraint_dict()
        m.instrument_deorbit_limit = constraint_dict()

        for v in instruments:
            install_expr, install_count = self._sum_h(m, ['Install'], [v], T_sorted)
            if install_count:
                m.instrument_install_limit[v] = constraint(install_expr <= 1)

            keeping_expr, keeping_count = self._sum_h(m, ['Keeping'], [v], T_sorted)
            if keeping_count:
                m.instrument_keeping_bigM[v] = constraint(keeping_expr <= big_m * install_expr)

            refilling_expr, refilling_count = self._sum_h(m, ['Refilling'], [v], T_sorted)
            refueling_expr, refueling_count = self._sum_h(m, ['Refueling'], [v], T_sorted)
            if keeping_count or refilling_count or refueling_count:
                balance_expr = keeping_expr - refilling_expr - refueling_expr
                m.instrument_balance_lower[v] = constraint(balance_expr >= 0)
                if install_count:
                    m.instrument_balance_upper[v] = constraint(balance_expr <= install_expr)

            deorbit_expr, deorbit_count = self._sum_h(m, ['Deorbit'], [v], T_sorted)
            if deorbit_count and install_count:
                m.instrument_deorbit_limit[v] = constraint(deorbit_expr <= install_expr)

            for i in parking_nodes:
                keeping_times = self._service_times(m, 'Keeping', i)
                if not keeping_times:
                    continue
                for tau in keeping_times:
                    prefix = [t for t in keeping_times if t <= tau]
                    keep_prefix, keep_count = self._sum_h(m, ['Keeping'], [v], prefix, node=i)
                    if not keep_count:
                        continue

                    deorbit_prefix, deorbit_count_prefix = self._sum_h(
                        m, ['Deorbit'], [v], prefix, node=i
                    )
                    if deorbit_count_prefix:
                        m.instrument_keeping_precede_deorbit[v, i, tau] = constraint(
                            keep_prefix >= deorbit_prefix
                        )

                    refill_prefix_expr, refill_prefix_count = self._sum_h(
                        m, ['Refueling', 'Refilling'], [v], prefix, node=i
                    )
                    if refill_prefix_count:
                        m.instrument_keeping_precede_refill[v, i, tau] = constraint(
                            keep_prefix >= refill_prefix_expr
                        )

    def _set_customer_node_constraints(self, m: block, params: Dict[str, Any]) -> None:
        if not getattr(m, 'N_c', []):
            return

        servicers = list(m.V_serv)
        T_sorted = sorted(m.T)
        big_m = float(params.get('bigM_customer', params.get('M', params.get('bigM', 1e6))))

        m.customer_deploy_limit = constraint_dict()
        m.customer_commission_limit = constraint_dict()
        m.customer_commission_precede_decom = constraint_dict()
        m.customer_commission_precede_service = constraint_dict()

        for i in getattr(m, 'N_c', []):
            deploy_expr, deploy_count = self._sum_h(m, ['Deploy'], servicers, T_sorted, node=i)
            if deploy_count:
                m.customer_deploy_limit[i] = constraint(deploy_expr <= 1)

            commission_expr, commission_count = self._sum_h(m, ['Commission'], servicers, T_sorted, node=i)
            if commission_count:
                if deploy_count:
                    m.customer_commission_limit[i] = constraint(commission_expr <= big_m * deploy_expr)

                decom_times = self._service_times(m, 'Decommission', i)
                if decom_times:
                    for tau in decom_times:
                        prefix = [t for t in T_sorted if t <= tau]
                        comm_prefix, comm_count_prefix = self._sum_h(
                            m, ['Commission'], servicers, prefix, node=i
                        )
                        decom_prefix, decom_count_prefix = self._sum_h(
                            m, ['Decommission'], servicers, prefix, node=i
                        )
                        if comm_count_prefix or decom_count_prefix:
                            m.customer_commission_precede_decom[i, tau] = constraint(
                                comm_prefix >= decom_prefix
                            )

                service_times = self._service_times(m, 'Service', i)
                if service_times:
                    for tau in service_times:
                        prefix = [t for t in T_sorted if t <= tau]
                        comm_prefix, comm_count_prefix = self._sum_h(
                            m, ['Commission'], servicers, prefix, node=i
                        )
                        service_prefix, service_count_prefix = self._sum_h(
                            m, ['Service'], servicers, prefix, node=i
                        )
                        if comm_count_prefix or service_count_prefix:
                            m.customer_commission_precede_service[i, tau] = constraint(
                                comm_prefix >= service_prefix
                            )
