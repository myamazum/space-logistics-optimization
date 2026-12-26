
#!/usr/bin/env python3
# Standalone visualization for OOS results (Fig. 4.10-4.12 style).
#
# Usage examples:
#   python oos_visualize.py --dataset_py dataset_usecase0.py --binary_csv binary_solution.csv --outdir ./
#   python oos_visualize.py --dataset_py dataset_usecase0.py --outdir ./  # fallback schedule (no solution CSV)
#
# This expects a dataset python file exporting: dataset() -> dict with keys:
#   data['sets'] : {'N','A','T','V','S','Q'(opt)}
#   data['params']: includes 'S_at_node','Ws','beta','tau_s','r_s','c_delay_s','Delta','q_cost'

import argparse
import importlib.util
import json
import os
from typing import Any, Dict, List, Tuple, Set, Iterable

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, Rectangle

def load_dataset_from_py(path: str) -> Dict[str, Any]:
    spec = importlib.util.spec_from_file_location("dataset_mod", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load dataset module from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not hasattr(mod, "dataset"):
        raise AttributeError(f"{path} must define dataset() -> dict")
    return mod.dataset()

def parse_solution_csv(path: str, threshold: float = 1e-6) -> List[Tuple[str, tuple, float]]:
    import csv, ast
    out = []
    with open(path, "r", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        for row in reader:
            try:
                var_name, idx_str, val = row[0], row[1], float(row[2])
            except Exception:
                continue
            if val and val > threshold:
                try:
                    idx = ast.literal_eval(idx_str)
                except Exception:
                    idx = idx_str
                out.append((var_name, idx, val))
    return out

def infer_starts_from_solution(solution_bin, beta, S, V, T) -> List[Tuple[str,str,int,int]]:
    """Returns list of (service, vehicle, tau, duration_steps)."""
    starts = []
    # Prefer exact service-start var: h[s,v,tau]
    has_h = any(name == "h" for (name, idx, _) in solution_bin)
    if has_h:
        for (name, idx, val) in solution_bin:
            if name != "h":
                continue
            if not (isinstance(idx, tuple) and len(idx) == 3):
                continue
            sname, vname, tau = idx[0], idx[1], int(idx[2])
            # duration from beta
            dur = 0
            t = tau
            while beta.get((sname, tau, t), 0) == 1:
                dur += 1
                t += 1
            if dur == 0:
                dur = 1
            starts.append((sname, vname, tau, dur))
        return starts
    # Fallback: reconstruct from b[s,v,t] rising edge
    # Accept a few common names
    b_names = {"b","b_sv_t","active","on_service","service_active"}
    b_active: Set[Tuple[Any,Any,int]] = set()
    for (name, idx, val) in solution_bin:
        if name not in b_names:
            continue
        if isinstance(idx, tuple) and len(idx) == 3:
            sname, vname, t = idx[0], idx[1], int(idx[2])
            b_active.add((sname, vname, t))
    if not b_active:
        return starts  # empty
    for sname in S:
        for vname in V:
            prev = 0
            for t in T:
                cur = 1 if (sname, vname, t) in b_active else 0
                if cur == 1 and prev == 0:
                    tau = t
                    # contiguous duration
                    dur = 0
                    tt = tau
                    while (sname, vname, tt) in b_active:
                        dur += 1
                        tt += 1
                    starts.append((sname, vname, tau, dur))
                prev = cur
    return starts

def synthesize_starts_if_needed(starts, S, V, T, Ws, beta, tau_s):
    """If no starts are found, build a plausible earliest-start schedule."""
    if starts:
        return starts
    v_iter = iter(V)
    for sname in S:
        vname = next(v_iter, V[0])
        win = Ws.get(sname, [])
        tau = min(win) if win else int(tau_s.get(sname, 0))
        dur = 0
        t = tau
        while beta.get((sname, tau, t), 0) == 1:
            dur += 1
            t += 1
        if dur == 0:
            # heuristic default: try to guess from name
            if "Inspect" in sname:
                dur = 5
            elif "Refuel" in sname:
                dur = 15
            else:
                dur = 5
        starts.append((sname, vname, tau, dur))
    return starts

def infer_selected_arcs(solution_bin, A, V, T, Q):
    """Extract arcs ((i,j), [v], [t], [q]) selected from solution."""
    selected = []
    for (name, idx, val) in solution_bin:
        if isinstance(idx, tuple) and len(idx) >= 1 and isinstance(idx[0], tuple) and len(idx[0]) == 2:
            arc = idx[0]
            if arc not in A:
                continue
            i, j = arc
            vname = None; t=None; qname=None
            for obj in idx[1:]:
                if obj in V and vname is None: vname = obj
                elif obj in T and t is None: t = int(obj)
                elif obj in Q and qname is None: qname = obj
            selected.append((i,j,vname,t,qname))
    return selected

def synthesize_trips_if_needed(selected_arcs, starts, N, A, Q, service_node, T):
    if selected_arcs:
        return selected_arcs
    # Add minimal DEPOT<->service trips around each start
    if "DEPOT" not in N:
        return selected_arcs
    q0 = Q[0] if Q else None
    for (sname, vname, tau, dur) in starts:
        node = service_node.get(sname, None)
        if node:
            # depart at tau-1, return at tau+dur
            t_out = max(min(T), tau-1)
            t_back = min(max(T), tau+dur)
            if ("DEPOT", node) in A:
                selected_arcs.append(("DEPOT", node, vname, t_out, q0))
            if (node, "DEPOT") in A:
                selected_arcs.append((node, "DEPOT", vname, t_back, q0))
    return selected_arcs


def _decode_index(idx: Any, nodes: Set[Any], vehicles: Set[Any], times: Set[int], qset: Set[Any]):
    arc = None; vname = None; t_idx = None; qname = None
    seq = idx if isinstance(idx, tuple) else (idx,)
    for obj in seq:
        if arc is None and isinstance(obj, tuple) and len(obj) == 2 and obj[0] in nodes and obj[1] in nodes:
            arc = (obj[0], obj[1])
            continue
        if vname is None and obj in vehicles:
            vname = obj
            continue
        if t_idx is None:
            try:
                val = int(obj)
                if val in times:
                    t_idx = val
                    continue
            except Exception:
                pass
        if qname is None and obj in qset:
            qname = obj
            continue
    if arc is None and len(seq) >= 2:
        for i in range(len(seq) - 1):
            a, b = seq[i], seq[i + 1]
            if a in nodes and b in nodes:
                arc = (a, b)
                break
    return arc, vname, t_idx, qname


def compute_infrastructure_series(solution_bin: Iterable[Tuple[str, tuple, float]], data: Dict[str, Any], use_fallback: bool = False):
    sets = data["sets"]; params = data["params"]
    N = sets["N"]; A = sets["A"]; T = sets["T"]; V = sets["V"]; S = sets["S"]; Q = sets.get("Q", [])
    N_set = set(N); A_set = set(tuple(a) for a in A); V_set = set(V); T_set = set(int(t) for t in T); Q_set = set(Q)
    T_sorted = sorted(int(t) for t in T)
    beta = params.get("beta", {}); Ws = params.get("Ws", {}); tau_s = params.get("tau_s", {})
    r_s = params.get("r_s", {}); c_delay_s = params.get("c_delay_s", {})
    Delta = params.get("Delta", {}); c_serv_v = params.get("c_serv_v", {}); q_cost = params.get("q_cost", {})

    starts = infer_starts_from_solution(solution_bin, beta, S, V, T)
    if use_fallback:
        starts = synthesize_starts_if_needed(starts, S, V, T, Ws, beta, tau_s)

    step_values: Dict[int, float] = {t: 0.0 for t in T_sorted}
    for (sname, _, tau, _) in starts:
        tau_int = int(tau)
        rev = float(r_s.get(sname, 0.0))
        delay_steps = max(0, tau_int - int(tau_s.get(sname, 0)))
        penalty = float(c_delay_s.get(sname, 0.0)) * delay_steps
        if tau_int in step_values:
            step_values[tau_int] += rev - penalty

    default_delta = None
    if Delta:
        default_delta = float(next(iter(Delta.values())))
    else:
        default_delta = 1.0

    for (name, idx, val) in solution_bin:
        if val is None:
            continue
        if not isinstance(idx, tuple):
            continue
        arc, v_idx, t_idx, q_idx = _decode_index(idx, N_set, V_set, T_set, Q_set)
        if t_idx is None:
            continue
        if name.startswith("y_q") and arc is not None and q_idx is not None:
            if arc in A_set and arc[0] != arc[1]:
                cost = float(q_cost.get((arc, q_idx), 0.0)) * float(val)
                step_values[t_idx] -= cost
        elif name.startswith("y_plus") and arc is not None and v_idx is not None:
            delta = float(Delta.get((arc, t_idx), default_delta))
            cost = float(c_serv_v.get(v_idx, 0.0)) * delta * float(val)
            step_values[t_idx] -= cost

    step_days = default_delta
    # Convert to cumulative infrastructure value in millions? keep as raw dollars
    cumulative = []
    total = 0.0
    for t in T_sorted:
        total += step_values.get(t, 0.0)
        years = (t * step_days) / 365.0 if step_days else float(t)
        cumulative.append((years, total))
    return cumulative


def plot_fig_4_13_like(series_list: List[Tuple[str, List[Tuple[float, float]]]], outpath: str):
    if not series_list:
        return
    plt.figure(figsize=(10, 6))
    for label, series in series_list:
        xs = [x for (x, _) in series]
        ys = [y for (_, y) in series]
        style = label.lower()
        marker = 'o'; color = None
        if 'versatile' in style:
            color = 'black'
        elif 'special' in style:
            color = 'red'
        plt.plot(xs, ys, marker=marker, linestyle='-', color=color, label=label,
                 markerfacecolor=color, markeredgecolor=color)
    plt.xlabel("Time [years]")
    plt.ylabel("Infrastructure Value [$]")
    plt.title("Fig. 4.13-like: Infrastructure Value Trajectories")
    plt.legend()
    plt.grid(True, linestyle='--', alpha=0.3)
    plt.savefig(outpath, bbox_inches="tight", dpi=180)
    plt.close()

def layout_circle(N):
    import math
    pos = {}
    m = len(N)
    if m == 0:
        return pos
    step = 2*math.pi/m
    R = 1.0
    for k, node in enumerate(N):
        ang = k*step
        pos[node] = (R*math.cos(ang), R*math.sin(ang))
    return pos

def plot_fig_4_10_like(N, A, pos, selected_arcs, outpath):
    plt.figure(figsize=(6,6))
    for node, (x,y) in pos.items():
        plt.scatter([x],[y])
        plt.text(x, y, node, ha='center', va='center', fontsize=9)
    # draw unique pairs
    seen = set()
    ax = plt.gca()
    for (i,j,_,_,_) in selected_arcs:
        if (i,j) in seen:
            continue
        seen.add((i,j))
        x1,y1 = pos[i]; x2,y2 = pos[j]
        if (x1,y1) != (x2,y2):
            arr = FancyArrowPatch((x1,y1),(x2,y2), arrowstyle='->', mutation_scale=10, linewidth=1.0)
            ax.add_patch(arr)
    plt.title("Fig. 4.10-like: Network with Selected Arcs")
    plt.axis('off')
    plt.savefig(outpath, bbox_inches="tight", dpi=180)
    plt.close()

def plot_fig_4_11_like(V, starts, service_node, T, outpath):
    plt.figure(figsize=(10, 4 + 0.3*len(V)))
    veh_to_y = {v:i for i,v in enumerate(V)}
    for (sname, vname, tau, dur) in starts:
        y = veh_to_y.get(vname, 0)
        rect = Rectangle((tau, y-0.4), dur, 0.8, fill=True, alpha=0.5)
        plt.gca().add_patch(rect)
        label = f"{sname} ({service_node.get(sname, '?')})"
        plt.text(tau + dur/2.0, y, label, ha='center', va='center', fontsize=8)
    plt.yticks(list(veh_to_y.values()), list(veh_to_y.keys()))
    plt.xlabel("Time step (Δt = 2 days)")
    plt.ylabel("Vehicle")
    plt.title("Fig. 4.11-like: Service Gantt by Vehicle")
    plt.xlim(min(T), max(T)+1)
    plt.ylim(-1, len(V))
    plt.savefig(outpath, bbox_inches="tight", dpi=180)
    plt.close()

def plot_fig_4_12_like(N, V, starts, selected_arcs, service_node, T, outpath):
    # Build occupancy map vehicle->time->node
    veh_time_node = {v:{} for v in V}
    for (sname, vname, tau, dur) in starts:
        node = service_node.get(sname, None)
        if node:
            for t in range(tau, tau+dur):
                if t in T:
                    veh_time_node[vname][t] = node
    for (i,j,vname,t,qname) in selected_arcs:
        if vname is None or t is None:
            continue
        if t in T:
            veh_time_node[vname].setdefault(t, i)
        if (t+1) in T:
            veh_time_node[vname].setdefault(t+1, j)

    node_to_y = {n:i for i,n in enumerate(N)}
    plt.figure(figsize=(10, 4 + 0.2*len(N)))
    for vname, tn in veh_time_node.items():
        xs, ys = [], []
        for t in sorted(tn.keys()):
            xs.append(t)
            ys.append(node_to_y.get(tn[t], -1))
        if xs:
            plt.plot(xs, ys, marker='o', linestyle='-')
    plt.yticks(list(node_to_y.values()), list(node_to_y.keys()))
    plt.xlabel("Time step (Δt = 2 days)")
    plt.ylabel("Node")
    plt.title("Fig. 4.12-like: Vehicle Node Occupancy over Time")
    plt.xlim(min(T), max(T)+1)
    plt.ylim(-1, len(N))
    plt.savefig(outpath, bbox_inches="tight", dpi=180)
    plt.close()

def main():
    ap = argparse.ArgumentParser(description="Make Fig. 4.10-4.12-like plots from OOS dataset and optional solution.")
    ap.add_argument("--dataset_py", required=True, help="Path to dataset python file exporting dataset()")
    ap.add_argument("--binary_csv", default=None, help="Path to solution CSV (var_name,index,value). Optional.")
    ap.add_argument("--arch_csv", action="append", default=[],
                    help="Additional architecture results in the form label:path for Fig.4.13-like plot. Repeatable.")
    ap.add_argument("--outdir", default=".", help="Output directory")
    ap.add_argument("--prefix", default="", help="Filename prefix for figures")
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    data = load_dataset_from_py(args.dataset_py)

    sets = data["sets"]; params = data["params"]
    N = sets["N"]; A = sets["A"]; T = sets["T"]; V = sets["V"]; S = sets["S"]; Q = sets.get("Q", [])
    S_at_node = params["S_at_node"]; Ws = params["Ws"]; beta = params["beta"]; tau_s = params["tau_s"]

    # service -> node mapping
    service_node = {}
    for node, services in S_at_node.items():
        for sname in services:
            service_node[sname] = node

    solution_bin = []
    if args.binary_csv and os.path.exists(args.binary_csv):
        solution_bin = parse_solution_csv(args.binary_csv)

    starts = infer_starts_from_solution(solution_bin, beta, S, V, T)
    starts = synthesize_starts_if_needed(starts, S, V, T, Ws, beta, tau_s)
    selected_arcs = infer_selected_arcs(solution_bin, A, V, T, Q)
    selected_arcs = synthesize_trips_if_needed(selected_arcs, starts, N, A, Q, service_node, T)

    pos = layout_circle(N)

    p10 = os.path.join(args.outdir, f"{args.prefix}fig_4_10_like.png")
    p11 = os.path.join(args.outdir, f"{args.prefix}fig_4_11_like.png")
    p12 = os.path.join(args.outdir, f"{args.prefix}fig_4_12_like.png")

    plot_fig_4_10_like(N, A, pos, selected_arcs, p10)
    plot_fig_4_11_like(V, starts, service_node, T, p11)
    plot_fig_4_12_like(N, V, starts, selected_arcs, service_node, T, p12)

    outputs = [p10, p11, p12]

    # Optional Fig.4.13-like comparison
    series_list = []
    arch_entries = list(args.arch_csv)
    if args.binary_csv and not arch_entries:
        arch_entries.append(f"Run:{args.binary_csv}")
    for entry in arch_entries:
        if ':' not in entry:
            continue
        label, path = entry.split(':', 1)
        if not os.path.exists(path):
            continue
        arch_solution = parse_solution_csv(path)
        series = compute_infrastructure_series(arch_solution, data)
        if series:
            series_list.append((label, series))
    if series_list:
        p13 = os.path.join(args.outdir, f"{args.prefix}fig_4_13_like.png")
        plot_fig_4_13_like(series_list, p13)
        outputs.append(p13)

    print(json.dumps({
        "outputs": outputs,
        "notes": "If binary_csv was not provided or did not include arc/active variables, a plausible fallback schedule and trips were synthesized."
    }, indent=2))

if __name__ == "__main__":
    main()
