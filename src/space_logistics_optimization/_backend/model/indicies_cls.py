from __future__ import annotations
from typing import TYPE_CHECKING, Dict, Iterable, List, Sequence
from pyomo.kernel import block

if TYPE_CHECKING:
    from ..gmcnf_oos import OptModelBuilder


class Indices:
    """Populate the kernel block with rev3 index structures and helpers."""

    def __init__(self, builder: OptModelBuilder) -> None:
        self.builder = builder

    def set_indices(self, m: block) -> block:
        sets = self.builder.input_data.get('sets', {})
        params = self.builder.input_data.get('params', {})

        # --- Primary sets ---
        m.V = list(sets.get('V', []))
        m.N = list(sets.get('N', []))
        m.T = list(sets.get('T', []))
        m.S = list(sets.get('S', []))
        m.K_C = list(sets.get('K_C', []))
        m.K_I = list(sets.get('K_I', []))

        # Vehicle subsets (rev3 terminology: launchers, instruments, servicers)
        m.V_serv = list(sets.get('V_serv', sets.get('V_srv', [])))
        if not m.V_serv:
            m.V_serv = list(m.V)

        m.V_inst = list(sets.get('V_inst', sets.get('V_depot', [])))
        m.V_launch = list(sets.get('V_launch', sets.get('V_lnch', [])))
        m.V_depot = list(sets.get('V_depot', [])) or list(m.V_inst)
        if not m.V_inst:
            m.V_inst = list(m.V_depot)

        # Node subsets
        m.N_c = list(sets.get('N_c', sets.get('N_C', [])))
        m.N_p = list(sets.get('N_p', sets.get('N_P', [])))
        m.N_e = list(sets.get('N_e', sets.get('N_E', [])))

        m.K_tools = list(sets.get('K_tools', []))

        # --- Arc representation (arc-centric) ---
        arc_tuples = [tuple(a) for a in sets.get('A', [])]
        m.A = arc_tuples
        m.A_idx = list(range(len(arc_tuples)))
        m.arc_map = dict(enumerate(arc_tuples))  # arc_idx -> (i, j)
        m.arc_dep = {idx: arc_tuples[idx][0] for idx in m.A_idx}
        m.arc_arr = {idx: arc_tuples[idx][1] for idx in m.A_idx}

        # Node-to-arc helpers
        m.OutArcs = {i: [a for a, (i_dep, _) in m.arc_map.items() if i_dep == i] for i in m.N}
        m.InArcs = {i: [a for a, (_, j_arr) in m.arc_map.items() if j_arr == i] for i in m.N}
        m.SelfArcs = [a for a, (i_dep, j_arr) in m.arc_map.items() if i_dep == j_arr]

        # --- Arc subsets used in rev3 costing ---
        node_sets = {
            'E': set(m.N_e),
            'P': set(m.N_p),
            'C': set(m.N_c),
        }

        def _subset(predicate) -> List[int]:
            return [a for a, (i_dep, j_arr) in m.arc_map.items() if predicate(i_dep, j_arr)]

        m.A_ep_idx = _subset(lambda i, j: i in node_sets['E'] and j in node_sets['P'])
        m.A_pe_idx = _subset(lambda i, j: i in node_sets['P'] and j in node_sets['E'])
        m.A_pp_idx = _subset(lambda i, j: i in node_sets['P'] and j in node_sets['P'] and i != j)
        m.A_pc_idx = _subset(lambda i, j: i in node_sets['P'] and j in node_sets['C'])
        m.A_cp_idx = _subset(lambda i, j: i in node_sets['C'] and j in node_sets['P'])
        m.A_cc_idx = _subset(lambda i, j: i in node_sets['C'] and j in node_sets['C'] and i != j)
        m.A_p_idx = _subset(lambda i, j: i == j and i in node_sets['P'])
        m.A_c_idx = _subset(lambda i, j: i == j and i in node_sets['C'])

        m.A_hold_idx = sorted(m.A_p_idx + m.A_c_idx)
        m.A_gen_idx = sorted(m.A_ep_idx + m.A_pe_idx)
        m.A_trans_idx = sorted(m.A_pp_idx + m.A_pc_idx + m.A_cp_idx + m.A_cc_idx)

        # --- Service membership and windows ---
        m.S_at_node = self._normalize_services(sets, params)
        m.service_to_nodes = self._invert_service_map(m.S_at_node)

        m.W_is, m.Ws_map = self._normalize_windows(params, m.S_at_node, m.service_to_nodes)
        m.beta_map = params.get('beta', {})

        # Trajectory sets: Q_v or Q_{va}
        m.Q = list(sets.get('Q', []))
        m.Q_by_v = {v: list(qs) for v, qs in sets.get('Q_v', {}).items()}
        # Accept either direct mapping on sets or params for Q_{va}
        q_map = sets.get('Q_by_va', {}) or params.get('Q_by_va', {})
        m.Q_by_va = {
            (v, self._arc_tuple(a)): list(qs) for (v, a), qs in q_map.items()
        }

        return m

    @staticmethod
    def _normalize_services(sets: Dict, params: Dict) -> Dict:
        """Return node -> list of services, preferring explicit set data."""
        raw = sets.get('S_at_node') or params.get('S_at_node') or {}
        normalized = {}
        for node, services in raw.items():
            if services is None:
                normalized[node] = []
                continue
            if isinstance(services, dict):
                normalized[node] = list(services)
            else:
                normalized[node] = list(services)
        return normalized

    @staticmethod
    def _invert_service_map(service_map: Dict[str, Sequence[str]]) -> Dict[str, List[str]]:
        inv: Dict[str, List[str]] = {}
        for node, services in service_map.items():
            for s in services:
                inv.setdefault(s, []).append(node)
        return inv

    def _normalize_windows(
        self,
        params: Dict,
        S_at_node: Dict[str, Sequence[str]],
        service_to_nodes: Dict[str, List[str]],
    ) -> (Dict[str, Dict[str, List[int]]], Dict[str, List[int]]):
        raw = params.get('W_is') or params.get('Ws') or {}
        windows_by_node: Dict[str, Dict[str, List[int]]] = {}
        windows_by_service: Dict[str, List[int]] = {}

        if not raw:
            return windows_by_node, windows_by_service

        sample_val = next(iter(raw.values())) if raw else {}
        if isinstance(sample_val, dict):
            for node, service_dict in raw.items():
                node_windows: Dict[str, List[int]] = {}
                for service, tau_list in service_dict.items():
                    tau_seq = self._as_list(tau_list)
                    node_windows[service] = tau_seq
                    windows_by_service[service] = tau_seq
                if node_windows:
                    windows_by_node[node] = node_windows
        else:
            for service, tau_list in raw.items():
                tau_seq = self._as_list(tau_list)
                windows_by_service[service] = tau_seq
                for node in service_to_nodes.get(service, []):
                    node_windows = windows_by_node.setdefault(node, {})
                    node_windows[service] = tau_seq

        if not windows_by_node:
            # Ensure nodes listed in S_at_node exist even if windows missing.
            for node in S_at_node:
                windows_by_node.setdefault(node, {})

        return windows_by_node, windows_by_service

    @staticmethod
    def _as_list(seq: Iterable) -> List:
        if seq is None:
            return []
        if isinstance(seq, (list, tuple, range)):
            return list(seq)
        return list(seq)

    def _arc_tuple(self, arc_id) -> tuple:
        if isinstance(arc_id, int) and hasattr(self, 'builder'):
            # arc id already integer; rely on arc_map after set_indices finishes
            try:
                arc = self.builder.input_data['sets']['A'][arc_id]
                return tuple(arc) if not isinstance(arc, tuple) else arc
            except Exception:
                pass
        if isinstance(arc_id, (list, tuple)):
            return tuple(arc_id)
        raise ValueError(f"Unsupported arc identifier: {arc_id}")
