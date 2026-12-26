from __future__ import annotations

import json
from pathlib import Path

from space_logistics_optimization.cli.export_milp_bundle import main


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_cli_export_milp_bundle(tmp_path: Path, monkeypatch) -> None:
    case_root = REPO_ROOT / "tests" / "fixtures" / "sarton_ch4_rev5_payload100_refill"
    output = tmp_path / "milp_result_bundle.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "slopt-export-milp-bundle",
            "--candidate-json",
            str(case_root / "candidates" / "mandatory4_payload100_refill_candidate_v4.json"),
            "--objective-json",
            str(case_root / "solve" / "objective_breakdown.json"),
            "--solve-result-json",
            str(case_root / "solve" / "solve_result.json"),
            "--output",
            str(output),
            "--evaluation-function-id",
            "sarton_ch4_shortterm_profit.v1",
            "--objective-sense",
            "maximize",
            "--objective-unit",
            "USD",
        ],
    )

    assert main() == 0
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["schema_version"] == "space_logistics.milp_result_bundle.v1"
    assert payload["case_id"] == "sarton_ch4_rev5_payload100_refill"
    assert payload["objective"]["function_id"] == "sarton_ch4_shortterm_profit.v1"
    assert payload["objective"]["sense"] == "maximize"
    assert payload["objective"]["unit"] == "USD"

