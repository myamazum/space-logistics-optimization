# tests/test_gmcnf_oos_ch6.py
import pytest
import pyomo.environ as pyo

# PYTHONPATH=src pytest で実行することを想定
from src import gmcnf_oos
from data import dataset_usecase3_small

@pytest.fixture(scope="module")
def ch6_small_model():
    """Pyomoモデルに小規模な第6章データセットを適用したフィクスチャ"""
    data = dataset_usecase3_small.dataset()
    model = gmcnf_oos.build_model(data)
    return model

def test_ch6_variables_exist(ch6_small_model):
    """第6章特有の変数が存在し、ドメインが正しいことを確認"""
    model = ch6_small_model
    assert hasattr(model, "launch")
    assert isinstance(model.launch, pyo.Var)
    assert model.launch.domain is pyo.Binary

    assert hasattr(model, "fleet")
    assert isinstance(model.fleet, pyo.Var)
    assert model.fleet.domain is pyo.NonNegativeIntegers

    assert hasattr(model, "depot_active")
    assert isinstance(model.depot_active, pyo.Var)
    assert model.depot_active.domain is pyo.Binary

def test_ch6_constraints_exist(ch6_small_model):
    """第6章特有の制約が生成されていることを確認"""
    model = ch6_small_model
    assert hasattr(model, "FleetBalance")
    assert isinstance(model.FleetBalance, pyo.Constraint)
    assert len(model.FleetBalance) > 0

    assert hasattr(model, "FleetPresenceLink")
    assert isinstance(model.FleetPresenceLink, pyo.Constraint)
    assert len(model.FleetPresenceLink) > 0

    assert hasattr(model, "DepotActivation")
    assert isinstance(model.DepotActivation, pyo.Constraint)
    assert len(model.DepotActivation) > 0

def test_ch6_objective_components_exist(ch6_small_model):
    """第6章の経済性パラメータが目的関数に含まれていることを確認"""
    model = ch6_small_model
    assert hasattr(model, "J_launch_t")
    assert isinstance(model.J_launch_t, pyo.Expression)

    assert hasattr(model, "J_depot_t")
    assert isinstance(model.J_depot_t, pyo.Expression)

    obj_rule_str = str(model.OBJ.rule.expr)
    assert "value_salvage" in obj_rule_str or "J_salvage" in obj_rule_str

@pytest.mark.solver
def test_ch6_solvable_smoke_test(ch6_small_model):
    """小規模モデルが基本的なソルバーで解けることを確認するスモークテスト"""
    solver = pyo.SolverFactory('glpk')
    if not solver.available():
        pytest.skip("Solver 'glpk' not available for smoke test.")

    results = solver.solve(ch6_small_model, tee=False)
    assert results.solver.termination_condition in [pyo.TerminationCondition.optimal, pyo.TerminationCondition.feasible]
    obj_val = pyo.value(ch6_small_model.OBJ, exception=False)
    assert obj_val is not None and isinstance(obj_val, (int, float))