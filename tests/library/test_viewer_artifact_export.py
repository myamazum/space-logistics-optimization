from __future__ import annotations

import json
from pathlib import Path

from space_logistics_optimization.artifacts.export import build_milp_result_bundle
from space_logistics_optimization.artifacts.viewer import build_milp_viewer_artifact
from space_logistics_optimization.cli.export_viewer_artifact import (
    main as export_viewer_main,
)

FIXTURE = Path("tests/fixtures/sarton_ch4_rev5_payload100_refill")


def _bundle():
    candidate = json.loads(
        (
            FIXTURE / "candidates" / "mandatory4_payload100_refill_candidate_v4.json"
        ).read_text()
    )
    objective = json.loads((FIXTURE / "solve" / "objective_breakdown.json").read_text())
    solve_result = json.loads((FIXTURE / "solve" / "solve_result.json").read_text())
    return build_milp_result_bundle(
        case_id="sarton_ch4_rev5_payload100_refill",
        scenario_id="sarton_ch4_visible_labeled_8_geo",
        candidate=candidate,
        objective=objective,
        solve_result=solve_result,
        raw_paths={},
    )


def test_build_milp_viewer_artifact_exposes_objective_and_actions() -> None:
    artifact = build_milp_viewer_artifact(
        _bundle(), cpnz3_check={"verified": True, "smt_status": "SAT"}
    )

    assert artifact["schema_version"] == "space_logistics.milp_viewer_artifact.v1"
    assert artifact["evaluation_function"]["owner"] == "MILP"
    assert artifact["score_coverage"]["cpnz3_optimizes_objective"] is False
    assert artifact["scores"]["milp_solver_objective_usd"] is not None
    assert (
        artifact["scores"]["cpnz3_verified_candidate_eval_usd"]
        == artifact["scores"]["milp_solver_objective_usd"]
    )
    assert artifact["route_actions"]
    assert artifact["service_actions"]
    assert artifact["solution_space"]["milp_candidate_score_usd"] is None
    resource_model = artifact["resource_model"]
    commodities = {row["resource_key"]: row for row in resource_model["commodities"]}
    assert resource_model["parking_node_ids"] == ["DEPOT_170W"]
    assert resource_model["wet_mass_dependency_included"] is False
    assert commodities["propellant"]["semantic_name"] == "vehicle_bipropellant_kg"
    assert commodities["propellant"]["milp_depot_transfer"] == "not_modeled"
    assert (
        commodities["service_payload_kg"]["semantic_name"]
        == "customer_monopropellant_kg"
    )
    assert commodities["service_payload_kg"]["milp_depot_transfer"] == "enabled"
    assert commodities["service_payload_kg"]["depot_inventory_kg"] == {
        "DEPOT_170W": 10000.0
    }
    assert commodities["service_payload_kg"]["vehicle_capacity_kg"]["S1"] == 300.0


def test_build_milp_viewer_artifact_maps_divergence_summary_scores() -> None:
    artifact = build_milp_viewer_artifact(
        _bundle(),
        enumeration_summary={
            "schema_version": "sarton_ch4_divergence_analysis.v1",
            "blocking_policy": "route_support+service_start",
            "exclude_milp_candidate": True,
            "exhausted": False,
            "enumeration_exhausted": False,
            "witness_count_is_lower_bound": True,
            "witness_count": 1,
            "objective_contract": "sarton_ch4_action_profit_usd.v1",
            "score_unit": "USD",
            "candidate_action_score_usd": 44155756.05,
            "candidate_full_milp_objective_usd": 36893756.05,
            "max_observed_action_score_usd": 27554882.6,
            "best_action_score_usd": 27554882.6,
            "unique_route_support_count": 1,
            "unique_service_start_count": 1,
            "full_milp_objective_comparable": False,
        },
    )

    assert artifact["action_score_contract"]["contract_id"] == "sarton_ch4_action_profit_usd.v1"
    assert artifact["action_score_contract"]["full_milp_objective_comparable"] is False
    assert artifact["scores"]["cpnz3_max_observed_action_score_usd"] == 27554882.6
    assert artifact["scores"]["cpnz3_best_enumerated_eval_usd"] == 27554882.6
    assert artifact["scores"]["gap_milp_minus_best_enumerated_usd"] is None
    solution = artifact["solution_space"]
    assert solution["max_observed_eval_usd"] == 27554882.6
    assert solution["best_eval_usd"] == 27554882.6
    assert solution["milp_candidate_score_usd"] == 44155756.05
    assert solution["score_gap_milp_minus_best_usd"] == 16600873.449999996
    assert solution["score_gap_milp_minus_max_observed_usd"] == 16600873.449999996
    assert solution["action_score_loss_vs_milp_candidate_usd"] == 16600873.449999996
    assert solution["forward_problem_regret_usd"] == 16600873.449999996
    assert "forward feasible witness" in solution["comparison_basis"]
    assert solution["route_diversity"] == 1
    assert solution["service_order_diversity"] == 1
    assert solution["milp_candidate_in_enumerated_set"] is False
    assert solution["full_milp_objective_comparable"] is False
    assert solution["witness_count_is_lower_bound"] is True
    assert solution["enumeration_exhausted"] is False
    assert solution["objective_contract"] == "sarton_ch4_action_profit_usd.v1"
    assert solution["score_unit"] == "USD"


def test_export_viewer_artifact_cli(tmp_path: Path) -> None:
    bundle_path = tmp_path / "milp_bundle.json"
    out_path = tmp_path / "viewer_artifact.json"
    bundle_path.write_text(
        json.dumps(_bundle().model_dump(mode="json")), encoding="utf-8"
    )

    rc = export_viewer_main(
        ["--milp-bundle", str(bundle_path), "--output", str(out_path)]
    )

    assert rc == 0
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == "space_logistics.milp_viewer_artifact.v1"
