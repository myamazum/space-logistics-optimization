from __future__ import annotations

import json
from pathlib import Path

from space_logistics_optimization.artifacts.export import build_milp_result_bundle, export_milp_result_bundle
from space_logistics_optimization.core.schemas import MilpResultBundle


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_export_milp_result_bundle(tmp_path: Path) -> None:
    case_root = REPO_ROOT / "tests" / "fixtures" / "sarton_ch4_rev5_payload100_refill"
    candidate = json.loads((case_root / "candidates" / "mandatory4_payload100_refill_candidate_v4.json").read_text(encoding="utf-8"))
    objective = json.loads((case_root / "solve" / "objective_breakdown.json").read_text(encoding="utf-8"))
    solve_result = json.loads((case_root / "solve" / "solve_result.json").read_text(encoding="utf-8"))

    bundle = build_milp_result_bundle(
        case_id="sarton_ch4_rev5_payload100_refill",
        scenario_id="sarton_ch4_visible_labeled_8_geo",
        candidate=candidate,
        objective=objective,
        solve_result=solve_result,
    )
    output = export_milp_result_bundle(bundle, tmp_path / "bundle.json")
    loaded = MilpResultBundle.model_validate_json(output.read_text(encoding="utf-8"))

    assert loaded.schema_version == "space_logistics.milp_result_bundle.v1"
    assert len(loaded.selected_routes) == 5
    assert len(loaded.selected_services) == 4
    assert loaded.producer["tool"] == "space-logistics-optimization"
    assert loaded.objective.function_id == "sarton_ch4_shortterm_profit.v1"
    assert loaded.objective.sense == "maximize"
    assert loaded.objective.unit == "USD"
    assert loaded.objective.coverage["cpnz3_optimizes_objective"] is False
    assert loaded.reproducibility["solver_name"] == "pyscipopt"
    assert "route_table_sha256" in loaded.reproducibility
