from __future__ import annotations

import json
from pathlib import Path

import pytest

from space_logistics_optimization.artifacts.export import build_milp_result_bundle


REPO_ROOT = Path(__file__).resolve().parents[2]


def _valid_inputs() -> tuple[dict, dict, dict]:
    case_root = REPO_ROOT / "tests" / "fixtures" / "sarton_ch4_rev5_payload100_refill"
    candidate = json.loads((case_root / "candidates" / "mandatory4_payload100_refill_candidate_v4.json").read_text(encoding="utf-8"))
    objective = json.loads((case_root / "solve" / "objective_breakdown.json").read_text(encoding="utf-8"))
    solve_result = json.loads((case_root / "solve" / "solve_result.json").read_text(encoding="utf-8"))
    return candidate, objective, solve_result


def test_milp_bundle_validation_accepts_valid_candidate() -> None:
    candidate, objective, solve_result = _valid_inputs()

    bundle = build_milp_result_bundle(
        case_id="sarton_ch4_rev5_payload100_refill",
        scenario_id="sarton_ch4_visible_labeled_8_geo",
        candidate=candidate,
        objective=objective,
        solve_result=solve_result,
    )

    assert len(bundle.selected_routes) == 5
    assert len(bundle.selected_services) == 4


def test_milp_bundle_validation_rejects_empty_action_set() -> None:
    candidate, objective, solve_result = _valid_inputs()
    candidate = {**candidate, "selected_routes": [], "selected_services": []}

    with pytest.raises(ValueError, match="non-empty selected_routes"):
        build_milp_result_bundle(
            case_id="sarton_ch4_rev5_payload100_refill",
            scenario_id="sarton_ch4_visible_labeled_8_geo",
            candidate=candidate,
            objective=objective,
            solve_result=solve_result,
        )


def test_milp_bundle_validation_allows_empty_action_set_only_when_explicit() -> None:
    candidate, objective, solve_result = _valid_inputs()
    candidate = {**candidate, "selected_routes": [], "selected_services": [], "diagnostics": {}}

    bundle = build_milp_result_bundle(
        case_id="synthetic",
        scenario_id="synthetic",
        candidate=candidate,
        objective=objective,
        solve_result=solve_result,
        allow_empty_action_set=True,
    )

    assert bundle.selected_routes == []
    assert bundle.selected_services == []
