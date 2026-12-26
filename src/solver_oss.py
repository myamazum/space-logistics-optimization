
import json
import math
import os
import sys
from pyomo.environ import ConcreteModel, SolverFactory, Objective, Var, value, Binary, Boolean

def load_module_from_path(name: str, path: str):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load module {name} from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def _as_tuple(k):
    return k if isinstance(k, tuple) else (k,)

def _iter_items(comp):
    try:
        return list(comp.items())
    except Exception:
        try:
            return [(None, comp)]
        except Exception:
            return []

def _sorted_finite_set(S):
    try:
        return sorted(list(S))
    except Exception:
        try:
            return sorted([x for x in S])
        except Exception:
            return []

def _get_sets(model):
    sets = {}
    for n, c in model.component_map().items():
        if hasattr(c, "isfinite") and hasattr(c, "dimen"):
            sets[n] = c
    return sets


def _resolve_project_paths():
    here = os.path.abspath(os.path.dirname(__file__))
    project_root = os.path.abspath(os.path.join(here, ".."))
    data_dir = os.path.join(project_root, "data")
    for path in [project_root, data_dir]:
        if path not in sys.path:
            sys.path.append(path)
    return project_root, data_dir


PROJECT_ROOT, DATA_DIR = _resolve_project_paths()

def _pick_arc_var(model, prefer_names=None):
    candidates = prefer_names or ["y_move", "y", "x", "x_arc", "x_vatq"]
    for nm in candidates:
        if hasattr(model, nm):
            comp = getattr(model, nm)
            if isinstance(comp, Var):
                return comp, nm
    # fallback: scan for any Var whose index tuple contains an (i,j) arc
    for nm, comp in model.component_map(Var, active=True).items():
        # quick sample
        items = _iter_items(comp)
        if not items:
            continue
        k0, _ = items[0]
        idx = _as_tuple(k0)
        for obj in idx:
            if isinstance(obj, tuple) and len(obj) == 2:
                return comp, nm
    return None, None


def _decode_index(idx, V_set, T_set, Q_set, A_set):
    arc = None; v_idx = None; t_idx = None; q_idx = None
    skip_next = False
    for pos, obj in enumerate(idx):
        if skip_next:
            skip_next = False
            continue
        if arc is None and isinstance(obj, tuple) and len(obj) == 2:
            arc = obj
            continue
        if arc is None and pos + 1 < len(idx):
            pair = (obj, idx[pos + 1])
            if A_set is not None and pair in A_set:
                arc = pair
                skip_next = True
                continue
        if V_set is not None and v_idx is None and obj in V_set:
            v_idx = obj
            continue
        if T_set is not None and t_idx is None and obj in T_set:
            t_idx = obj
            continue
        if Q_set is not None and q_idx is None and obj in Q_set:
            q_idx = obj
            continue
    return arc, v_idx, t_idx, q_idx


def _find_dataset_path(module_name: str):
    rel_path = os.path.join(*module_name.split('.')) + ".py"
    candidates = [
        os.getcwd(),
        PROJECT_ROOT,
        os.path.join(PROJECT_ROOT, "data"),
        os.path.dirname(__file__),
    ]
    for base in candidates:
        cand = os.path.join(os.path.abspath(base), rel_path)
        if os.path.exists(cand):
            return cand
    return None


def load_dataset_module(name: str):
    try:
        return __import__(name)
    except ModuleNotFoundError:
        path = _find_dataset_path(name)
        if path is None:
            raise
        return load_module_from_path(f"dataset_{name.replace('.', '_')}", path)

def main():
    import argparse
    ap = argparse.ArgumentParser(description="Fixed-name solver runner with objective breakdown")
    ap.add_argument("--gmcnf_path", type=str, default="gmcnf-oss.py")
    ap.add_argument("--dataset_module", type=str, default="dataset_usecase0")
    ap.add_argument("--solver", type=str, default="gurobi")
    ap.add_argument("--time_limit", type=float, default=None)
    ap.add_argument("--results_json", type=str, default="results_usecase0.json")
    ap.add_argument("--breakdown_json", type=str, default="results_breakdown.json")
    ap.add_argument("--architecture", type=str, default="versatile", choices=["versatile", "specialized"], help="Select fleet architecture for Use Case 2, 3, or 4.")
    ap.add_argument("--binary_csv", type=str, default="binary_solution.csv")
    args = ap.parse_args()

    gmcnf = load_module_from_path("gmcnf_oss", args.gmcnf_path)
    if not hasattr(gmcnf, "build_model"):
        raise AttributeError("gmcnf-oss.py must define build_model(data) -> ConcreteModel")

    ds_mod = load_dataset_module(args.dataset_module)
    if not hasattr(ds_mod, "dataset"):
        raise AttributeError(f"{args.dataset_module}.py must define dataset() -> dict")

    # Pass architecture argument only if the dataset function accepts it
    import inspect
    if 'architecture' in inspect.getfullargspec(ds_mod.dataset).args:
        data = ds_mod.dataset(architecture=args.architecture)
    else:
        data = ds_mod.dataset()

    # Build model
    model = gmcnf.build_model(data)
    assert isinstance(model, ConcreteModel)

    # Solve
    solver = SolverFactory(args.solver)
    if args.time_limit is not None:
        time_limit = float(args.time_limit)
        solver_name = args.solver.lower()
        if solver_name == "gurobi":
            solver.options["TimeLimit"] = time_limit
        elif solver_name in {"scip", "pyscipopt"}:
            solver.options["limits/time"] = time_limit
    results = solver.solve(model, tee=True)

    # Objective value
    obj_val = None
    try:
        obj = list(model.component_data_objects(Objective, active=True))[0]
        obj_val = value(obj)
    except Exception:
        pass

    # helper: safe value read for Vars (uninitialized -> 0.0)
    def _safe_value(var, default=0.0):
        try:
            v = value(var, exception=False)
        except (TypeError, ValueError):
            v = None
        return default if v is None else v

    # Sets
    sets = _get_sets(model)
    S = sets.get("S"); V = sets.get("V"); T = sets.get("T"); A = sets.get("A"); Q = sets.get("Q")
    T_sorted = _sorted_finite_set(T) if T is not None else []
    V_set = set(V) if V is not None else None
    T_set = set(T) if T is not None else None
    Q_set = set(Q) if Q is not None else None
    A_set = set(A) if A is not None else None

    # Expected fixed names
    h = getattr(model, "h", None) if hasattr(model, "h") and isinstance(getattr(model, "h"), Var) else None
    b = getattr(model, "b", None) if hasattr(model, "b") and isinstance(getattr(model, "b"), Var) else None
    travel_comp, travel_name = _pick_arc_var(model, ["y_q", "y_move", "y", "x", "x_arc", "x_vatq", "y_plus"])
    ops_comp, ops_name = _pick_arc_var(model, ["y_plus", travel_name] if travel_name else ["y_plus", "y", "x"])

    P = data.get("params", {})
    r_s = P.get("r_s", {})
    c_delay_s = P.get("c_delay_s", {})
    tau_s = P.get("tau_s", {})
    beta = P.get("beta", {})
    Delta = P.get("Delta", {})
    q_cost = P.get("q_cost", {})
    c_serv_v = P.get("c_serv_v", {})

    # Dump only the variables needed by oos_visualize (service starts + travel arcs)
    import csv
    tol = 1e-6
    csv_components = []
    for comp in [h, b, travel_comp, ops_comp]:
        if comp is not None and comp not in csv_components:
            csv_components.append(comp)

    assert csv_components, "No recognized decision variables (h/b/y_q/y_plus) available for export."

    breakdown = {"totals": {}, "services": [], "travel": {}, "ops_cost": {}, "notes": []}
    revenue_total = 0.0; delay_total = 0.0
    travel_cost = 0.0; nonself_count = 0
    ops_cost = 0.0; used_ops = False

    Q_list = []
    try:
        Q_list = list(Q) if Q is not None else []
    except Exception:
        Q_list = []
    default_q = Q_list[0] if len(Q_list) == 1 else None

    with open(args.binary_csv, "w", newline="") as cf:
        writer = csv.writer(cf)
        writer.writerow(["var_name", "index", "value"])
        for nm, comp in model.component_map(Var, active=True).items():
            if comp not in csv_components:
                continue
            for k, var in _iter_items(comp):
                val = _safe_value(var, None)
                if val is None or abs(val) <= tol:
                    continue
                writer.writerow([nm, str(k), float(val)])

                if comp is h:
                    s, v, tau = _as_tuple(k)
                    rev = float(r_s.get(s, 0.0))
                    dsteps = max(0, int(tau) - int(tau_s.get(s, 0)))
                    dpen = float(c_delay_s.get(s, 0.0)) * dsteps
                    dur = 0; tcur = int(tau)
                    while T_sorted and tcur in T_sorted and beta.get((s, tau, tcur), 0) == 1:
                        dur += 1; tcur += 1
                    if dur == 0:
                        dur = 1
                    breakdown["services"].append({
                        "service": str(s), "vehicle": str(v), "start_tau": int(tau),
                        "duration_steps": int(dur), "revenue": rev,
                        "delay_steps": int(dsteps), "delay_penalty": dpen
                    })
                    revenue_total += rev; delay_total += dpen
                elif comp is travel_comp:
                    idx = _as_tuple(k)
                    arc, _, t_idx, q_idx = _decode_index(idx, V_set, T_set, Q_set, A_set)
                    if arc is None:
                        continue
                    i, j = arc
                    if i != j:
                        nonself_count += 1
                        qq = q_idx if q_idx is not None else default_q
                        if qq is not None:
                            travel_cost += float(q_cost.get((arc, qq), 0.0)) * float(val)
                        else:
                            for (arc_key, q_key), c in q_cost.items():
                                if arc_key == arc:
                                    travel_cost += float(c) * float(val)
                                    break
                elif comp is ops_comp and c_serv_v:
                    idx = _as_tuple(k)
                    arc, v_idx, t_idx, _ = _decode_index(idx, V_set, T_set, None, A_set)
                    if arc is None or v_idx is None or t_idx is None:
                        continue
                    delta = float(Delta.get((arc, t_idx), 0.0))
                    ops_cost += float(c_serv_v.get(v_idx, 0.0)) * delta * float(val)
                    used_ops = True

    if not breakdown["services"]:
        if b is not None and T_sorted:
            b_active = set()
            for k, var in _iter_items(b):
                val = _safe_value(var, 0.0)
                if val > tol:
                    b_active.add(_as_tuple(k))
            try:
                S_list = list(S)
                V_list = list(V)
            except Exception:
                S_list = []; V_list = []
            for s in S_list:
                for v in V_list:
                    prev = 0.0
                    for t in T_sorted:
                        cur = 1.0 if (s, v, t) in b_active else 0.0
                        if cur > tol and prev <= tol:
                            tau = t
                            rev = float(r_s.get(s, 0.0))
                            dsteps = max(0, int(tau) - int(tau_s.get(s, 0)))
                            dpen = float(c_delay_s.get(s, 0.0)) * dsteps
                            dur = 0; tt = tau
                            while (s, v, tt) in b_active:
                                dur += 1; tt += 1
                            breakdown["services"].append({
                                "service": str(s), "vehicle": str(v), "start_tau": int(tau),
                                "duration_steps": int(dur), "revenue": rev,
                                "delay_steps": int(dsteps), "delay_penalty": dpen
                            })
                            revenue_total += rev; delay_total += dpen
                        prev = cur
        else:
            breakdown["notes"].append("Service starts not found: expected model.h or reconstructable from model.b.")

    assert not math.isnan(revenue_total), "Revenue total became NaN during aggregation."
    assert not math.isnan(delay_total), "Delay total became NaN during aggregation."
    breakdown["totals"]["revenue_total"] = revenue_total
    breakdown["totals"]["delay_penalty_total"] = delay_total

    if travel_comp is not None:
        breakdown["travel"]["var_name"] = travel_name
    else:
        breakdown["travel"]["note"] = "Arc-time var not found (expected one of: y_q, y_move, y, x, x_arc, x_vatq, y_plus)."
    breakdown["travel"]["nonself_arc_count_selected"] = int(nonself_count)
    breakdown["travel"]["travel_cost_total"] = float(travel_cost)

    if ops_comp is not None and c_serv_v and used_ops:
        breakdown["ops_cost"]["var_name"] = ops_name
        breakdown["ops_cost"]["ops_cost_total"] = float(ops_cost)
    elif ops_comp is not None and c_serv_v and not used_ops:
        breakdown["ops_cost"]["var_name"] = ops_name
        breakdown["ops_cost"]["note"] = "Ops cost data present but no matching entries over arcs/time."
    elif not c_serv_v:
        breakdown["ops_cost"]["note"] = "Ops cost parameters c_serv_v not provided."
    else:
        breakdown["ops_cost"]["note"] = "Ops cost cannot be computed without an arc-time occupancy var (e.g., y_plus)."

    partial = revenue_total - delay_total - travel_cost - ops_cost
    assert not math.isnan(partial), "Reconstructed objective became NaN."
    breakdown["totals"]["reconstructed_objective_partial"] = partial
    breakdown["totals"]["solver_objective"] = obj_val
    breakdown["totals"]["difference_solver_minus_partial"] = None if obj_val is None else (obj_val - partial)

    # Write files
    with open(args.results_json, "w") as f:
        json.dump({
            "termination_condition": str(getattr(results.solver, "termination_condition", "unknown")),
            "status": str(getattr(results.solver, "status", "unknown")),
            "objective_value": obj_val
        }, f, indent=2)

    with open(args.breakdown_json, "w") as f:
        json.dump(breakdown, f, indent=2)

    # Also echo to stdout
    print(json.dumps(breakdown, indent=2))

if __name__ == "__main__":
    sys.exit(main())
