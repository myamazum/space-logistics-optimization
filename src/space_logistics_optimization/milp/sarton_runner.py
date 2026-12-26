import argparse
import importlib
import importlib.metadata
import inspect
import json
import math
import os
from pathlib import Path
import sys
import tempfile
from typing import TYPE_CHECKING, Any

from space_logistics_optimization.reproducibility import sha256_file
from space_logistics_optimization.milp.candidate_export import (
    _H_NAME_RE,
    _PAYLOAD_LOAD_NAME_RE,
    _YPLUS_NAME_RE,
    _YQ_NAME_RE,
    _candidate_from_pyomo_values,
    _candidate_from_solution_records,
    _candidate_from_symbolic_vars,
    _clean_var_name,
    _objective_mode_for_data,
    _route_record,
)

if TYPE_CHECKING:
    from pyomo.kernel import block

SolverFactory = None
pyomo_value = None
block = None
constraint_dict = None
variable = None
variable_dict = None


def _require_pyomo() -> None:
    global SolverFactory, pyomo_value, block, constraint_dict, variable, variable_dict
    if SolverFactory is not None:
        return
    try:
        from pyomo.environ import SolverFactory as _SolverFactory
        from pyomo.environ import value as _pyomo_value
        from pyomo.kernel import block as _block
        from pyomo.kernel import constraint_dict as _constraint_dict
        from pyomo.kernel import variable as _variable
        from pyomo.kernel import variable_dict as _variable_dict
    except ImportError as exc:
        raise RuntimeError("MILP solving requires the solver optional dependencies. Install with: pip install -e '.[solver]'") from exc
    SolverFactory = _SolverFactory
    pyomo_value = _pyomo_value
    block = _block
    constraint_dict = _constraint_dict
    variable = _variable
    variable_dict = _variable_dict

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
    """Extracts sets from a pyomo.kernel model."""
    sets = {}
    set_names = ['N', 'T', 'V', 'S', 'Q', 'A_idx', 'arc_map', 'V_serv']
    for name in set_names:
        if hasattr(model, name):
            sets[name] = getattr(model, name)
    # For compatibility with visualizer, create A_set from arc_map
    if 'arc_map' in sets:
        sets['A'] = set(sets['arc_map'].values())
    return sets


def _resolve_project_paths():
    here = Path(__file__).resolve()
    project_root = str(here.parents[3])
    src_dir = str(here.parents[2])
    data_dir = os.path.join(project_root, "data")
    for path in [project_root, src_dir, data_dir]:
        if path not in sys.path:
            sys.path.insert(0, path)
    return project_root, src_dir, data_dir


PROJECT_ROOT, SRC_DIR, DATA_DIR = _resolve_project_paths()

def _pick_arc_var(model, prefer_names=None):
    """Finds a variable_dict representing arc flows in a kernel model."""
    _require_pyomo()
    candidates = prefer_names or ["y_q", "y_plus", "y_move", "y", "x"]
    for nm in candidates:
        if hasattr(model, nm):
            comp = getattr(model, nm)
            if isinstance(comp, variable_dict):
                return comp, nm
    return None, None


def _find_dataset_path(module_name: str):
    rel_path = os.path.join(*module_name.split('.')) + ".py"
    candidates = [
        os.getcwd(),
        PROJECT_ROOT,
        DATA_DIR,
        SRC_DIR,
    ]
    for base in candidates:
        cand = os.path.join(os.path.abspath(base), rel_path)
        if os.path.exists(cand):
            return cand
    return None


def load_dataset_module(name: str):
    path_like = Path(name)
    if path_like.exists() or name.endswith(".py"):
        path = path_like if path_like.exists() else _find_dataset_path(name[:-3])
        if path is None:
            raise ModuleNotFoundError(name)
        return load_module_from_path(f"dataset_{path.stem}", path)
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError:
        path = _find_dataset_path(name)
        if path is None:
            if not name.startswith("data."):
                return importlib.import_module(f"data.{name}")
            raise
        return load_module_from_path(f"dataset_{name.replace('.', '_')}", path)


def _dataset_kwargs(dataset_fn, args: argparse.Namespace) -> dict[str, Any]:
    sig = inspect.signature(dataset_fn)
    kwargs: dict[str, Any] = {}
    if "architecture" in sig.parameters:
        kwargs["architecture"] = args.architecture
    if "include_initial_ongoing" in sig.parameters:
        kwargs["include_initial_ongoing"] = args.include_initial_ongoing
    horizon_steps = args.override_horizon_steps if getattr(args, "override_horizon_steps", None) is not None else args.horizon_steps
    if "horizon_steps" in sig.parameters and horizon_steps is not None:
        kwargs["horizon_steps"] = horizon_steps
    if "require_service_completion" in sig.parameters:
        kwargs["require_service_completion"] = not (args.allow_incomplete_services or getattr(args, "allow_late_service_completion", False))
    if "use_canonical_routes" in sig.parameters:
        kwargs["use_canonical_routes"] = not args.no_canonical_routes
    if "canonical_route_table" in sig.parameters and args.canonical_route_table:
        kwargs["canonical_route_table"] = args.canonical_route_table
    if "route_filter" in sig.parameters:
        kwargs["route_filter"] = args.route_filter
    if "route_filter_candidate_json" in sig.parameters and args.route_filter_candidate_json:
        kwargs["route_filter_candidate_json"] = args.route_filter_candidate_json
    if "override_refuel_duration_steps" in sig.parameters and args.override_refuel_duration_steps is not None:
        kwargs["override_refuel_duration_steps"] = args.override_refuel_duration_steps
    if "extra_tool_capability" in sig.parameters and args.extra_tool_capability:
        kwargs["extra_tool_capability"] = list(args.extra_tool_capability)
    if "service_window_shift" in sig.parameters and args.service_window_shift:
        kwargs["service_window_shift"] = _parse_service_window_shifts(args.service_window_shift)
    if "enable_service_payload_constraints" in sig.parameters:
        kwargs["enable_service_payload_constraints"] = bool(args.enable_service_payload_constraints)
    if "service_payload_kg" in sig.parameters:
        kwargs["service_payload_kg"] = float(args.service_payload_kg)
    if "service_payload_capacity_kg" in sig.parameters:
        kwargs["service_payload_capacity_kg"] = float(args.service_payload_capacity_kg)
    if "initial_service_payload_kg" in sig.parameters and args.initial_service_payload_kg is not None:
        kwargs["initial_service_payload_kg"] = float(args.initial_service_payload_kg)
    if "depot_service_payload_inventory_kg" in sig.parameters:
        kwargs["depot_service_payload_inventory_kg"] = float(args.depot_service_payload_inventory_kg)
    if "service_payload_policy" in sig.parameters:
        kwargs["service_payload_policy"] = args.service_payload_policy
    return kwargs


def _parse_service_window_shifts(items: list[str]) -> dict[str, int]:
    shifts: dict[str, int] = {}
    for item in items:
        service, sep, shift_text = item.partition(":")
        if not sep:
            raise ValueError(f"--service_window_shift must be SERVICE:+N, got {item!r}")
        shifts[service] = int(shift_text)
    return shifts


def _apply_service_policy(data: dict[str, Any], args: argparse.Namespace) -> None:
    if args.mandatory_all_services and args.mandatory_services:
        raise ValueError("--mandatory_all_services cannot be combined with --mandatory_services")
    params = data.setdefault("params", {})
    if args.mandatory_all_services:
        params["service_selection_policy"] = "mandatory_all"
        params["mandatory_services"] = list(data.get("sets", {}).get("S", []))
    elif args.mandatory_services:
        params["service_selection_policy"] = "mandatory_list"
        params["mandatory_services"] = list(args.mandatory_services)
    elif args.optional_services:
        params["service_selection_policy"] = "optional"
        params["mandatory_services"] = []
    else:
        params.setdefault("service_selection_policy", "optional")


def _candidate_route_ids(path: str | None) -> list[str]:
    if not path:
        return []
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    route_ids = []
    for item in payload.get("route_starts", []) or payload.get("selected_routes", []):
        route_id = item.get("route_id") or item.get("route")
        if route_id:
            route_ids.append(str(route_id))
    return sorted(set(route_ids))



def _apply_route_tiebreaker_policy(data: dict[str, Any], args: argparse.Namespace) -> None:
    params = data.setdefault("params", {})
    params["route_tiebreaker"] = str(args.route_tiebreaker)
    params["route_tiebreaker_epsilon"] = float(args.route_tiebreaker_epsilon)
    params["route_tiebreaker_candidate_route_ids"] = _candidate_route_ids(args.route_tiebreaker_candidate_json)


def _component_counts(model: block) -> dict[str, Any]:
    _require_pyomo()
    variables: dict[str, int] = {}
    constraints: dict[str, int] = {}
    for name in dir(model):
        if name.startswith("_"):
            continue
        try:
            comp = getattr(model, name)
        except Exception:
            continue
        if isinstance(comp, variable_dict):
            variables[name] = len(comp)
        elif isinstance(comp, constraint_dict):
            constraints[name] = len(comp)
    return {
        "variables_by_component": variables,
        "constraints_by_component": constraints,
        "variables_total": sum(variables.values()),
        "constraints_total": sum(constraints.values()),
        "y_q_count": variables.get("y_q", 0),
        "y_q_dense_upper_bound": int(getattr(model, "YQ_DENSE_UPPER_BOUND", variables.get("y_q", 0))),
        "y_q_sparsity_ratio": (
            variables.get("y_q", 0) / float(getattr(model, "YQ_DENSE_UPPER_BOUND", variables.get("y_q", 0)) or 1)
        ),
        "sparse_yq": bool(getattr(model, "YQ_SPARSE", False)),
        "nonself_arc_time_slots_with_no_route": int(getattr(model, "NONSELF_ARC_TIME_SLOTS_WITH_NO_ROUTE", 0)),
    }


def _write_lp(model: block, path: str | Path, *, symbolic_labels: bool = True) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        model.write(str(out), format="lp", symbolic_solver_labels=symbolic_labels)
    except TypeError:
        model.write(str(out), format="lp", io_options={"symbolic_solver_labels": symbolic_labels})
    return out


def _optional_model_call(model, method_name: str):
    try:
        method = getattr(model, method_name)
        value = method()
    except Exception:
        return None
    if value is None:
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    try:
        return float(value)
    except Exception:
        return None


def _solve_lp_with_pyscipopt(
    lp_path: Path,
    *,
    time_limit: float | None,
    hide_output: bool,
    collect_solution_vars: bool = False,
    collect_prefixes: tuple[str, ...] = ("h(", "y_q("),
    solution_tol: float = 1e-6,
    random_seed: int = 0,
) -> dict[str, Any]:
    try:
        import pyscipopt
        from pyscipopt import Model
    except ImportError as exc:
        raise RuntimeError("--solver pyscipopt requires the pyscipopt package") from exc

    model = Model()
    if hide_output:
        model.hideOutput()
    if time_limit is not None:
        model.setParam("limits/time", float(time_limit))
    model.setParam("randomization/randomseedshift", int(random_seed))
    lp_model_sha256 = sha256_file(lp_path)
    model.readProblem(str(lp_path))
    model.optimize()
    has_solution = model.getNSols() > 0
    objective_value = None
    if has_solution:
        try:
            objective_value = float(model.getObjVal())
        except Exception:
            objective_value = None
    selected_variables: list[dict[str, Any]] = []
    if collect_solution_vars and has_solution:
        for var in model.getVars():
            try:
                value = float(model.getVal(var))
            except Exception:
                continue
            if abs(value) <= solution_tol:
                continue
            name = str(getattr(var, "name", var))
            if name.startswith(collect_prefixes):
                selected_variables.append({"name": name, "value": value})
    return {
        "solver": "pyscipopt",
        "solver_version": getattr(pyscipopt, "__version__", None)
        or importlib.metadata.version("pyscipopt"),
        "random_seed": int(random_seed),
        "lp_model_sha256": lp_model_sha256,
        "constraint_order_hash": lp_model_sha256,
        "constraint_order_hash_scope": "entire_symbolic_lp_serialization_including_order",
        "lp_path": str(lp_path),
        "status": str(model.getStatus()),
        "solution_count": int(model.getNSols()),
        "has_solution": bool(has_solution),
        "objective_value": objective_value,
        "nodes": _optional_model_call(model, "getNNodes"),
        "gap": _optional_model_call(model, "getGap"),
        "primal_bound": _optional_model_call(model, "getPrimalbound"),
        "dual_bound": _optional_model_call(model, "getDualbound"),
        "solving_time": _optional_model_call(model, "getSolvingTime"),
        "selected_variables": selected_variables,
    }


def _objective_value(model: block) -> float | None:
    _require_pyomo()
    try:
        return float(pyomo_value(model.obj.expr, exception=False))
    except Exception:
        return None


def _primary_objective_value(model: block) -> float | None:
    _require_pyomo()
    try:
        expr = getattr(model, "obj_components", {}).get("primary_profit")
        if expr is None:
            expr = getattr(model, "obj_components", {}).get("profit")
        return None if expr is None else float(pyomo_value(expr, exception=False))
    except Exception:
        return None


def _value_or_zero(expr) -> float:
    _require_pyomo()
    try:
        value = pyomo_value(expr, exception=False)
    except Exception:
        value = None
    if value is None:
        return 0.0
    return float(value)


def _objective_breakdown_from_pyomo_values(
    model: block,
    *,
    data: dict[str, Any],
    result_payload: dict[str, Any],
) -> dict[str, Any]:
    components = {
        key: _value_or_zero(expr)
        for key, expr in getattr(model, "obj_components", {}).items()
    }
    return _objective_breakdown_payload(
        data=data,
        result_payload=result_payload,
        components_usd=components,
        service_revenue_usd={},
        service_delay_cost_usd={},
        route_cost_usd_by_vehicle={},
    )


def _objective_breakdown_payload(
    *,
    data: dict[str, Any],
    result_payload: dict[str, Any],
    components_usd: dict[str, float],
    service_revenue_usd: dict[str, float],
    service_delay_cost_usd: dict[str, float],
    route_cost_usd_by_vehicle: dict[str, float],
) -> dict[str, Any]:
    return {
        "schema_version": "sarton_ch4_objective_breakdown.v1",
        "scenario_id": data.get("meta", {}).get("scenario_id"),
        "service_selection_policy": data.get("params", {}).get("service_selection_policy", "optional"),
        "mandatory_services": list(data.get("params", {}).get("mandatory_services", []) or []),
        "objective_value": result_payload.get("objective_value"),
        "primary_objective_value": result_payload.get("primary_objective_value"),
        "route_tiebreaker": {
            "policy": str(data.get("params", {}).get("route_tiebreaker", "none")),
            "epsilon": float(data.get("params", {}).get("route_tiebreaker_epsilon", 0.0) or 0.0),
            "candidate_route_count": len(data.get("params", {}).get("route_tiebreaker_candidate_route_ids", []) or []),
        },
        "components_usd": components_usd,
        "service_revenue_usd": service_revenue_usd,
        "service_delay_cost_usd": service_delay_cost_usd,
        "route_cost_usd_by_vehicle": route_cost_usd_by_vehicle,
    }


def _objective_breakdown_from_symbolic_vars(
    selected_vars: list[dict[str, Any]],
    *,
    data: dict[str, Any],
    result_payload: dict[str, Any],
) -> dict[str, Any]:
    params = data.get("params", {})
    arcs = [tuple(arc) for arc in data.get("sets", {}).get("A", [])]
    r_s = params.get("r_s", {})
    c_delay_s = params.get("c_delay_s", {})
    tau_s = params.get("tau_s", {})
    c_serv_v = params.get("c_serv_v", {})
    delta = params.get("Delta", {})
    q_route_id = params.get("q_route_id", {})
    route_tiebreaker = str(params.get("route_tiebreaker", "none"))
    route_tiebreaker_epsilon = float(params.get("route_tiebreaker_epsilon", 0.0) or 0.0)
    candidate_preferred = set(params.get("route_tiebreaker_candidate_route_ids", []) or [])
    route_rank = {
        route_id: idx
        for idx, route_id in enumerate(sorted({str(route_id) for route_id in q_route_id.values()}), start=1)
    }

    revenue = 0.0
    delay_cost = 0.0
    route_cost = 0.0
    route_tiebreaker_penalty = 0.0
    servicer_operating_cost = 0.0
    service_revenue_usd: dict[str, float] = {}
    service_delay_cost_usd: dict[str, float] = {}
    route_cost_usd_by_vehicle: dict[str, float] = {}

    for item in selected_vars:
        value = float(item.get("value", 0.0))
        if value <= 1e-6:
            continue
        name = _clean_var_name(str(item.get("name", "")))
        if match := _H_NAME_RE.match(name):
            service = match.group("service")
            start = int(match.group("tau"))
            service_revenue = float(r_s.get(service, 0.0)) * value
            service_delay = float(c_delay_s.get(service, 0.0)) * max(0, start - int(tau_s.get(service, 0))) * value
            revenue += service_revenue
            delay_cost += service_delay
            service_revenue_usd[service] = service_revenue_usd.get(service, 0.0) + service_revenue
            service_delay_cost_usd[service] = service_delay_cost_usd.get(service, 0.0) + service_delay
            continue
        if match := _YQ_NAME_RE.match(name):
            route, _missing = _route_record(
                data=data,
                vehicle=match.group("vehicle"),
                arc_idx=int(match.group("arc")),
                start_step=int(match.group("time")),
                q=match.group("q"),
                source="pyscipopt_symbolic_lp_solution",
            )
            if route is not None:
                cost = float(route["route_cost_usd"]) * value
                route_cost += cost
                vehicle = str(route["vehicle"])
                route_cost_usd_by_vehicle[vehicle] = route_cost_usd_by_vehicle.get(vehicle, 0.0) + cost
                if route_tiebreaker != "none" and route_tiebreaker_epsilon > 0.0:
                    route_id = str(route["route_id"])
                    if route_tiebreaker == "earliest_start":
                        weight = float(route["start_step"])
                    elif route_tiebreaker == "lexicographic_route_id":
                        weight = float(route_rank.get(route_id, len(route_rank) + 1))
                    elif route_tiebreaker == "candidate_preferred":
                        weight = 0.0 if route_id in candidate_preferred else 1.0
                    else:
                        raise ValueError(f"unsupported route_tiebreaker: {route_tiebreaker!r}")
                    route_tiebreaker_penalty += route_tiebreaker_epsilon * weight * value
            continue
        if match := _YPLUS_NAME_RE.match(name):
            vehicle = match.group("vehicle")
            arc_idx = int(match.group("arc"))
            start = int(match.group("time"))
            if 0 <= arc_idx < len(arcs):
                arc = arcs[arc_idx]
                servicer_operating_cost += (
                    float(c_serv_v.get(vehicle, 0.0))
                    * float(delta.get((arc, start), 0.0))
                    * value
                )

    components = {
        "revenue": revenue,
        "launch_cost": 0.0,
        "pdm_cost": 0.0,
        "delay_cost": delay_cost,
        "depot_operating_cost": 0.0,
        "servicer_operating_cost": servicer_operating_cost,
        "route_cost": route_cost,
        "route_tiebreaker_penalty": route_tiebreaker_penalty,
        "primary_profit": revenue - delay_cost - route_cost - servicer_operating_cost,
        "profit": revenue - delay_cost - route_cost - servicer_operating_cost - route_tiebreaker_penalty,
    }
    return _objective_breakdown_payload(
        data=data,
        result_payload=result_payload,
        components_usd=components,
        service_revenue_usd=service_revenue_usd,
        service_delay_cost_usd=service_delay_cost_usd,
        route_cost_usd_by_vehicle=route_cost_usd_by_vehicle,
    )


def _write_candidate(candidate: dict[str, Any], path: str | Path) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(candidate, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return output


def _write_json_payload(payload: dict[str, Any], path: str | Path) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return output

def main(argv: list[str] | None = None):
    _require_pyomo()
    ap = argparse.ArgumentParser(description="Fixed-name solver runner for pyomo.kernel models")
    ap.add_argument("--gmcnf_path", type=str, default=None)
    ap.add_argument("--dataset_module", type=str, default="data.dataset_sarton_ch4_shortterm_visible")
    ap.add_argument("--solver", type=str, default="gurobi")
    ap.add_argument("--time_limit", type=float, default=None)
    ap.add_argument("--results_json", type=str, default="results_sarton_ch4.json")
    ap.add_argument("--breakdown_json", type=str, default="results_breakdown.json")
    ap.add_argument("--model_stats_json", type=str, default=None)
    ap.add_argument("--architecture", type=str, default="versatile", choices=["versatile", "specialized", "monolithic", "distributed"], help="Select fleet architecture.")
    ap.add_argument("--horizon_steps", type=int, default=None, help="Pass through to datasets that accept horizon_steps.")
    ap.add_argument("--override_horizon_steps", type=int, default=None, help="Override horizon_steps for Rev4.1 relaxation sweeps.")
    ap.add_argument("--include_initial_ongoing", action="store_true", help="Pass through to datasets that accept include_initial_ongoing.")
    ap.add_argument("--allow_incomplete_services", action="store_true", help="Pass through to datasets that accept require_service_completion.")
    ap.add_argument("--allow_late_service_completion", action="store_true", help="Relax service completion guard through dataset windows where supported.")
    ap.add_argument("--canonical_route_table", type=str, default=None, help="Pass through to datasets that accept canonical_route_table.")
    ap.add_argument("--no_canonical_routes", action="store_true", help="Use dataset placeholder trajectory costs instead of canonical route rows.")
    ap.add_argument("--route_filter", type=str, default="full", choices=["full", "service_window", "cpnz3_pruned", "candidate_neighborhood"], help="Filter canonical route rows before model construction.")
    ap.add_argument("--route_filter_candidate_json", type=str, default=None, help="Candidate route ids to preserve for candidate_neighborhood/cpnz3_pruned filters.")
    ap.add_argument("--route_tiebreaker", type=str, default="none", choices=["none", "earliest_start", "lexicographic_route_id", "candidate_preferred"], help="Secondary MILP route tie-breaker that subtracts epsilon-scaled route penalties from the primary objective.")
    ap.add_argument("--route_tiebreaker_epsilon", type=float, default=1e-6, help="Epsilon for secondary route tie-breaker. Keep epsilon * max penalty below 0.01 USD.")
    ap.add_argument("--route_tiebreaker_candidate_json", type=str, default=None, help="Candidate JSON used by --route_tiebreaker candidate_preferred.")
    ap.add_argument("--dense_yq", action="store_true", help="Force compatibility dense y_q indexing even when canonical q_avail is sparse.")
    ap.add_argument("--override_refuel_duration_steps", type=int, default=None, help="Override refueling service duration for relaxation sweeps.")
    ap.add_argument("--extra_tool_capability", nargs="*", default=None, help="Extra tool capabilities as VEHICLE:TOOL.")
    ap.add_argument("--service_window_shift", nargs="*", default=None, help="Shift service windows as SERVICE:+N or SERVICE:-N.")
    ap.add_argument("--enable_service_payload_constraints", action="store_true", help="Enable Rev4.2 reconstructed refueling-payload conservation constraints.")
    ap.add_argument("--service_payload_kg", type=float, default=100.0, help="Payload kg delivered by each refueling service.")
    ap.add_argument("--service_payload_capacity_kg", type=float, default=300.0, help="Vehicle capacity for reconstructed service payload.")
    ap.add_argument("--initial_service_payload_kg", type=float, default=None, help="Initial reconstructed service payload per vehicle; defaults to capacity.")
    ap.add_argument("--depot_service_payload_inventory_kg", type=float, default=10000.0, help="Initial depot inventory for reconstructed service payload.")
    ap.add_argument(
        "--service_payload_policy",
        type=str,
        default="initial_full_payload",
        choices=["initial_full_payload", "initial_empty_depot_departure_refill"],
        help="Policy for initial/refill service payload semantics.",
    )
    ap.add_argument("--mandatory_services", nargs="+", default=None, help="Require the listed services to be selected exactly once.")
    ap.add_argument("--mandatory_all_services", action="store_true", help="Require every service in the dataset to be selected exactly once.")
    ap.add_argument("--optional_services", action="store_true", help="Force optional service-selection policy.")
    ap.add_argument("--binary_csv", type=str, default="binary_solution.csv")
    ap.add_argument("--build_only", action="store_true", help="Build the model and write metadata without invoking a solver.")
    ap.add_argument("--write_lp", type=str, default=None, help="Write the generated Pyomo model as an LP file.")
    ap.add_argument("--symbolic_labels", dest="symbolic_labels", action="store_true", default=True, help="Use symbolic labels when writing LP.")
    ap.add_argument("--no_symbolic_labels", dest="symbolic_labels", action="store_false", help="Disable symbolic labels when writing LP.")
    ap.add_argument("--candidate_json", type=str, default=None, help="Write a CPN/Z3-compatible candidate solution JSON.")
    ap.add_argument("--candidate_schema", type=str, default="v4", choices=["v1", "v2", "v3", "v4"], help="Candidate JSON schema version to write.")
    ap.add_argument("--objective_breakdown_json", type=str, default=None, help="Write objective component breakdown JSON.")
    ap.add_argument("--skip_postprocess", action="store_true", help="Skip CSV/breakdown reconstruction after solving.")
    ap.add_argument("--tee", action="store_true", help="Stream Pyomo solver output.")
    ap.add_argument("--show_solver_output", action="store_true", help="Show PySCIPOpt output when --solver pyscipopt.")
    args = ap.parse_args(argv)

    if args.gmcnf_path:
        gmcnf = load_module_from_path("gmcnf_oos_rev2", args.gmcnf_path)
        gmcnf_label = args.gmcnf_path
    else:
        gmcnf = importlib.import_module("space_logistics_optimization._backend.gmcnf_oos_rev2")
        gmcnf_label = "space_logistics_optimization._backend.gmcnf_oos_rev2"
    if not hasattr(gmcnf, "build_model"):
        raise AttributeError(f"{gmcnf_label} must define build_model(data) -> block")

    ds_mod = load_dataset_module(args.dataset_module)
    if not hasattr(ds_mod, "dataset"):
        raise AttributeError(f"{args.dataset_module}.py must define dataset() -> dict")

    data = ds_mod.dataset(**_dataset_kwargs(ds_mod.dataset, args))
    if args.dense_yq:
        data.setdefault("params", {})["sparse_yq"] = False
    _apply_service_policy(data, args)
    _apply_route_tiebreaker_policy(data, args)

    # Build model
    model = gmcnf.build_model(data)
    assert isinstance(model, block)

    stats = _component_counts(model)
    stats.update({
        "dataset_module": args.dataset_module,
        "gmcnf_path": gmcnf_label,
        "scenario_id": data.get("meta", {}).get("scenario_id"),
        "service_selection_policy": data.get("params", {}).get("service_selection_policy", "optional"),
        "mandatory_services": list(data.get("params", {}).get("mandatory_services", []) or []),
        "route_filter": data.get("params", {}).get("route_filter", "full"),
        "route_tiebreaker": {
            "policy": data.get("params", {}).get("route_tiebreaker", "none"),
            "epsilon": data.get("params", {}).get("route_tiebreaker_epsilon", 0.0),
            "candidate_route_count": len(data.get("params", {}).get("route_tiebreaker_candidate_route_ids", []) or []),
        },
        "route_model": data.get("meta", {}).get("route_model", {}),
        "sets": {k: len(v) for k, v in data.get("sets", {}).items() if isinstance(v, (list, tuple, range))},
    })
    if args.model_stats_json:
        _write_json_payload(stats, args.model_stats_json)

    lp_path: Path | None = None
    if args.write_lp:
        lp_path = _write_lp(model, args.write_lp, symbolic_labels=args.symbolic_labels)

    if args.build_only:
        payload = {"mode": "build_only", "model_stats": stats, "lp_path": str(lp_path) if lp_path else None}
        _write_json_payload(payload, args.results_json)
        print(json.dumps(payload, indent=2))
        return 0

    solver_name = args.solver.lower()
    if solver_name == "pyscipopt":
        if lp_path is None:
            tmp = tempfile.NamedTemporaryFile(prefix="gmcnf-oos-", suffix=".lp", delete=False)
            tmp.close()
            lp_path = _write_lp(model, tmp.name, symbolic_labels=args.symbolic_labels)
        collect_prefixes = ["h(", "y_q("]
        if args.objective_breakdown_json:
            collect_prefixes.append("y_plus(")
        if args.candidate_json and args.candidate_schema == "v4":
            collect_prefixes.append("payload_load_at_depot(")
        result_payload = _solve_lp_with_pyscipopt(
            lp_path,
            time_limit=args.time_limit,
            hide_output=not args.show_solver_output,
            collect_solution_vars=bool(args.candidate_json or args.objective_breakdown_json),
            collect_prefixes=tuple(collect_prefixes),
        )
        result_payload["model_stats"] = stats
        result_payload["route_tiebreaker"] = stats["route_tiebreaker"]
        objective_breakdown_path = None
        if args.objective_breakdown_json:
            objective_breakdown_path = str(args.objective_breakdown_json)
            breakdown = _objective_breakdown_from_symbolic_vars(
                result_payload.get("selected_variables", []),
                data=data,
                result_payload=result_payload,
            )
            result_payload["primary_objective_value"] = breakdown.get("components_usd", {}).get("primary_profit")
            result_payload["route_tiebreaker_penalty"] = breakdown.get("components_usd", {}).get("route_tiebreaker_penalty")
            _write_json_payload(breakdown, args.objective_breakdown_json)
            result_payload["objective_breakdown_json"] = objective_breakdown_path
        if args.candidate_json:
            schema_version = f"sarton_ch4_candidate_solution.{args.candidate_schema}"
            candidate = _candidate_from_symbolic_vars(
                result_payload.get("selected_variables", []),
                data=data,
                result_payload=result_payload,
                schema_version=schema_version,
                objective_breakdown_path=objective_breakdown_path,
            )
            _write_candidate(candidate, args.candidate_json)
            result_payload["candidate_json"] = str(args.candidate_json)
        _write_json_payload(result_payload, args.results_json)
        if not args.skip_postprocess:
            _write_json_payload(
                {
                    "notes": [
                        "PySCIPOpt LP solve does not populate Pyomo variable values; rerun with an external Pyomo solver for CSV postprocessing."
                    ],
                    "solver": result_payload,
                },
                args.breakdown_json,
            )
        print(json.dumps(result_payload, indent=2))
        return 0

    # Solve
    solver = SolverFactory(args.solver)
    if args.time_limit is not None:
        time_limit = float(args.time_limit)
        if solver_name == "gurobi":
            solver.options["TimeLimit"] = time_limit
        elif solver_name == "scip":
            solver.options["limits/time"] = time_limit
    results = solver.solve(model, tee=args.tee)

    # Objective value
    obj_val = _objective_value(model)
    primary_obj_val = _primary_objective_value(model)

    result_payload = {
        "solver": args.solver,
        "termination_condition": str(getattr(results.solver, "termination_condition", "unknown")),
        "status": str(getattr(results.solver, "status", "unknown")),
        "objective_value": obj_val,
        "primary_objective_value": primary_obj_val,
        "route_tiebreaker": stats["route_tiebreaker"],
        "model_stats": stats,
        "lp_path": str(lp_path) if lp_path else None,
    }
    objective_breakdown_path = None
    if args.objective_breakdown_json:
        objective_breakdown_path = str(args.objective_breakdown_json)
        breakdown = _objective_breakdown_from_pyomo_values(model, data=data, result_payload=result_payload)
        _write_json_payload(breakdown, args.objective_breakdown_json)
        result_payload["objective_breakdown_json"] = objective_breakdown_path
    if args.candidate_json:
        schema_version = f"sarton_ch4_candidate_solution.{args.candidate_schema}"
        candidate = _candidate_from_pyomo_values(
            model,
            data=data,
            result_payload=result_payload,
            schema_version=schema_version,
            objective_breakdown_path=objective_breakdown_path,
        )
        _write_candidate(candidate, args.candidate_json)
        result_payload["candidate_json"] = str(args.candidate_json)
    _write_json_payload(result_payload, args.results_json)

    if args.skip_postprocess:
        print(json.dumps(result_payload, indent=2))
        return 0

    # helper: safe value read for Vars (uninitialized -> 0.0)
    # Sets
    sets = _get_sets(model)
    S = sets.get("S"); V = sets.get("V"); T = sets.get("T"); A = sets.get("A"); Q = sets.get("Q")
    arc_map = sets.get("arc_map", {})
    T_sorted = _sorted_finite_set(T) if T is not None else []

    # Expected fixed names
    h = getattr(model, "h", None) if hasattr(model, "h") and isinstance(getattr(model, "h"), variable_dict) else None
    b = getattr(model, "b", None) if hasattr(model, "b") and isinstance(getattr(model, "b"), variable_dict) else None
    travel_comp, travel_name = _pick_arc_var(model, ["y_q", "y_plus"])
    ops_comp, ops_name = _pick_arc_var(model, ["y_plus", travel_name] if travel_name else ["y_plus"])

    P = data.get("params", {})
    r_s = P.get("r_s", {})
    c_delay_s = P.get("c_delay_s", {})
    tau_s = P.get("tau_s", {})
    beta = P.get("beta", {})
    Delta = P.get("Delta", {})
    q_cost = P.get("q_cost", {})
    q_cost_time = P.get("q_cost_time", {})
    c_serv_v = P.get("c_serv_v", {})

    # Dump only the variables needed by oos_visualize (service starts + travel arcs)
    import csv
    tol = 1e-6

    breakdown = {"totals": {}, "services": [], "travel": {}, "ops_cost": {}, "notes": []}
    revenue_total = 0.0; delay_total = 0.0
    travel_cost = 0.0; nonself_count = 0
    ops_cost = 0.0; used_ops = False

    Q_list = list(Q) if Q is not None else []
    default_q = Q_list[0] if len(Q_list) == 1 else None

    # --- Process results and write CSV ---
    # Define which variables to process as (name, component) pairs.
    # This avoids using unhashable components as dictionary keys.
    vars_to_process = [
        ('h', h),
        ('b', b),
        (travel_name, travel_comp),
        (ops_name, ops_comp)
    ]

    binary_csv_path = Path(args.binary_csv)
    binary_csv_path.parent.mkdir(parents=True, exist_ok=True)
    with binary_csv_path.open("w", newline="", encoding="utf-8") as cf:
        writer = csv.writer(cf)
        writer.writerow(["var_name", "index", "value"])

        processed_comps = set()
        for name, comp in vars_to_process:
            if name is None or comp is None or id(comp) in processed_comps:
                continue
            processed_comps.add(id(comp))

            for k, var in _iter_items(comp):
                val = _safe_var_value(var, None)
                if val is None or abs(val) <= tol:
                    continue
                writer.writerow([name, str(k), float(val)])

                if name == 'h':
                    s, v_idx, tau = _as_tuple(k)
                    rev = float(r_s.get(s, 0.0))
                    dsteps = max(0, int(tau) - int(tau_s.get(s, 0)))
                    dpen = float(c_delay_s.get(s, 0.0)) * dsteps
                    dur = 0; tcur = int(tau)
                    while T_sorted and tcur in T_sorted and beta.get((s, tau, tcur), 0) == 1:
                        dur += 1; tcur += 1
                    if dur == 0: dur = 1
                    breakdown["services"].append({
                        "service": str(s), "vehicle": str(v_idx), "start_tau": int(tau),
                        "duration_steps": int(dur), "revenue": rev,
                        "delay_steps": int(dsteps), "delay_penalty": dpen
                    })
                    revenue_total += rev; delay_total += dpen
                
                elif name == travel_name and comp is travel_comp:
                    idx = _as_tuple(k)
                    arc, q_idx = None, None
                    t_idx = None
                    if len(idx) == 4 and isinstance(idx[1], int) and idx[1] in arc_map: # y_q(v,a,t,q)
                        _, a_idx, t_idx, q_idx = idx
                        arc = arc_map.get(a_idx)
                    elif len(idx) == 3 and isinstance(idx[1], int) and idx[1] in arc_map: # y_plus(v,a,t)
                        _, a_idx, _ = idx
                        arc = arc_map.get(a_idx)
                    
                    if arc is None: continue
                    i, j = arc
                    if i != j:
                        nonself_count += 1
                        qq = q_idx if q_idx is not None else default_q
                        if qq is not None:
                            cost = q_cost_time.get((arc, t_idx, qq), q_cost.get((arc, qq), 0.0))
                            travel_cost += float(cost) * float(val)
                        else:
                            # Fallback if q is not in index (e.g. for y_plus)
                            for (arc_key, q_key), c in q_cost.items():
                                if arc_key == arc:
                                    travel_cost += float(c) * float(val)
                                    break
                
                elif name == ops_name and comp is ops_comp and c_serv_v:
                    idx = _as_tuple(k)
                    arc, v_idx, t_idx = None, None, None
                    if len(idx) == 3 and isinstance(idx[1], int) and idx[1] in arc_map: # y_plus(v,a,t)
                        v_idx, a_idx, t_idx = idx
                        arc = arc_map.get(a_idx)
                    
                    if arc is None or v_idx is None or t_idx is None: continue
                    delta = float(Delta.get((arc, t_idx), 0.0))
                    ops_cost += float(c_serv_v.get(v_idx, 0.0)) * delta * float(val)
                    used_ops = True

    if not breakdown["services"]:
        if b is not None and T_sorted:
            b_active = set()
            for k, var in _iter_items(b):
                val = _safe_var_value(var, 0.0)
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
        breakdown["travel"]["note"] = "Arc-time var not found (expected one of: y_q, y_plus)."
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

    # Calculate partial objective from breakdown and compare to solver's value
    # Note: This partial sum does not include PDM, launch, or depot costs from the objective.
    partial = revenue_total - delay_total - travel_cost - ops_cost
    assert not math.isnan(partial), "Reconstructed objective became NaN."
    breakdown["totals"]["reconstructed_objective_partial"] = partial
    breakdown["totals"]["solver_objective"] = obj_val
    breakdown["totals"]["difference_solver_minus_partial"] = None if obj_val is None else (obj_val - partial)

    breakdown_path = Path(args.breakdown_json)
    breakdown_path.parent.mkdir(parents=True, exist_ok=True)
    with breakdown_path.open("w", encoding="utf-8") as f:
        json.dump(breakdown, f, indent=2)

    # Also echo to stdout
    print(json.dumps(breakdown, indent=2))

if __name__ == "__main__":
    sys.exit(main())
