from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Any, Dict

DT_DAYS = 2
SERVICE_INTERVAL_STEPS = 5
N_SPACE_STEPS = 2

# Sarton Ch.4 short-term planning horizon is 100 days = 50 two-day steps.
# The default analysis horizon is longer so late reference-trace refueling
# services can complete when duration constraints are enforced.
PLANNING_HORIZON_STEPS = 50
DEFAULT_ANALYSIS_HORIZON_STEPS = 62

SERVICE_TYPES = {
    "inspection": {
        "revenue_usd": 10_000_000.0,
        "delay_per_step": 5_000.0 * DT_DAYS,
        "duration_steps": 5,
        "window_steps": 15,
        "tool": "T2",
    },
    "refueling": {
        "revenue_usd": 15_000_000.0,
        "delay_per_step": 100_000.0 * DT_DAYS,
        "duration_steps": 15,
        "window_steps": 15,
        "tool": "T1",
    },
    "station_keeping": {
        "revenue_usd": 20_000_000.0,
        "delay_per_step": 100_000.0 * DT_DAYS,
        "duration_steps": 90,
        "window_steps": 15,
        "tool": "T4",
    },
}

SERVICE_NEEDS = [
    {
        "id": "ONGOING_REFUEL_UFO4",
        "node": "UFO4",
        "kind": "refueling",
        "occurrence_step": 0,
        "initial_condition": True,
        "revenue_override": 0.0,
    },
    {
        "id": "ONGOING_STATIONKEEP_GALAXY28",
        "node": "GALAXY28",
        "kind": "station_keeping",
        "occurrence_step": 0,
        "initial_condition": True,
        "revenue_override": 0.0,
    },
    {"id": "INSPECTION_UFO2", "node": "UFO2", "kind": "inspection", "occurrence_step": 5},
    {"id": "REFUEL_INTELSAT11", "node": "INTELSAT11", "kind": "refueling", "occurrence_step": 10},
    {"id": "INSPECTION_ECHOSTAR12", "node": "ECHOSTAR12", "kind": "inspection", "occurrence_step": 15},
    {"id": "REFUEL_ECHOSTAR14", "node": "ECHOSTAR14", "kind": "refueling", "occurrence_step": 30},
    {"id": "REFUEL_SDO", "node": "SDO", "kind": "refueling", "occurrence_step": 30},
]

VEHICLE_TOOLS = {
    "S1": {"T1"},
    "S2": {"T2"},
    "S3": {"T3"},
    "S4": {"T4"},
}

REFERENCE_INITIAL_POSITIONS = {
    "S1": "UFO4",
    "S2": "UFO4",
    "S3": "ECHOSTAR23",
    "S4": "GALAXY28",
}

FIGURE_THETA_DEG = {
    "DEPOT_170W": 190.0,
    "UFO4": 180.0,
    "SDO": 135.0,
    "UFO2": 30.0,
    "INTELSAT11": 312.0,
    "ECHOSTAR23": 305.0,
    "ECHOSTAR12": 292.0,
    "GALAXY28": 270.0,
    "ECHOSTAR14": 235.0,
}

CANONICAL_ROUTE_TABLE_ENV = "SARTON_CH4_ROUTE_TABLE"
SERVICE_PAYLOAD_RESOURCE = "service_payload_kg"
CUSTOMER_RECEIVED_RESOURCE = "customer_received_propellant_kg"
DEFAULT_SERVICE_PAYLOAD_KG = 100.0
DEFAULT_SERVICE_PAYLOAD_CAPACITY_KG = 300.0
DEFAULT_DEPOT_SERVICE_PAYLOAD_INVENTORY_KG = 10_000.0


def _default_canonical_route_table() -> Path:
    repo_root = Path(__file__).resolve().parents[1]
    workspace_root = repo_root.parent
    candidates = [
        repo_root / "data" / "sarton_ch4_route_opportunities.csv",
        workspace_root
        / "cpn-z3-solver-dev"
        / "config"
        / "v4"
        / "sarton"
        / "canonical"
        / "sarton_ch4_route_opportunities.csv",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[-1]


def _resolve_canonical_route_table(path: str | os.PathLike[str] | None) -> Path:
    explicit = path or os.environ.get(CANONICAL_ROUTE_TABLE_ENV)
    if explicit:
        return Path(explicit).expanduser().resolve()
    return _default_canonical_route_table()


def _candidate_route_ids(path: str | os.PathLike[str] | None) -> set[str]:
    if not path:
        return set()
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    route_ids: set[str] = set()
    for item in payload.get("route_starts", []) or payload.get("selected_routes", []):
        route_id = item.get("route_id") or item.get("route")
        if route_id:
            route_ids.add(str(route_id))
    return route_ids


def _service_resource_demands(
    active_needs: list[dict[str, Any]],
    *,
    service_payload_kg: float = DEFAULT_SERVICE_PAYLOAD_KG,
) -> dict[str, dict[str, Any]]:
    demands: dict[str, dict[str, Any]] = {}
    for rec in active_needs:
        if rec.get("kind") != "refueling":
            continue
        demands[str(rec["id"])] = {
            "delivered_propellant_kg": float(service_payload_kg),
            "provenance": "assumed_for_visible_reconstruction",
        }
    return demands


def _load_canonical_routes(
    route_table: Path,
    *,
    arcs: list[tuple[str, str]],
    times: list[int],
    trajectory_types: list[str],
    route_filter: str = "full",
    candidate_route_ids: set[str] | None = None,
) -> dict[str, Any]:
    if not route_table.exists():
        raise FileNotFoundError(
            f"canonical Sarton Ch.4 route table not found: {route_table}. "
            f"Set {CANONICAL_ROUTE_TABLE_ENV} or pass canonical_route_table."
        )

    arcs_set = set(arcs)
    times_set = set(times)
    q_set = set(trajectory_types)
    q_avail: dict[tuple[tuple[str, str], int, str], int] = {}
    q_cost_time: dict[tuple[tuple[str, str], int, str], float] = {}
    q_cost: dict[tuple[tuple[str, str], str], float] = {}
    q_duration: dict[tuple[tuple[str, str], int, str], int] = {}
    q_arrival_step: dict[tuple[tuple[str, str], int, str], int] = {}
    q_propellant_kg: dict[tuple[tuple[str, str], int, str], float] = {}
    q_route_id: dict[tuple[tuple[str, str], int, str], str] = {}
    q_allowed_vehicles: dict[tuple[tuple[str, str], int, str], tuple[str, ...]] = {}
    route_rows = 0
    filtered_rows = 0

    with route_table.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            arc = (row["src"], row["dst"])
            q = row["option_id"]
            start = int(row["start_step"])
            duration = int(row["duration_steps"])
            arrival = int(row["arrival_step"])
            if arc not in arcs_set or q not in q_set:
                continue
            if start not in times_set or arrival not in times_set:
                continue
            allowed_vehicles = _allowed_vehicles_for_route_filter(
                route_filter=route_filter,
                route_id=row["route_id"],
                src=row["src"],
                dst=row["dst"],
                start_step=start,
                candidate_route_ids=candidate_route_ids or set(),
            )
            if not allowed_vehicles:
                filtered_rows += 1
                continue
            key = (arc, start, q)
            cost = float(row["route_cost_usd"])
            propellant = float(row["propellant_kg_at_2100kg"])
            q_avail[key] = 1
            q_cost_time[key] = cost
            q_duration[key] = duration
            q_arrival_step[key] = arrival
            q_propellant_kg[key] = propellant
            q_route_id[key] = row["route_id"]
            q_allowed_vehicles[key] = tuple(allowed_vehicles)
            q_cost[(arc, q)] = min(cost, q_cost.get((arc, q), cost))
            route_rows += 1

    return {
        "q_avail": q_avail,
        "q_cost": q_cost,
        "q_cost_time": q_cost_time,
        "q_duration": q_duration,
        "q_arrival_step": q_arrival_step,
        "q_propellant_kg": q_propellant_kg,
        "route_resource_aliases": {
            "vehicle_bipropellant_kg": {
                "source": "q_propellant_kg / canonical_route_table.propellant_kg_at_2100kg",
                "meaning": "route transfer bipropellant consumption estimate, not customer refueling payload",
            }
        },
        "q_route_id": q_route_id,
        "q_allowed_vehicles": q_allowed_vehicles,
        "route_rows_loaded": route_rows,
        "route_rows_filtered": filtered_rows,
        "route_table": str(route_table),
    }


def _allowed_vehicles_for_route_filter(
    *,
    route_filter: str,
    route_id: str,
    src: str,
    dst: str,
    start_step: int,
    candidate_route_ids: set[str],
) -> tuple[str, ...]:
    if route_filter in {"full", "service_window"}:
        return ("S1", "S2", "S3", "S4")
    if route_filter == "candidate_neighborhood":
        return ("S1", "S2", "S3", "S4") if route_id in candidate_route_ids else ()
    if route_filter != "cpnz3_pruned":
        raise ValueError(f"unsupported route_filter: {route_filter!r}")

    allowed: set[str] = set()
    if route_id in candidate_route_ids:
        allowed.update(("S1", "S2", "S3", "S4"))
    s1_nodes = {"UFO4", "DEPOT_170W", "INTELSAT11", "ECHOSTAR14", "SDO"}
    s1_steps = set(range(8, 15)) | set(range(25, 34)) | set(range(44, 50))
    s2_nodes = {"UFO4", "DEPOT_170W", "ECHOSTAR12", "UFO2"}
    s2_steps = set(range(8, 24))
    if src in s1_nodes and dst in s1_nodes and start_step in s1_steps:
        allowed.add("S1")
    if src in s2_nodes and dst in s2_nodes and start_step in s2_steps:
        allowed.add("S2")
    return tuple(sorted(allowed))


def _service_windows(
    occurrence_step: int,
    window_steps: int,
    duration_steps: int,
    *,
    horizon_steps: int,
    require_complete: bool,
) -> list[int]:
    starts: list[int] = []
    t = occurrence_step + N_SPACE_STEPS
    last = occurrence_step + window_steps + N_SPACE_STEPS
    if require_complete:
        # beta is active for t in [tau, tau + duration_steps - 1].
        last = min(last, horizon_steps - duration_steps + 1)
    while t <= last:
        starts.append(t)
        t += SERVICE_INTERVAL_STEPS
    return starts


def dataset(
    architecture: str = "distributed",
    include_initial_ongoing: bool = False,
    horizon_steps: int = DEFAULT_ANALYSIS_HORIZON_STEPS,
    require_service_completion: bool = True,
    use_canonical_routes: bool = True,
    canonical_route_table: str | os.PathLike[str] | None = None,
    route_filter: str = "full",
    route_filter_candidate_json: str | os.PathLike[str] | None = None,
    override_refuel_duration_steps: int | None = None,
    extra_tool_capability: list[str] | tuple[str, ...] | None = None,
    service_window_shift: dict[str, int] | None = None,
    enable_service_payload_constraints: bool = False,
    service_payload_kg: float = DEFAULT_SERVICE_PAYLOAD_KG,
    service_payload_capacity_kg: float = DEFAULT_SERVICE_PAYLOAD_CAPACITY_KG,
    initial_service_payload_kg: float | None = None,
    depot_service_payload_inventory_kg: float = DEFAULT_DEPOT_SERVICE_PAYLOAD_INVENTORY_KG,
    service_payload_policy: str = "initial_full_payload",
) -> Dict[str, Any]:
    """Sarton Ch.4 visible-node reconstruction for the Pyomo MILP runner.

    ``distributed``/``specialized`` builds S1..S4 with Table 4.9-style tool
    specializations. ``monolithic``/``versatile`` builds one all-tool servicer.
    """
    if architecture == "specialized":
        architecture = "distributed"
    elif architecture == "versatile":
        architecture = "monolithic"
    if architecture not in {"distributed", "monolithic"}:
        raise ValueError("architecture must be distributed/specialized or monolithic/versatile")

    customers = [
        "UFO4",
        "SDO",
        "UFO2",
        "INTELSAT11",
        "ECHOSTAR23",
        "ECHOSTAR12",
        "GALAXY28",
        "ECHOSTAR14",
    ]
    nodes = ["DEPOT_170W"] + customers
    loops = [(node, node) for node in nodes]
    transfers = [(src, dst) for src in nodes for dst in nodes if src != dst]
    arcs = loops + transfers
    times = list(range(0, int(horizon_steps) + 1))

    if architecture == "distributed":
        vehicles = ["S1", "S2", "S3", "S4"]
        vehicle_tools = {vehicle: set(tools) for vehicle, tools in VEHICLE_TOOLS.items()}
        initial_positions = REFERENCE_INITIAL_POSITIONS
    else:
        vehicles = ["V"]
        vehicle_tools = {"V": {"T1", "T2", "T3", "T4"}}
        initial_positions = {"V": "DEPOT_170W"}
    for item in extra_tool_capability or ():
        vehicle, sep, tool = str(item).partition(":")
        if not sep:
            raise ValueError(f"extra_tool_capability must be VEHICLE:TOOL, got {item!r}")
        vehicle_tools.setdefault(vehicle, set()).add(tool)

    active_needs = [rec for rec in SERVICE_NEEDS if include_initial_ongoing or not rec.get("initial_condition")]
    services = [rec["id"] for rec in active_needs]

    # Tools are static carried capabilities in this smoke MILP.  Keeping K_I
    # empty avoids expanding tool inventory flows over every arc/time.
    k_c: list[str] = []
    k_i: list[str] = []
    k_tools = ["T1", "T2", "T3", "T4"]
    trajectory_types = ["HT_2DAY", "HT_4DAY"]

    services_at_node = {node: [] for node in customers}
    windows: dict[str, list[int]] = {}
    beta: dict[tuple[str, int, int], int] = {}
    gamma: dict[tuple[str, str], int] = {}
    revenue: dict[str, float] = {}
    delay_cost: dict[str, float] = {}
    tau_ref: dict[str, int] = {}
    duration_by_service: dict[str, int] = {}
    service_kind: dict[str, str] = {}

    for rec in active_needs:
        service_id = rec["id"]
        node = rec["node"]
        kind = rec["kind"]
        info = SERVICE_TYPES[kind]
        duration = int(override_refuel_duration_steps if kind == "refueling" and override_refuel_duration_steps is not None else info["duration_steps"])
        occurrence_step = int(rec["occurrence_step"]) + int((service_window_shift or {}).get(service_id, 0))

        service_kind[service_id] = kind
        services_at_node[node].append(service_id)
        tau_ref[service_id] = occurrence_step
        duration_by_service[service_id] = duration
        windows[service_id] = _service_windows(
            occurrence_step,
            int(info["window_steps"]),
            duration,
            horizon_steps=int(horizon_steps),
            require_complete=require_service_completion,
        )
        revenue[service_id] = float(rec.get("revenue_override", info["revenue_usd"]))
        delay_cost[service_id] = float(info["delay_per_step"])
        gamma[(service_id, str(info["tool"]))] = 1
        for tau in windows[service_id]:
            for time in times:
                beta[(service_id, tau, time)] = 1 if tau <= time < tau + duration else 0

    delta = {(arc, time): float(DT_DAYS) for arc in arcs for time in times}

    q_avail: dict[tuple[tuple[str, str], int, str], int] = {}
    q_cost: dict[tuple[tuple[str, str], str], float] = {}
    q_cost_time: dict[tuple[tuple[str, str], int, str], float] = {}
    q_duration: dict[tuple[tuple[str, str], int, str], int] = {}
    q_arrival_step: dict[tuple[tuple[str, str], int, str], int] = {}
    q_propellant_kg: dict[tuple[tuple[str, str], int, str], float] = {}
    q_route_id: dict[tuple[tuple[str, str], int, str], str] = {}
    q_allowed_vehicles: dict[tuple[tuple[str, str], int, str], tuple[str, ...]] = {}
    q_avail_default = 1.0
    route_model: dict[str, Any] = {"kind": "placeholder", "route_rows_loaded": 0}

    if use_canonical_routes:
        route_table = _resolve_canonical_route_table(canonical_route_table)
        candidate_route_ids = _candidate_route_ids(route_filter_candidate_json)
        route_payload = _load_canonical_routes(
            route_table,
            arcs=arcs,
            times=times,
            trajectory_types=trajectory_types,
            route_filter=route_filter,
            candidate_route_ids=candidate_route_ids,
        )
        q_avail = route_payload["q_avail"]
        q_cost = route_payload["q_cost"]
        q_cost_time = route_payload["q_cost_time"]
        q_duration = route_payload["q_duration"]
        q_arrival_step = route_payload["q_arrival_step"]
        q_propellant_kg = route_payload["q_propellant_kg"]
        q_route_id = route_payload["q_route_id"]
        q_allowed_vehicles = route_payload["q_allowed_vehicles"]
        q_avail_default = 0.0
        route_model = {
            "kind": "canonical_route_table",
            "path": route_payload["route_table"],
            "route_filter": route_filter,
            "route_rows_loaded": int(route_payload["route_rows_loaded"]),
            "route_rows_filtered": int(route_payload["route_rows_filtered"]),
            "unavailable_default": q_avail_default,
        }
    else:
        for arc in arcs:
            src, dst = arc
            for time in times:
                for q in trajectory_types:
                    q_avail[(arc, time, q)] = 1
            q_cost[(arc, "HT_2DAY")] = 0.0 if src == dst else 5000.0
            q_cost[(arc, "HT_4DAY")] = 0.0 if src == dst else 3500.0

    e_v: dict[tuple[str, str], float] = {}
    for vehicle in vehicles:
        for tool in k_tools:
            e_v[(vehicle, tool)] = 1.0 if tool in vehicle_tools[vehicle] else 0.0

    service_resource_demands = _service_resource_demands(
        active_needs,
        service_payload_kg=float(service_payload_kg),
    )
    if service_payload_policy not in {"initial_full_payload", "initial_empty_depot_departure_refill"}:
        raise ValueError(
            "service_payload_policy must be 'initial_full_payload' or "
            "'initial_empty_depot_departure_refill'"
        )
    if initial_service_payload_kg is None:
        payload_initial = float(service_payload_capacity_kg) if service_payload_policy == "initial_full_payload" else 0.0
    else:
        payload_initial = float(initial_service_payload_kg)

    params = {
        "S_at_node": services_at_node,
        "Ws": windows,
        "beta": beta,
        "gamma": gamma,
        "r_s": revenue,
        "c_delay_s": delay_cost,
        "tau_s": tau_ref,
        "duration_s": duration_by_service,
        "Delta": delta,
        "q_avail": q_avail,
        "q_avail_default": q_avail_default,
        "q_cost": q_cost,
        "q_cost_time": q_cost_time,
        "q_duration": q_duration,
        "q_arrival_step": q_arrival_step,
        "q_propellant_kg": q_propellant_kg,
        "q_route_id": q_route_id,
        "q_allowed_vehicles": q_allowed_vehicles,
        "sparse_yq": use_canonical_routes,
        "route_filter": route_filter,
        "c_serv_v": {vehicle: 13_000.0 for vehicle in vehicles},
        "dprime": {(node, 0, vehicle): 1 for vehicle, node in initial_positions.items()},
        "vehicles_init": dict(initial_positions),
        "e_v": e_v,
        "service_kind": service_kind,
        "service_resource_demands": service_resource_demands,
        "service_node": {rec["id"]: rec["node"] for rec in active_needs},
        "enable_service_payload_constraints": bool(enable_service_payload_constraints),
        "service_payload_resource": SERVICE_PAYLOAD_RESOURCE,
        "customer_received_resource": CUSTOMER_RECEIVED_RESOURCE,
        "service_payload_policy": service_payload_policy,
        "service_payload_refill_mode": (
            "none"
            if service_payload_policy == "initial_full_payload"
            else "instantaneous_refill_at_depot_departure"
        ),
        "service_payload_delivery_step": "finish",
        "service_payload_capacity_kg": {vehicle: float(service_payload_capacity_kg) for vehicle in vehicles},
        "initial_service_payload_kg": {vehicle: payload_initial for vehicle in vehicles},
        "depot_service_payload_inventory_kg": {
            "DEPOT_170W": float(depot_service_payload_inventory_kg)
        },
        "service_payload_depot_nodes": ["DEPOT_170W"],
    }
    sets = {
        "N": nodes,
        "A": arcs,
        "T": times,
        "V": vehicles,
        "S": services,
        "K_C": k_c,
        "K_I": k_i,
        "K_tools": k_tools,
        "V_serv": list(vehicles),
        "V_depot": [],
        "N_c": customers,
        "N_p": ["DEPOT_170W"],
        "N_e": [],
        "Q": trajectory_types,
    }
    meta = {
        "scenario_id": "sarton_ch4_shortterm_visible",
        "source": "Sarton du Jonchay dissertation Chapter 4, visible-node reconstruction",
        "reported_reference": {
            "revenues_usd": 65_000_000.0,
            "operating_cost_usd": 46_500_000.0,
        },
        "time": {
            "dt_days": DT_DAYS,
            "planning_horizon_steps": PLANNING_HORIZON_STEPS,
            "analysis_horizon_steps": int(horizon_steps),
            "service_interval_steps": SERVICE_INTERVAL_STEPS,
            "spaceflight_steps_n": N_SPACE_STEPS,
            "require_service_completion": bool(require_service_completion),
        },
        "figure_theta_deg": FIGURE_THETA_DEG,
        "route_model": route_model,
        "route_resource_aliases": {
            "vehicle_bipropellant_kg": "canonical_route_table.propellant_kg_at_2100kg",
            "service_payload_kg": "reconstructed customer refueling payload carried by servicer",
        },
        "limitations": [
            "Visible-node reconstruction, not the original Sarton computational dataset.",
            "Canonical routes use CPN/Z3 route opportunity rows derived from visible Figure 4.10 longitude approximations.",
            "Station-keeping initial-condition service remains outside the short-term mandatory comparison set by default.",
            "Rev4.2 service payload quantities are reconstructed assumptions, not stated source-table values.",
        ],
    }
    return {"sets": sets, "params": params, "meta": meta}
