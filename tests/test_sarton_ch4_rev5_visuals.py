from __future__ import annotations

import json
from pathlib import Path

from space_logistics_optimization.visualization.sarton_ch4 import generate_artifacts


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_sarton_ch4_rev5_visual_artifacts_from_existing_candidate(
    tmp_path: Path,
) -> None:
    candidate = (
        REPO_ROOT
        / "tests/fixtures/sarton_ch4_rev5_payload100_refill/candidates/mandatory4_payload100_refill_candidate_v4.json"
    )
    objective = (
        REPO_ROOT
        / "tests/fixtures/sarton_ch4_rev5_payload100_refill/solve/objective_breakdown.json"
    )
    cpn_check = tmp_path / "cpn_check.json"
    cpn_check.write_text(
        json.dumps(
            {
                "smt_status": "SAT",
                "verified": True,
                "check_mode": "exact_route_service",
                "fixed_route_count": 5,
                "fixed_service_count": 4,
                "stats": {
                    "assertions": 8261,
                    "bool_vars": 2277,
                    "real_vars": 2457,
                    "total_vars": 4734,
                    "solve_s": 0.04,
                    "total_s": 1.58,
                },
                "errors": [],
            }
        )
        + "\n",
        encoding="utf-8",
    )

    summary = generate_artifacts(
        candidate_json=candidate,
        objective_json=objective,
        cpn_check_json=cpn_check,
        outdir=tmp_path / "out",
    )

    assert summary["milp"]["selected_service_count"] == 4
    assert summary["milp"]["selected_route_count"] == 5
    assert summary["agreement"]["candidate_verified_by_cpn_z3"] is True
    assert summary["agreement"]["fixed_route_count_matches"] is True
    assert (tmp_path / "out/tables/service_assignments.csv").is_file()
    assert (tmp_path / "out/tables/route_assignments.csv").is_file()
    assert (tmp_path / "out/figures/service_gantt.png").is_file()
    assert (tmp_path / "out/figures/objective_breakdown.png").is_file()
    assert (tmp_path / "out/viewer_artifact.json").is_file()
    viewer_artifact = json.loads(
        (tmp_path / "out/viewer_artifact.json").read_text(encoding="utf-8")
    )
    assert viewer_artifact["schema_version"] == "viewer.sarton_ch4_comparison.v2"
    assert viewer_artifact["primary_view"] == "vehicle_time_gantt"
    assert viewer_artifact["evaluation_function"]["owner"] == "MILP"
    assert (
        viewer_artifact["action_score_contract"]["contract_id"]
        == "sarton_ch4_action_profit_usd.v1"
    )
    assert viewer_artifact["score_coverage"]["cpnz3_optimizes_objective"] is False
    assert viewer_artifact["scores"]["milp_solver_objective_usd"] is not None
    assert (
        viewer_artifact["scores"]["cpnz3_verified_candidate_eval_usd"]
        == viewer_artifact["scores"]["milp_reconstructed_eval_usd"]
    )
    assert viewer_artifact["solution_space"]["status"] == "NOT_MEASURED"
    assert viewer_artifact["solution_space"]["milp_candidate_score_usd"] is None
    assert summary["evaluation"]["scores"]["milp_solver_objective_usd"] is not None
    assert (tmp_path / "out/sarton_ch4_comparison_summary.json").is_file()
