"""Canonical viewer-artifact builder for the Sarton Ch.4 comparison outputs.

The SLO visualization stack owns MILP accounting and legacy figures.  This
module converts those outputs into the same renderer-neutral contract served by
cpn-z3 so the viewer can compare MILP optimization values with CPN-Z3
verification/post-scoring without reading solver-specific JSON directly.
"""

from __future__ import annotations

from typing import Any

from space_logistics_optimization.status_contract import build_v7_status_contract

SCHEMA_VERSION = "viewer.sarton_ch4_comparison.v2"
EVALUATION_FUNCTION_ID = "sarton_ch4_shortterm_profit.v1"
EVALUATION_DEFINITION = (
    "service_revenue - route_cost - service_delay_cost - supported_operating_cost_terms. "
    "MILP maximizes this expression; CPN-Z3 values are post-evaluations of verified or enumerated witnesses."
)


def build_viewer_artifact(
    summary: dict[str, Any], *, source_artifacts: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Build the canonical viewer artifact from a Sarton Ch.4 summary dict."""

    milp = summary.get("milp") if isinstance(summary.get("milp"), dict) else {}
    cpn_z3 = summary.get("cpn_z3") if isinstance(summary.get("cpn_z3"), dict) else {}
    agreement = (
        summary.get("agreement") if isinstance(summary.get("agreement"), dict) else {}
    )
    scenario = (
        summary.get("scenario") if isinstance(summary.get("scenario"), dict) else {}
    )
    objective_components = [
        row for row in summary.get("objective_components", []) if isinstance(row, dict)
    ]
    exact_verified = bool(agreement.get("candidate_verified_by_cpn_z3"))
    milp_score = _as_float(milp.get("profit_usd"))
    if milp_score is None:
        milp_score = _as_float(milp.get("objective_value"))
    reconstructed_score = _profit_component(objective_components)
    if reconstructed_score is None:
        reconstructed_score = milp_score
    verified_score = reconstructed_score if exact_verified else None

    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": summary.get("case_id"),
        "scenario_id": str(
            summary.get("scenario_id") or "sarton_ch4_visible_labeled_8_geo"
        ),
        "title": str(
            summary.get("title")
            or "Sarton Ch.4 visible/labeled 8-GEO MILP / CPN-Z3 comparison"
        ),
        "status": "PASS" if exact_verified else "INCOMPLETE_MISSING_ARTIFACTS",
        "status_contract": build_v7_status_contract(
            "PASS" if exact_verified else "INCOMPLETE_MISSING_ARTIFACTS"
        ),
        "claim_boundary": dict(summary.get("claim_boundary") or {}),
        "scope": "visible/labeled 8-GEO short-term operational scheduling reconstruction",
        "dt_days": _as_float(scenario.get("dt_days")),
        "primary_view": "vehicle_time_gantt",
        "methods": [
            {
                "method": "MILP",
                "role": "optimizer",
                "status": milp.get("status"),
                "objective_usd": milp_score,
                "selected_service_count": milp.get("selected_service_count"),
                "selected_route_count": milp.get("selected_route_count"),
            },
            {
                "method": "CPN-Z3",
                "role": "bounded formal verifier / witness enumerator",
                "status": cpn_z3.get("smt_status"),
                "verified": cpn_z3.get("verified"),
                "fixed_service_count": cpn_z3.get("fixed_service_count"),
                "fixed_route_count": cpn_z3.get("fixed_route_count"),
            },
        ],
        "evaluation_function": {
            "function_id": EVALUATION_FUNCTION_ID,
            "sense": "maximize",
            "unit": "USD",
            "owner": "MILP",
            "definition": EVALUATION_DEFINITION,
            "supported_terms": [
                str(row.get("component"))
                for row in objective_components
                if row.get("component")
            ],
            "notes": [
                "Free-witness values use a separate action-level contract, not the full MILP objective or an SMT optimization objective.",
                "SLO emits this artifact for compatibility with the cpn-z3 viewer contract.",
            ],
        },
        "action_score_contract": {
            "contract_id": "sarton_ch4_action_profit_usd.v1",
            "unit": "USD",
            "sense": "maximize",
            "definition": "service_revenue - service_delay_cost - route_cost",
            "full_milp_objective_comparable": False,
        },
        "scores": {
            "milp_solver_objective_usd": milp_score,
            "milp_reconstructed_eval_usd": reconstructed_score,
            "cpnz3_verified_candidate_eval_usd": verified_score,
            "cpnz3_max_observed_action_score_usd": None,
            "cpnz3_best_enumerated_eval_usd": None,
            "gap_milp_minus_verified_cpnz3_usd": _delta(
                reconstructed_score, verified_score
            ),
            "gap_milp_minus_best_enumerated_usd": None,
            "score_identity_basis": "fixed MILP candidate verified by CPN-Z3"
            if verified_score is not None
            else "not established",
        },
        "score_coverage": {
            "full_milp_objective_reconstructed": reconstructed_score is not None,
            "action_terms_supported": True,
            "route_cost_terms_supported": _has_component(
                objective_components, "route_cost"
            ),
            "service_revenue_terms_supported": _has_component(
                objective_components, "revenue"
            ),
            "service_delay_terms_supported": _has_component(
                objective_components, "delay_cost"
            ),
            "resource_terms_supported": cpn_z3.get("verified") is True,
            "long_horizon_terms_supported": False,
            "cpnz3_optimizes_objective": False,
            "unsupported_terms": [] if reconstructed_score is not None else ["profit"],
            "notes": [
                "MILP objective values come from the SLO objective breakdown.",
                "CPN-Z3 values are displayed only as post-evaluations of fixed or enumerated witnesses.",
            ],
        },
        "solution_space": {
            "status": "NOT_MEASURED",
            "block_key": None,
            "witness_count": None,
            "exhausted": None,
            "count_label": "not measured",
            "route_diversity": None,
            "service_order_diversity": None,
            "vehicle_assignment_diversity": None,
            "max_observed_eval_usd": None,
            "best_eval_usd": None,
            "median_eval_usd": None,
            "worst_eval_usd": None,
            "milp_candidate_score_usd": None,
            "score_gap_milp_minus_max_observed_usd": None,
            "score_gap_milp_minus_best_usd": None,
            "action_score_loss_vs_milp_candidate_usd": None,
            "forward_problem_regret_usd": None,
            "comparison_basis": "MILP inverse optimization vs CPN-Z3 forward feasibility; relaxed CPN-Z3 enumeration was not measured.",
            "claim_policy": "CPN-Z3 does not optimize the MILP objective in this viewer path.",
            "milp_candidate_in_enumerated_set": None,
            "notes": [
                "SLO visualization does not run CPN-Z3 enumeration.",
                "Use the CPN-Z3 sequential enumeration API to populate exact/lower-bound witness-space counts.",
            ],
        },
        "route_actions": _route_actions(summary),
        "service_actions": _service_actions(summary),
        "objective_components": objective_components,
        "routes": list(summary.get("route_assignments") or []),
        "services": list(summary.get("service_assignments") or []),
        "action_set_comparison": {
            "candidate_verified_by_cpn_z3": agreement.get(
                "candidate_verified_by_cpn_z3"
            ),
            "fixed_route_count_matches": agreement.get("fixed_route_count_matches"),
            "fixed_service_count_matches": agreement.get("fixed_service_count_matches"),
            "claim_label": "fixed candidate verified"
            if exact_verified
            else "verification incomplete",
        },
        "consistency": {
            "cpnz3_smt_status_sat": cpn_z3.get("smt_status") == "SAT",
            "cpnz3_verified": cpn_z3.get("verified"),
            "route_count_match": agreement.get("fixed_route_count_matches"),
            "service_count_match": agreement.get("fixed_service_count_matches"),
            "exact_route_service_action_set_verified": exact_verified,
        },
        "panels": _panel_specs(summary),
        "figures": dict(summary.get("figures") or {}),
        "files": {},
        "source_artifacts": dict(source_artifacts or {}),
        "notes": list(summary.get("notes") or [])
        + [
            "Viewer artifact v2 is a renderer-neutral contract; legacy tables and figures remain available.",
            "The static GEO map is context; the vehicle-time panel is the primary schedule comparison view.",
        ],
    }


def _route_actions(summary: dict[str, Any]) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    for row in summary.get("route_assignments", []) or []:
        if not isinstance(row, dict):
            continue
        route_id = str(row.get("route_id") or "")
        actions.append(
            {
                "kind": "route",
                "action_id": route_id,
                "vehicle_id": row.get("vehicle_id"),
                "node_id": None,
                "src": row.get("src"),
                "dst": row.get("dst"),
                "service_kind": None,
                "start_step": row.get("start_step"),
                "finish_step": row.get("arrival_step"),
                "start_day": row.get("start_day"),
                "finish_day": row.get("arrival_day"),
                "duration_steps": row.get("duration_steps"),
                "cost_usd": _as_float(row.get("route_cost_usd")),
                "revenue_usd": None,
                "source": "MILP",
            }
        )
    return actions


def _service_actions(summary: dict[str, Any]) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    for row in summary.get("service_assignments", []) or []:
        if not isinstance(row, dict):
            continue
        actions.append(
            {
                "kind": "service",
                "action_id": str(row.get("service_id") or ""),
                "vehicle_id": row.get("vehicle_id"),
                "node_id": row.get("node_id"),
                "src": None,
                "dst": None,
                "service_kind": row.get("service_kind"),
                "start_step": row.get("start_step"),
                "finish_step": row.get("finish_step"),
                "start_day": row.get("start_day"),
                "finish_day": row.get("finish_day"),
                "duration_steps": row.get("duration_steps"),
                "cost_usd": None,
                "revenue_usd": _as_float(row.get("revenue_usd")),
                "source": "MILP",
            }
        )
    return actions


def _panel_specs(summary: dict[str, Any]) -> list[dict[str, Any]]:
    figures = summary.get("figures") if isinstance(summary.get("figures"), dict) else {}
    return [
        {
            "id": "vehicle_time_gantt",
            "title": "Vehicle-time schedule",
            "role": "primary",
            "data_key": "route_actions,service_actions",
            "figure_key": "service_gantt" if "service_gantt" in figures else None,
            "description": "Main temporal comparison view for transfers and services.",
        },
        {
            "id": "objective_score",
            "title": "MILP objective and CPN-Z3 post-score",
            "role": "primary",
            "data_key": "evaluation_function,scores,score_coverage",
            "figure_key": "objective_breakdown"
            if "objective_breakdown" in figures
            else None,
            "description": "Displays MILP objective values beside CPN-Z3 verification/post-score values.",
        },
        {
            "id": "scenario_map",
            "title": "Visible/labeled GEO context map",
            "role": "context",
            "data_key": "figures,claim_boundary",
            "figure_key": "route_network" if "route_network" in figures else None,
            "description": "Static GEO context map; not the primary schedule comparison view.",
        },
        {
            "id": "action_tuple_diff",
            "title": "MILP vs CPN-Z3 action tuple diff",
            "role": "diagnostic",
            "data_key": "action_set_comparison,route_actions,service_actions",
            "figure_key": None,
            "description": "Compares fixed route/service tuple counts and verification status.",
        },
        {
            "id": "solution_space",
            "title": "Bounded witness-space summary",
            "role": "optional",
            "data_key": "solution_space",
            "figure_key": None,
            "description": "Shows exact or lower-bound enumeration statistics when provided by CPN-Z3.",
        },
    ]


def _profit_component(rows: list[dict[str, Any]]) -> float | None:
    for name in ("profit", "primary_profit", "objective"):
        for row in rows:
            if row.get("component") != name:
                continue
            for key in ("usd", "signed_usd", "value_usd"):
                value = _as_float(row.get(key))
                if value is not None:
                    return value
    return None


def _has_component(rows: list[dict[str, Any]], name: str) -> bool:
    return any(row.get("component") == name for row in rows)


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _delta(lhs: float | None, rhs: float | None) -> float | None:
    if lhs is None or rhs is None:
        return None
    return lhs - rhs
