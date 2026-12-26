"""CLI for exporting a MilpResultBundle from existing MILP artifacts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from space_logistics_optimization.artifacts.export import build_milp_result_bundle, export_milp_result_bundle
from space_logistics_optimization.reproducibility import sha256_file


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-json", type=Path, required=True)
    parser.add_argument("--objective-json", type=Path, required=True)
    parser.add_argument("--solve-result-json", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--scenario",
        "--scenario-json",
        dest="scenario_path",
        type=Path,
        default=None,
    )
    parser.add_argument("--route-table", type=Path, default=None)
    parser.add_argument("--objective-contract-json", type=Path, default=None)
    parser.add_argument("--case-id", default="sarton_ch4_rev5_payload100_refill")
    parser.add_argument("--scenario-id", default="sarton_ch4_visible_labeled_8_geo")
    parser.add_argument("--dt-days", type=float, default=2.0)
    parser.add_argument("--planning-horizon-days", type=float, default=100.0)
    parser.add_argument("--allow-empty-action-set", action="store_true", help="Allow zero selected routes/services for synthetic tests.")
    parser.add_argument("--evaluation-function-id", default="sarton_ch4_shortterm_profit.v1")
    parser.add_argument("--objective-sense", default="maximize", choices=("maximize", "minimize"))
    parser.add_argument("--objective-unit", default="USD")
    return parser.parse_args()


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    args = parse_args()
    objective = load_json(args.objective_json)
    objective.setdefault("function_id", args.evaluation_function_id)
    objective.setdefault("sense", args.objective_sense)
    objective.setdefault("unit", args.objective_unit)
    bundle = build_milp_result_bundle(
        case_id=args.case_id,
        scenario_id=args.scenario_id,
        candidate=load_json(args.candidate_json),
        objective=objective,
        solve_result=load_json(args.solve_result_json),
        dt_days=args.dt_days,
        planning_horizon_days=args.planning_horizon_days,
        allow_empty_action_set=args.allow_empty_action_set,
        raw_paths={
            "candidate": str(args.candidate_json),
            "objective": str(args.objective_json),
            "solve_result": str(args.solve_result_json),
        },
        reproducibility={
            "scenario_sha256": sha256_file(args.scenario_path),
            "milp_candidate_sha256": sha256_file(args.candidate_json),
            "route_table_sha256": sha256_file(args.route_table),
            "objective_contract_sha256": sha256_file(
                args.objective_contract_json
            ),
            "objective_breakdown_sha256": sha256_file(args.objective_json),
            "solve_result_sha256": sha256_file(args.solve_result_json),
            "action_score_contract_id": "sarton_ch4_action_profit_usd.v1",
        },
    )
    output = export_milp_result_bundle(bundle, args.output)
    print(json.dumps({"bundle": str(output), "route_count": len(bundle.selected_routes), "service_count": len(bundle.selected_services)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
