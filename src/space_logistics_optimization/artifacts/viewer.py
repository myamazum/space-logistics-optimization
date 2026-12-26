"""Build viewer-facing MILP artifacts for Sarton Ch.4 comparison.

The SLO package owns the MILP optimization output.  This module exports that
output in the same conceptual shape expected by the CPN-Z3 viewer: objective
function metadata, objective scores, route/service action rows, and optional
solution-space post-score summaries supplied by CPN-Z3 enumeration.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from space_logistics_optimization.core.schemas import MilpResultBundle

EVALUATION_FUNCTION_ID = "sarton_ch4_shortterm_profit.v1"
EVALUATION_DEFINITION = (
    "service_revenue - route_cost - service_delay_cost - supported_operating_cost_terms"
)
ACTION_SCORE_CONTRACT_ID = "sarton_ch4_action_profit_usd.v1"
ACTION_SCORE_DEFINITION = "service_revenue - service_delay_cost - route_cost"


def build_milp_viewer_artifact(
    bundle: MilpResultBundle | dict[str, Any],
    *,
    cpnz3_check: dict[str, Any] | None = None,
    enumeration_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a renderer-neutral MILP artifact for the comparison viewer."""

    model = (
        bundle
        if isinstance(bundle, MilpResultBundle)
        else MilpResultBundle.model_validate(bundle)
    )
    enumeration = _normalize_enumeration_summary(enumeration_summary)
    objective = (
        float(model.objective.objective_usd)
        if model.objective.objective_usd is not None
        else None
    )
    cpnz3_score = _verified_candidate_score(objective, cpnz3_check)
    best_enum = _enum_value(
        enumeration,
        "max_observed_action_score_usd",
        "best_post_score_usd",
        "best_eval_usd",
    )
    enum_is_full_objective_comparable = bool(
        enumeration and enumeration.get("full_milp_objective_comparable")
    )
    return {
        "schema_version": "space_logistics.milp_viewer_artifact.v1",
        "case_id": model.case_id,
        "scenario_id": model.scenario_id,
        "dt_days": model.dt_days,
        "planning_horizon_days": model.planning_horizon_days,
        "evaluation_function": {
            "function_id": EVALUATION_FUNCTION_ID,
            "sense": "maximize",
            "unit": "USD",
            "owner": "MILP",
            "definition": EVALUATION_DEFINITION,
            "supported_terms": sorted(model.objective.components_usd.keys()),
            "notes": [
                "MILP owns this score definition.",
                "Free-witness values use the separate action-score contract and are not the full MILP objective.",
            ],
        },
        "action_score_contract": {
            "contract_id": ACTION_SCORE_CONTRACT_ID,
            "unit": "USD",
            "sense": "maximize",
            "definition": ACTION_SCORE_DEFINITION,
            "full_milp_objective_comparable": False,
        },
        "scores": {
            "milp_solver_objective_usd": objective,
            "milp_reconstructed_eval_usd": objective,
            "cpnz3_verified_candidate_eval_usd": cpnz3_score,
            "cpnz3_max_observed_action_score_usd": best_enum,
            "cpnz3_best_enumerated_eval_usd": best_enum,
            "gap_milp_minus_verified_cpnz3_usd": _delta(objective, cpnz3_score),
            "gap_milp_minus_best_enumerated_usd": _delta(objective, best_enum)
            if enum_is_full_objective_comparable
            else None,
        },
        "score_coverage": {
            "full_milp_objective_reconstructed": objective is not None,
            "action_terms_supported": True,
            "route_cost_terms_supported": "route_cost"
            in model.objective.components_usd,
            "service_revenue_terms_supported": "revenue"
            in model.objective.components_usd,
            "service_delay_terms_supported": bool(
                model.objective.service_delay_cost_usd
            )
            or "delay_cost" in model.objective.components_usd,
            "resource_terms_supported": bool(
                cpnz3_check and cpnz3_check.get("verified")
            ),
            "long_horizon_terms_supported": False,
            "cpnz3_optimizes_objective": False,
        },
        "objective_components": _objective_components(model),
        "route_actions": [_route_action(row) for row in model.selected_routes],
        "service_actions": [_service_action(row) for row in model.selected_services],
        "solution_space": _solution_space(enumeration),
        "resource_model": _resource_model(model),
        "producer": dict(model.producer),
        "raw_paths": dict(model.raw_paths),
    }


def export_milp_viewer_artifact(
    artifact: dict[str, Any], output_path: str | Path
) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(artifact, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return path


def _verified_candidate_score(
    objective: float | None, cpnz3_check: dict[str, Any] | None
) -> float | None:
    if not cpnz3_check:
        return None
    if (
        cpnz3_check.get("verified") is True
        or str(cpnz3_check.get("smt_status", "")).upper() == "SAT"
    ):
        explicit = _optional_float(
            cpnz3_check.get("milp_objective_eval_usd")
            or cpnz3_check.get("objective_usd")
        )
        return explicit if explicit is not None else objective
    return None


def _objective_components(model: MilpResultBundle) -> list[dict[str, Any]]:
    rows = []
    for component, value in sorted(model.objective.components_usd.items()):
        rows.append(
            {
                "component": component,
                "milp_usd": float(value),
                "cpnz3_usd": None,
                "role": _component_role(component),
            }
        )
    return rows


def _route_action(row: Any) -> dict[str, Any]:
    return {
        "kind": "route",
        "action_id": row.route_id,
        "vehicle_id": row.vehicle_id,
        "src": row.src,
        "dst": row.dst,
        "start_step": row.start_step,
        "finish_step": row.arrival_step,
        "start_day": row.start_day,
        "finish_day": row.arrival_day,
        "duration_steps": row.duration_steps,
        "cost_usd": row.route_cost_usd,
        "source": "MILP",
    }


def _service_action(row: Any) -> dict[str, Any]:
    return {
        "kind": "service",
        "action_id": row.service_id,
        "vehicle_id": row.vehicle_id,
        "node_id": row.node_id,
        "service_kind": row.service_kind,
        "start_step": row.start_step,
        "finish_step": row.finish_step,
        "start_day": row.start_day,
        "finish_day": row.finish_day,
        "duration_steps": row.duration_steps,
        "revenue_usd": row.revenue_usd,
        "source": "MILP",
    }


def _resource_model(model: MilpResultBundle) -> dict[str, Any]:
    metadata = (
        model.dataset_metadata if isinstance(model.dataset_metadata, dict) else {}
    )
    constraints = metadata.get("commodity_constraints")
    constraints = constraints if isinstance(constraints, dict) else {}
    payload_status = str(constraints.get("status", "")).lower()
    payload_refill_mode = str(constraints.get("refill_mode", "none")).lower()
    payload_transfer_enabled = (
        payload_status == "constraint_enabled" and payload_refill_mode != "none"
    )
    payload_capacities = _float_map(constraints.get("service_payload_capacity_kg"))
    payload_initial = _float_map(constraints.get("initial_service_payload_kg"))
    payload_depot_inventory = _float_map(
        constraints.get("depot_service_payload_inventory_kg")
    )
    depot_ids = list(
        dict.fromkeys(
            [
                *payload_depot_inventory.keys(),
                *[
                    node_id
                    for row in model.selected_routes
                    for node_id in (row.src, row.dst)
                    if str(node_id).startswith("DEPOT_")
                ],
            ]
        )
    )
    delivered_values = sorted(
        {
            float(row.delivered_propellant_kg)
            for row in model.selected_services
            if row.delivered_propellant_kg is not None
        }
    )
    payload_per_service = delivered_values[0] if len(delivered_values) == 1 else None
    payload_capacity = _single_map_value(payload_capacities)

    return {
        "model_revision": "Rev7.7",
        "parking_node_ids": depot_ids,
        "parking_node_role": "Orbital location or slot where vehicles and facilities rendezvous.",
        "depot_role": "Facility located at a parking node that stores and transfers commodities.",
        "commodities": [
            {
                "resource_key": "propellant",
                "semantic_name": "vehicle_bipropellant_kg",
                "display_name": "Vehicle bipropellant",
                "purpose": "High-thrust servicer orbital transfers",
                "vehicle_tank": "propulsion tank",
                "depot_inventory_kg": {},
                "vehicle_capacity_kg": {},
                "vehicle_initial_load_kg": {},
                "route_consumed": any(
                    row.propellant_kg is not None and float(row.propellant_kg) > 0
                    for row in model.selected_routes
                ),
                "customer_delivery_enabled": False,
                "cpnz3_depot_transfer": "unknown",
                "milp_depot_transfer": "not_modeled",
                "sarton_depot_transfer": "enabled",
                "implementation_note": (
                    "MILP routes carry fixed propellant-consumption values, but no vehicle propulsion-tank or "
                    "depot-bipropellant balance is connected."
                ),
            },
            {
                "resource_key": "service_payload_kg",
                "semantic_name": "customer_monopropellant_kg",
                "display_name": "Customer monopropellant",
                "purpose": "Refueling payload delivered to customer satellites",
                "vehicle_tank": "payload tank",
                "depot_inventory_kg": payload_depot_inventory,
                "vehicle_capacity_kg": payload_capacities,
                "vehicle_initial_load_kg": payload_initial,
                "route_consumed": False,
                "customer_delivery_enabled": any(
                    row.delivered_propellant_kg is not None
                    and float(row.delivered_propellant_kg) > 0
                    for row in model.selected_services
                ),
                "cpnz3_depot_transfer": "unknown",
                "milp_depot_transfer": "enabled"
                if payload_transfer_enabled
                else "not_modeled",
                "sarton_depot_transfer": "enabled",
                "implementation_note": (
                    "The MILP payload constraint loads the payload tank at depot departure, decrements depot "
                    "inventory, and delivers the commodity to customers at service completion."
                ),
            },
        ],
        "route_consumption_model": "fixed_precomputed_per_route",
        "wet_mass_dependency_included": False,
        "route_consumption_note": (
            "Route propellant consumption is precomputed at a reference mass. Capacity sweeps require route-cost "
            "recalculation for a mass-dependent publication result."
        ),
        "current_implementation_summary": (
            "The MILP connects customer monopropellant depot loading; vehicle bipropellant depot refill is not modeled."
        ),
        "experiment_modes": [
            {
                "experiment_id": "A",
                "title": "Tank enlargement only",
                "parking_refill_enabled": False,
                "vehicle_bipropellant_capacity_sweep_kg": [
                    1000.0,
                    1100.0,
                    1250.0,
                    1500.0,
                ],
                "customer_monopropellant_per_service_kg": payload_per_service,
                "customer_monopropellant_capacity_kg": payload_capacity,
                "isolates": "Servicer propulsion-tank enlargement",
                "readiness": (
                    "Fixed-route-consumption sensitivity only; recompute route consumption for mass-dependent results."
                ),
            },
            {
                "experiment_id": "B",
                "title": "Tank enlargement plus depot refill",
                "parking_refill_enabled": True,
                "vehicle_bipropellant_capacity_sweep_kg": [
                    1000.0,
                    1100.0,
                    1250.0,
                    1500.0,
                ],
                "customer_monopropellant_per_service_kg": payload_per_service,
                "customer_monopropellant_capacity_kg": payload_capacity,
                "isolates": "Sustained operation enabled by finite depot bipropellant inventory",
                "readiness": "Requires vehicle-bipropellant depot-transfer constraints in the MILP model.",
            },
        ],
    }


def _float_map(value: Any) -> dict[str, float]:
    if not isinstance(value, dict):
        return {}
    return {
        str(key): numeric
        for key, raw in value.items()
        if (numeric := _optional_float(raw)) is not None
    }


def _single_map_value(values: dict[str, float]) -> float | None:
    unique = sorted(set(values.values()))
    return unique[0] if len(unique) == 1 else None


def _solution_space(summary: dict[str, Any] | None) -> dict[str, Any]:
    if not summary:
        return {
            "status": "NOT_MEASURED",
            "count_label": "not measured",
            "milp_candidate_score_usd": None,
            "comparison_basis": "MILP inverse optimization vs CPN-Z3 forward feasibility; relaxed CPN-Z3 enumeration was not measured.",
            "claim_policy": "CPN-Z3 does not optimize the MILP objective in this viewer path.",
            "notes": [
                "No CPN-Z3 enumeration summary was provided to the MILP viewer exporter."
            ],
        }
    exhausted = summary.get(
        "enumeration_exhausted", summary.get("exhausted")
    ) is True
    count = _optional_int(summary.get("witness_count"))
    candidate_score = _enum_value(
        summary, "milp_candidate_score_usd", "candidate_action_score_usd"
    )
    best_score = _enum_value(
        summary,
        "max_observed_action_score_usd",
        "best_post_score_usd",
        "best_eval_usd",
    )
    score_gap = _enum_value(summary, "score_gap_milp_minus_best_usd")
    if score_gap is None:
        score_gap = _delta(candidate_score, best_score)
    action_loss = _enum_value(
        summary, "action_score_loss_vs_milp_candidate_usd", "forward_problem_regret_usd"
    )
    if action_loss is None:
        action_loss = score_gap
    return {
        "status": "EXACT" if exhausted else "LOWER_BOUND",
        "block_key": summary.get("block_key") or summary.get("blocking_policy"),
        "witness_count": count,
        "exhausted": exhausted,
        "count_label": "not measured"
        if count is None
        else f"{count}{' exact' if exhausted else '+'}",
        "route_diversity": _optional_int(summary.get("route_diversity")),
        "service_order_diversity": _optional_int(
            summary.get("service_order_diversity")
        ),
        "vehicle_assignment_diversity": _optional_int(
            summary.get("vehicle_assignment_diversity")
        ),
        "max_observed_eval_usd": best_score,
        "best_eval_usd": best_score,
        "median_eval_usd": _enum_value(
            summary, "median_post_score_usd", "median_eval_usd"
        ),
        "worst_eval_usd": _enum_value(
            summary, "worst_post_score_usd", "worst_eval_usd"
        ),
        "milp_candidate_score_usd": candidate_score,
        "score_gap_milp_minus_max_observed_usd": score_gap,
        "score_gap_milp_minus_best_usd": score_gap,
        "action_score_loss_vs_milp_candidate_usd": action_loss,
        "forward_problem_regret_usd": action_loss,
        "comparison_basis": summary.get("comparison_basis")
        or "CPN-Z3 forward feasible witness action score vs MILP inverse-optimization candidate action score",
        "claim_policy": summary.get("claim_policy")
        or (
            "Positive loss means the CPN-Z3 forward witness is worse than the MILP candidate under the action-score basis; "
            "CPN-Z3 is not reported as optimizing the MILP objective."
        ),
        "milp_candidate_in_enumerated_set": summary.get(
            "milp_candidate_in_enumerated_set"
        ),
        "witness_count_is_lower_bound": bool(
            summary.get("witness_count_is_lower_bound", not exhausted)
        ),
        "enumeration_exhausted": exhausted,
        "max_observed_action_score_usd": best_score,
        "objective_contract": summary.get("objective_contract"),
        "score_unit": summary.get("score_unit"),
        "full_milp_objective_comparable": summary.get(
            "full_milp_objective_comparable"
        )
        is True,
        "notes": [
            "Counts are exact only when exhausted=true.",
            "Relaxed divergence action scores measure CPN-Z3 forward-witness loss/regret unless full_milp_objective_comparable=true.",
        ],
    }


def _component_role(component: str) -> str:
    lowered = component.lower()
    if lowered in {"profit", "primary_profit", "objective"}:
        return "total"
    if "cost" in lowered or "penalty" in lowered:
        return "cost"
    return "benefit"


def _enum_value(summary: dict[str, Any] | None, *keys: str) -> float | None:
    if not summary:
        return None
    for key in keys:
        value = _optional_float(summary.get(key))
        if value is not None:
            return value
    return None


def _normalize_enumeration_summary(
    summary: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not summary:
        return None
    if summary.get("schema_version") != "sarton_ch4_divergence_analysis.v1":
        return dict(summary)
    if (
        summary.get("score_unit") != "USD"
        or summary.get("objective_contract") != ACTION_SCORE_CONTRACT_ID
    ):
        return None
    candidate_score = _optional_float(summary.get("candidate_action_score_usd"))
    best_score = _optional_float(
        summary.get(
            "max_observed_action_score_usd",
            summary.get("best_action_score_usd"),
        )
    )
    explicit_gap = _optional_float(
        summary.get(
            "score_gap_milp_minus_max_observed_usd",
            summary.get("score_gap_milp_minus_best_usd"),
        )
    )
    gap = (
        explicit_gap
        if explicit_gap is not None
        else _delta(candidate_score, best_score)
    )
    exclude_candidate = summary.get("exclude_milp_candidate")
    if "milp_candidate_in_enumerated_set" in summary:
        candidate_in_set = summary.get("milp_candidate_in_enumerated_set")
    elif exclude_candidate is True:
        candidate_in_set = False
    else:
        candidate_in_set = None
    exhausted = summary.get(
        "enumeration_exhausted", summary.get("exhausted")
    ) is True
    lower_bound = summary.get("witness_count_is_lower_bound")
    if lower_bound is None:
        lower_bound = not exhausted
    return {
        "case_id": summary.get("case_id") or summary.get("scenario_id"),
        "blocking_policy": summary.get("blocking_policy"),
        "witness_count": summary.get("witness_count"),
        "exhausted": exhausted,
        "enumeration_exhausted": exhausted,
        "witness_count_is_lower_bound": bool(lower_bound),
        "max_observed_action_score_usd": best_score,
        "best_post_score_usd": best_score,
        "median_post_score_usd": _optional_float(
            summary.get("median_action_score_usd")
        ),
        "worst_post_score_usd": _optional_float(summary.get("worst_action_score_usd")),
        "milp_candidate_score_usd": candidate_score,
        "score_gap_milp_minus_max_observed_usd": gap,
        "score_gap_milp_minus_best_usd": gap,
        "action_score_loss_vs_milp_candidate_usd": gap,
        "forward_problem_regret_usd": gap,
        "comparison_basis": "CPN-Z3 forward feasible witness action score vs MILP inverse-optimization candidate action score",
        "claim_policy": (
            "Positive loss means the CPN-Z3 forward witness is worse than the MILP candidate under the action-score basis; "
            "this is not a MILP-objective improvement claim."
        ),
        "route_diversity": summary.get("unique_route_support_count"),
        "service_order_diversity": summary.get("unique_service_start_count"),
        "milp_candidate_in_enumerated_set": candidate_in_set,
        "objective_contract": ACTION_SCORE_CONTRACT_ID,
        "score_unit": "USD",
        "full_milp_objective_comparable": summary.get(
            "full_milp_objective_comparable"
        )
        is True,
        "source_schema_version": summary.get("schema_version"),
    }


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _delta(lhs: float | None, rhs: float | None) -> float | None:
    if lhs is None or rhs is None:
        return None
    return lhs - rhs
