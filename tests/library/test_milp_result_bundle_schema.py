from __future__ import annotations

from space_logistics_optimization.core.schemas import MilpResultBundle


def test_milp_result_bundle_schema() -> None:
    bundle = MilpResultBundle(
        case_id="case",
        scenario_id="scenario",
        dt_days=2.0,
        producer={"tool": "space-logistics-optimization", "package_version": "0.1.0"},
        solver={"name": "scip", "solver": "scip", "status": "optimal"},
        objective={"objective_usd": 1.0, "components_usd": {"profit": 1.0}},
        selected_routes=[
            {"route_id": "R_A_TO_B_HT_4DAY_T001", "vehicle_id": "S1", "src": "A", "dst": "B", "start_step": 1}
        ],
        selected_services=[
            {"service_id": "INSPECTION_B", "vehicle_id": "S1", "node_id": "B", "start_step": 3}
        ],
    )

    assert bundle.schema_version == "space_logistics.milp_result_bundle.v1"
    assert bundle.selected_routes[0].src == "A"
    assert bundle.solver.name == "scip"
    assert bundle.objective.function_id == "sarton_ch4_shortterm_profit.v1"
    assert bundle.objective.sense == "maximize"
    assert bundle.objective.unit == "USD"
