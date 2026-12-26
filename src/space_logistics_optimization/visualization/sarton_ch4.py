#!/usr/bin/env python3
"""Generate Rev5 comparison tables and matplotlib figures for Sarton Ch.4.

The script is intentionally independent of the MILP solver.  It consumes the
JSON artifacts already produced by the Rev4 Sarton visible-node pipeline:

* a MILP candidate JSON with ``selected_services`` and ``selected_routes``;
* a MILP objective breakdown JSON;
* an optional CPN-Z3 fixed-candidate check JSON.

It writes CSV/JSON/Markdown summaries and publication-draft PNG figures.  The
figures are deliberately simple matplotlib outputs so that they can be reused
from notebooks and paper build scripts without a GUI backend.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from space_logistics_optimization.visualization.viewer_artifact import build_viewer_artifact


DEFAULT_DT_DAYS = 2.0
SCENARIO_ID = "sarton_ch4_visible_labeled_8_geo"


@dataclass(frozen=True)
class VisualArtifactIndex:
    output_dir: Path
    summary_json: Path
    summary_markdown: Path
    tables: dict[str, Path]
    figures: dict[str, Path]


def _matplotlib():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyArrowPatch, Rectangle

    return plt, FancyArrowPatch, Rectangle

# Longitudes reconstructed from the Sarton Ch.4 visible-node figure.  They are
# used for the paper-style GEO-ring route overview, not for optimization.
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

OBJECTIVE_LABELS = {
    "revenue": "Revenue",
    "launch_cost": "Launch cost",
    "pdm_cost": "PDM cost",
    "delay_cost": "Delay cost",
    "depot_operating_cost": "Depot operating cost",
    "servicer_operating_cost": "Servicer operating cost",
    "route_cost": "Route cost",
    "route_tiebreaker_penalty": "Route tie-break penalty",
    "primary_profit": "Primary profit",
    "profit": "Profit",
}

COST_COMPONENTS = {
    "launch_cost",
    "pdm_cost",
    "delay_cost",
    "depot_operating_cost",
    "servicer_operating_cost",
    "route_cost",
    "route_tiebreaker_penalty",
}


def load_json(path: str | Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    payload_path = Path(path)
    if not payload_path.exists():
        raise FileNotFoundError(payload_path)
    return json.loads(payload_path.read_text(encoding="utf-8"))


def write_json(path: str | Path, payload: dict[str, Any]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_csv(path: str | Path, rows: Iterable[dict[str, Any]], fieldnames: list[str]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def service_rows(candidate: dict[str, Any], *, dt_days: float = DEFAULT_DT_DAYS) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for raw in candidate.get("selected_services", []) or []:
        start_step = int(raw.get("start_step", raw.get("tau", 0)))
        finish_step = int(raw.get("finish_step", start_step + int(raw.get("duration_steps", 0))))
        duration_steps = int(raw.get("duration_steps", max(0, finish_step - start_step + 1)))
        kind = raw.get("service_kind") or str(raw.get("service_id", "")).split("_", 1)[0].lower()
        rows.append(
            {
                "service_id": str(raw.get("service_id", "")),
                "service_kind": kind,
                "node_id": str(raw.get("node_id", raw.get("node", ""))),
                "vehicle_id": str(raw.get("vehicle_id", raw.get("vehicle", ""))),
                "start_step": start_step,
                "finish_step": finish_step,
                "duration_steps": duration_steps,
                "start_day": start_step * dt_days,
                "finish_day": finish_step * dt_days,
                "duration_days": duration_steps * dt_days,
                "revenue_usd": safe_float(raw.get("revenue_usd")),
                "delivered_propellant_kg": raw.get("delivered_propellant_kg"),
            }
        )
    rows.sort(key=lambda row: (str(row["vehicle_id"]), int(row["start_step"]), str(row["service_id"])))
    return rows


def route_rows(candidate: dict[str, Any], *, dt_days: float = DEFAULT_DT_DAYS) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for raw in candidate.get("selected_routes", []) or candidate.get("route_starts", []) or []:
        start_step = int(raw.get("start_step", raw.get("t", 0)))
        duration_steps = int(raw.get("duration_steps", raw.get("duration", 0)))
        arrival_step = int(raw.get("arrival_step", start_step + duration_steps))
        rows.append(
            {
                "route_id": str(raw.get("route_id", raw.get("route", ""))),
                "vehicle_id": str(raw.get("vehicle_id", raw.get("vehicle", ""))),
                "src": str(raw.get("src", "")),
                "dst": str(raw.get("dst", "")),
                "start_step": start_step,
                "arrival_step": arrival_step,
                "duration_steps": duration_steps,
                "start_day": start_step * dt_days,
                "arrival_day": arrival_step * dt_days,
                "duration_days": duration_steps * dt_days,
                "route_cost_usd": safe_float(raw.get("route_cost_usd")),
                "propellant_kg": safe_float(raw.get("propellant_kg")),
            }
        )
    rows.sort(key=lambda row: (str(row["vehicle_id"]), int(row["start_step"]), str(row["route_id"])))
    return rows


def objective_rows(objective: dict[str, Any]) -> list[dict[str, Any]]:
    components = objective.get("components_usd") or {}
    rows: list[dict[str, Any]] = []
    for key, value in components.items():
        raw = safe_float(value)
        signed = -raw if key in COST_COMPONENTS else raw
        rows.append(
            {
                "component": key,
                "label": OBJECTIVE_LABELS.get(key, key.replace("_", " ").title()),
                "usd": raw,
                "signed_usd": signed,
                "usd_million": raw / 1_000_000.0,
                "signed_usd_million": signed / 1_000_000.0,
            }
        )
    order = [
        "revenue",
        "route_cost",
        "delay_cost",
        "servicer_operating_cost",
        "depot_operating_cost",
        "launch_cost",
        "pdm_cost",
        "route_tiebreaker_penalty",
        "primary_profit",
        "profit",
    ]
    order_index = {name: idx for idx, name in enumerate(order)}
    rows.sort(key=lambda row: order_index.get(str(row["component"]), 999))
    return rows


def route_cost_rows(routes: list[dict[str, Any]], objective: dict[str, Any]) -> list[dict[str, Any]]:
    by_vehicle = objective.get("route_cost_usd_by_vehicle") or {}
    if by_vehicle:
        return [
            {"vehicle_id": vehicle, "route_cost_usd": safe_float(cost), "route_cost_usd_million": safe_float(cost) / 1_000_000.0}
            for vehicle, cost in sorted(by_vehicle.items())
        ]
    totals: dict[str, float] = defaultdict(float)
    for row in routes:
        totals[str(row["vehicle_id"])] += safe_float(row.get("route_cost_usd"))
    return [
        {"vehicle_id": vehicle, "route_cost_usd": cost, "route_cost_usd_million": cost / 1_000_000.0}
        for vehicle, cost in sorted(totals.items())
    ]


def cpn_summary(check: dict[str, Any]) -> dict[str, Any]:
    if not check:
        return {
            "available": False,
            "smt_status": None,
            "verified": None,
            "fixed_route_count": None,
            "fixed_service_count": None,
            "stats": {},
        }
    return {
        "available": True,
        "smt_status": check.get("smt_status"),
        "verified": check.get("verified"),
        "check_mode": check.get("check_mode"),
        "fixed_route_count": check.get("fixed_route_count"),
        "fixed_service_count": check.get("fixed_service_count"),
        "fixed_transfer_count": check.get("fixed_transfer_count"),
        "fixed_self_arc_count": check.get("fixed_self_arc_count"),
        "errors": check.get("errors", []),
        "stats": dict(check.get("stats") or {}),
        "scenario_path": check.get("scenario_path"),
        "candidate_path": check.get("candidate_path"),
    }


def milp_summary(candidate: dict[str, Any], objective: dict[str, Any]) -> dict[str, Any]:
    solver = candidate.get("solver") if isinstance(candidate.get("solver"), dict) else {}
    components = objective.get("components_usd") or {}
    return {
        "status": candidate.get("status") or solver.get("status"),
        "solver": solver.get("solver") or candidate.get("solver_name"),
        "objective_value": safe_float(candidate.get("objective_value", objective.get("objective_value"))),
        "profit_usd": safe_float(components.get("profit", components.get("primary_profit", candidate.get("objective_value")))),
        "revenue_usd": safe_float(components.get("revenue")),
        "route_cost_usd": safe_float(components.get("route_cost")),
        "delay_cost_usd": safe_float(components.get("delay_cost")),
        "servicer_operating_cost_usd": safe_float(components.get("servicer_operating_cost")),
        "gap": solver.get("gap"),
        "solving_time_sec": solver.get("solving_time"),
        "nodes": solver.get("nodes"),
        "selected_service_count": len(candidate.get("selected_services", []) or []),
        "selected_route_count": len(candidate.get("selected_routes", []) or candidate.get("route_starts", []) or []),
    }


def _step_axis_label(dt_days: float) -> str:
    return f"day (step × {dt_days:g} days)"


def plot_service_gantt(rows: list[dict[str, Any]], output: Path, *, dt_days: float = DEFAULT_DT_DAYS) -> None:
    plt, _arrow, Rectangle = _matplotlib()
    if not rows:
        return
    vehicles = sorted({str(row["vehicle_id"]) for row in rows})
    vehicle_to_y = {vehicle: idx for idx, vehicle in enumerate(vehicles)}
    plt.figure(figsize=(10, max(3.4, 1.1 + 0.75 * len(vehicles))))
    ax = plt.gca()
    for row in rows:
        y = vehicle_to_y[str(row["vehicle_id"])]
        start = float(row["start_day"])
        duration = float(row["duration_days"])
        rect = Rectangle((start, y - 0.34), duration, 0.68, fill=False, linewidth=1.4)
        ax.add_patch(rect)
        label = f"{row['service_id']}\n{row['node_id']}"
        ax.text(start + duration / 2.0, y, label, ha="center", va="center", fontsize=8)
    ax.set_yticks(list(vehicle_to_y.values()), list(vehicle_to_y.keys()))
    ax.set_xlabel(_step_axis_label(dt_days))
    ax.set_ylabel("servicer")
    ax.set_title("Sarton Ch.4 8-GEO scenario: selected MILP service assignment")
    ax.set_ylim(-0.8, len(vehicles) - 0.2)
    ax.set_xlim(0, max(float(row["finish_day"]) for row in rows) + 4 * dt_days)
    ax.grid(True, axis="x", alpha=0.25)
    output.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(output, bbox_inches="tight", dpi=180)
    plt.close()


def plot_objective_breakdown(rows: list[dict[str, Any]], output: Path) -> None:
    plt, _arrow, _rectangle = _matplotlib()
    if not rows:
        return
    plot_rows = [row for row in rows if row["component"] not in {"primary_profit"}]
    labels = [str(row["label"]) for row in plot_rows]
    values = [safe_float(row.get("signed_usd_million")) for row in plot_rows]
    plt.figure(figsize=(11, 5.5))
    positions = list(range(len(plot_rows)))
    plt.bar(positions, values)
    plt.xticks(positions, labels, rotation=35, ha="right")
    plt.ylabel("USD [million], costs shown negative")
    plt.title("Sarton Ch.4 8-GEO scenario: MILP objective components")
    plt.axhline(0, linewidth=0.8)
    plt.grid(True, axis="y", alpha=0.25)
    output.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(output, bbox_inches="tight", dpi=180)
    plt.close()


def plot_route_cost_by_vehicle(rows: list[dict[str, Any]], output: Path) -> None:
    plt, _arrow, _rectangle = _matplotlib()
    if not rows:
        return
    labels = [str(row["vehicle_id"]) for row in rows]
    values = [safe_float(row["route_cost_usd_million"]) for row in rows]
    plt.figure(figsize=(7, 4.5))
    plt.bar(labels, values)
    plt.xlabel("servicer")
    plt.ylabel("route cost [USD million]")
    plt.title("Selected transfer route cost by servicer")
    plt.grid(True, axis="y", alpha=0.25)
    output.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(output, bbox_inches="tight", dpi=180)
    plt.close()


def plot_method_runtime(milp: dict[str, Any], cpn: dict[str, Any], output: Path) -> None:
    plt, _arrow, _rectangle = _matplotlib()
    rows = []
    if milp.get("solving_time_sec") is not None:
        rows.append(("MILP solve", safe_float(milp.get("solving_time_sec"))))
    cpn_stats = cpn.get("stats") or {}
    if cpn_stats.get("total_s") is not None:
        rows.append(("CPN-Z3 total", safe_float(cpn_stats.get("total_s"))))
    if cpn_stats.get("solve_s") is not None:
        rows.append(("CPN-Z3 SMT", safe_float(cpn_stats.get("solve_s"))))
    if not rows:
        return
    plt.figure(figsize=(7.5, 4.5))
    plt.bar([label for label, _ in rows], [value for _, value in rows])
    plt.ylabel("seconds")
    plt.title("MILP / CPN-Z3 runtime comparison")
    plt.grid(True, axis="y", alpha=0.25)
    output.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(output, bbox_inches="tight", dpi=180)
    plt.close()


def plot_model_size(cpn: dict[str, Any], output: Path) -> None:
    plt, _arrow, _rectangle = _matplotlib()
    stats = cpn.get("stats") or {}
    rows = [
        ("assertions", stats.get("assertions")),
        ("bool vars", stats.get("bool_vars")),
        ("real vars", stats.get("real_vars")),
        ("total vars", stats.get("total_vars")),
    ]
    rows = [(label, safe_float(value)) for label, value in rows if value is not None]
    if not rows:
        return
    plt.figure(figsize=(8, 4.5))
    plt.bar([label for label, _ in rows], [value for _, value in rows])
    plt.ylabel("count")
    plt.title("CPN-Z3 fixed-candidate model size")
    plt.grid(True, axis="y", alpha=0.25)
    output.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(output, bbox_inches="tight", dpi=180)
    plt.close()


def geo_positions(nodes: Iterable[str]) -> dict[str, tuple[float, float]]:
    import math

    positions: dict[str, tuple[float, float]] = {}
    for node in nodes:
        theta = math.radians(FIGURE_THETA_DEG.get(node, 0.0))
        positions[node] = (math.cos(theta), math.sin(theta))
    return positions


def plot_route_network(routes: list[dict[str, Any]], output: Path) -> None:
    plt, FancyArrowPatch, _rectangle = _matplotlib()
    nodes = sorted(set(FIGURE_THETA_DEG) | {str(route["src"]) for route in routes} | {str(route["dst"]) for route in routes})
    pos = geo_positions(nodes)
    plt.figure(figsize=(7.6, 7.6))
    ax = plt.gca()
    circle = plt.Circle((0, 0), 1.0, fill=False, linewidth=1.0, alpha=0.55)
    ax.add_patch(circle)
    for node, (x, y) in pos.items():
        ax.scatter([x], [y], s=24)
        ax.text(1.09 * x, 1.09 * y, node, ha="center", va="center", fontsize=8)
    for route in routes:
        src = str(route["src"])
        dst = str(route["dst"])
        if src not in pos or dst not in pos or src == dst:
            continue
        x1, y1 = pos[src]
        x2, y2 = pos[dst]
        arrow = FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="->", mutation_scale=10, linewidth=1.0, alpha=0.7)
        ax.add_patch(arrow)
    ax.set_title("Sarton Ch.4 8-GEO visible-node route support")
    ax.set_aspect("equal")
    ax.axis("off")
    output.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(output, bbox_inches="tight", dpi=180)
    plt.close()


def build_summary(
    *,
    candidate: dict[str, Any],
    objective: dict[str, Any],
    cpn_check: dict[str, Any],
    services: list[dict[str, Any]],
    routes: list[dict[str, Any]],
    objective_components: list[dict[str, Any]],
    route_costs: list[dict[str, Any]],
    figure_paths: dict[str, str],
) -> dict[str, Any]:
    milp = milp_summary(candidate, objective)
    cpn = cpn_summary(cpn_check)
    return {
        "schema_version": "sarton_ch4_rev5_comparison.v1",
        "scenario_id": SCENARIO_ID,
        "title": "Sarton Ch.4 visible/labeled 8-GEO MILP vs CPN-Z3 comparison",
        "claim_boundary": {
            "visible_labeled_8_geo_nodes": True,
            "ten_node_claim": False,
            "exact_sarton_private_dataset_reproduction": False,
            "milp_optimization": True,
            "cpnz3_fixed_candidate_verification": True,
            "cpnz3_free_search_optimality": False,
        },
        "milp": milp,
        "cpn_z3": cpn,
        "agreement": {
            "candidate_verified_by_cpn_z3": cpn.get("verified") is True and cpn.get("smt_status") == "SAT",
            "fixed_route_count_matches": cpn.get("fixed_route_count") in {None, milp.get("selected_route_count")},
            "fixed_service_count_matches": cpn.get("fixed_service_count") in {None, milp.get("selected_service_count")},
        },
        "scenario": {
            "dt_days": DEFAULT_DT_DAYS,
            "customer_node_count": 8,
            "depot_count": 1,
            "vehicle_count": 4,
            "service_count": len(services),
            "route_count": len(routes),
        },
        "objective_components": objective_components,
        "service_assignments": services,
        "route_assignments": routes,
        "route_cost_by_vehicle": route_costs,
        "figures": figure_paths,
        "notes": [
            "This is a visible-node reconstruction of Sarton Chapter 4, not the private source dataset.",
            "MILP is used as an optimizer; CPN-Z3 is used as a bounded formal verification and witness-projection backend.",
            "The two unlabeled visible blue nodes from the dissertation figure are not treated as solver customers in this 8-node comparison.",
        ],
    }


def write_markdown(path: Path, summary: dict[str, Any]) -> None:
    milp = summary["milp"]
    cpn = summary["cpn_z3"]
    lines = [
        "# Sarton Ch.4 Rev5 comparison summary",
        "",
        f"Scenario: `{summary['scenario_id']}`",
        "",
        "## Key results",
        "",
        f"- MILP status: `{milp.get('status')}`",
        f"- MILP profit/objective: `{milp.get('profit_usd'):.6f}` USD",
        f"- selected services / routes: `{milp.get('selected_service_count')}` / `{milp.get('selected_route_count')}`",
        f"- CPN-Z3 SMT status: `{cpn.get('smt_status')}`",
        f"- CPN-Z3 verified: `{cpn.get('verified')}`",
        f"- CPN-Z3 fixed services / routes: `{cpn.get('fixed_service_count')}` / `{cpn.get('fixed_route_count')}`",
        "",
        "## Claim boundary",
        "",
    ]
    for key, value in summary["claim_boundary"].items():
        lines.append(f"- `{key}`: `{value}`")
    lines.extend(["", "## Figures", ""])
    for key, value in summary.get("figures", {}).items():
        lines.append(f"- `{key}`: `{value}`")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def generate_artifacts(
    *,
    candidate_json: Path,
    objective_json: Path,
    cpn_check_json: Path | None,
    outdir: Path,
    viewer_bundle: Path | None = None,
    dt_days: float = DEFAULT_DT_DAYS,
) -> dict[str, Any]:
    candidate = load_json(candidate_json)
    objective = load_json(objective_json)
    cpn_check = load_json(cpn_check_json) if cpn_check_json is not None else {}

    services = service_rows(candidate, dt_days=dt_days)
    routes = route_rows(candidate, dt_days=dt_days)
    objective_components = objective_rows(objective)
    route_costs = route_cost_rows(routes, objective)

    tables_dir = outdir / "tables"
    figures_dir = outdir / "figures"
    tables_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)

    write_csv(
        tables_dir / "service_assignments.csv",
        services,
        [
            "service_id",
            "service_kind",
            "node_id",
            "vehicle_id",
            "start_step",
            "finish_step",
            "duration_steps",
            "start_day",
            "finish_day",
            "duration_days",
            "revenue_usd",
            "delivered_propellant_kg",
        ],
    )
    write_csv(
        tables_dir / "route_assignments.csv",
        routes,
        [
            "route_id",
            "vehicle_id",
            "src",
            "dst",
            "start_step",
            "arrival_step",
            "duration_steps",
            "start_day",
            "arrival_day",
            "duration_days",
            "route_cost_usd",
            "propellant_kg",
        ],
    )
    write_csv(
        tables_dir / "objective_components.csv",
        objective_components,
        ["component", "label", "usd", "signed_usd", "usd_million", "signed_usd_million"],
    )
    write_csv(
        tables_dir / "route_cost_by_vehicle.csv",
        route_costs,
        ["vehicle_id", "route_cost_usd", "route_cost_usd_million"],
    )

    figure_files = {
        "service_gantt": figures_dir / "service_gantt.png",
        "route_network": figures_dir / "route_network.png",
        "objective_breakdown": figures_dir / "objective_breakdown.png",
        "route_cost_by_vehicle": figures_dir / "route_cost_by_vehicle.png",
        "runtime_comparison": figures_dir / "runtime_comparison.png",
        "cpnz3_model_size": figures_dir / "cpnz3_model_size.png",
    }
    plot_service_gantt(services, figure_files["service_gantt"], dt_days=dt_days)
    plot_route_network(routes, figure_files["route_network"])
    plot_objective_breakdown(objective_components, figure_files["objective_breakdown"])
    plot_route_cost_by_vehicle(route_costs, figure_files["route_cost_by_vehicle"])

    # Build a partial summary before method-comparison figures.
    partial_summary = build_summary(
        candidate=candidate,
        objective=objective,
        cpn_check=cpn_check,
        services=services,
        routes=routes,
        objective_components=objective_components,
        route_costs=route_costs,
        figure_paths={},
    )
    plot_method_runtime(partial_summary["milp"], partial_summary["cpn_z3"], figure_files["runtime_comparison"])
    plot_model_size(partial_summary["cpn_z3"], figure_files["cpnz3_model_size"])

    figure_paths = {
        key: str(path.relative_to(outdir)) if path.exists() else ""
        for key, path in figure_files.items()
        if path.exists()
    }
    summary = build_summary(
        candidate=candidate,
        objective=objective,
        cpn_check=cpn_check,
        services=services,
        routes=routes,
        objective_components=objective_components,
        route_costs=route_costs,
        figure_paths=figure_paths,
    )
    source_artifacts = {
        "candidate_json": str(candidate_json),
        "objective_json": str(objective_json),
        "cpn_check_json": None if cpn_check_json is None else str(cpn_check_json),
    }
    viewer_artifact = build_viewer_artifact(summary, source_artifacts=source_artifacts)
    # Keep the legacy summary shape while exposing the canonical viewer contract.
    summary["viewer_artifact"] = viewer_artifact
    summary["evaluation"] = {
        "function": viewer_artifact["evaluation_function"],
        "scores": viewer_artifact["scores"],
        "coverage": viewer_artifact["score_coverage"],
    }
    summary["solution_space"] = viewer_artifact["solution_space"]
    write_json(outdir / "sarton_ch4_comparison_summary.json", summary)
    write_json(outdir / "viewer_artifact.json", viewer_artifact)
    write_markdown(outdir / "sarton_ch4_comparison_summary.md", summary)
    if viewer_bundle is not None:
        # Backward compatibility: --viewer-bundle continues to receive the summary.
        write_json(viewer_bundle, summary)
    return summary


def build_visual_artifacts(
    milp_bundle_path: Path,
    cpnz3_summary_path: Path,
    output_dir: Path,
) -> VisualArtifactIndex:
    """Build Sarton Ch.4 visual artifacts from package-level comparison inputs."""
    bundle = load_json(milp_bundle_path)
    cpn_summary_payload = load_json(cpnz3_summary_path)
    inputs_dir = output_dir / "inputs"
    inputs_dir.mkdir(parents=True, exist_ok=True)

    candidate_path = inputs_dir / "milp_candidate.from_bundle.json"
    objective_path = inputs_dir / "objective.from_bundle.json"
    cpn_check_path = inputs_dir / "cpnz3_check.from_summary.json"
    candidate = {
        "schema_version": "sarton_ch4_candidate_solution.from_bundle.v1",
        "selected_routes": bundle.get("selected_routes", []),
        "selected_services": bundle.get("selected_services", []),
        "solver": bundle.get("solver", {}),
        "objective_value": (bundle.get("solver") or {}).get("objective_value"),
    }
    cpn_check = {
        "smt_status": (cpn_summary_payload.get("action_set_comparison") or {}).get("cpnz3_smt_status"),
        "verified": (cpn_summary_payload.get("action_set_comparison") or {}).get("cpnz3_verified"),
        "fixed_route_count": len((cpn_summary_payload.get("action_set_comparison") or {}).get("cpnz3_fixed_route_ids") or []),
        "fixed_service_count": len((cpn_summary_payload.get("action_set_comparison") or {}).get("cpnz3_fixed_service_ids") or []),
        "stats": {},
    }
    write_json(candidate_path, candidate)
    write_json(objective_path, bundle.get("objective", {}))
    write_json(cpn_check_path, cpn_check)

    generate_artifacts(
        candidate_json=candidate_path,
        objective_json=objective_path,
        cpn_check_json=cpn_check_path,
        outdir=output_dir,
        dt_days=safe_float(bundle.get("dt_days"), DEFAULT_DT_DAYS),
    )
    return VisualArtifactIndex(
        output_dir=output_dir,
        summary_json=output_dir / "sarton_ch4_comparison_summary.json",
        summary_markdown=output_dir / "sarton_ch4_comparison_summary.md",
        tables={path.stem: path for path in sorted((output_dir / "tables").glob("*.csv"))},
        figures={path.stem: path for path in sorted((output_dir / "figures").glob("*.png"))},
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-json", type=Path, required=True)
    parser.add_argument("--objective-json", type=Path, required=True)
    parser.add_argument("--cpn-check-json", type=Path, default=None)
    parser.add_argument("--outdir", type=Path, default=Path("analysis/v5/sarton_ch4_comparison"))
    parser.add_argument("--viewer-bundle", type=Path, default=None)
    parser.add_argument("--dt-days", type=float, default=DEFAULT_DT_DAYS)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    summary = generate_artifacts(
        candidate_json=args.candidate_json,
        objective_json=args.objective_json,
        cpn_check_json=args.cpn_check_json,
        outdir=args.outdir,
        viewer_bundle=args.viewer_bundle,
        dt_days=args.dt_days,
    )
    print(json.dumps({"summary": str(args.outdir / "sarton_ch4_comparison_summary.json"), "milp": summary["milp"], "cpn_z3": summary["cpn_z3"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
