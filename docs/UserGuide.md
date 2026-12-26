# How To ｜ SLOを実行して結果を確かめる

[文書一覧](README.md) ｜ [APIの引数](api.md) ｜ [検証の範囲](verification.md)

## 1　インストールと版の確認

LinuxまたはWSLのbashで、SLOのルートから実行します。Python 3.12を例にします。隣に置く2つのソースは [固定した版](../requirements/cpn-source-lock.json) を取得してください。非公開リポジトリの読み取り権限が必要です。手順2と4だけならCPN-Z3は不要です。その場合は [READMEの最小環境](../README.md) を使います。

```bash
export GI_ROOT="$(cd ../gmcnf-interface && pwd)"
export CPN_ROOT="$(cd ../cpn-z3-solver-dev && pwd)"
git -C "$GI_ROOT" rev-parse HEAD
git -C "$CPN_ROOT" rev-parse HEAD
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -c requirements/verification-constraints.txt \
  "$GI_ROOT" "${CPN_ROOT}[smt]" -e '.[solver,verification]'
python -m pip check
```

2つのSHAを [COMPATIBILITY](../COMPATIBILITY.md) と照合します。バージョン番号が同じでも、経路係数や入力契約が変わる場合があります。`pip check` が通ったら次に進みます。

## 2　配送を期限までに完了できるか調べる

[同梱の入力例](../tests/library/test_gmcnf_v1_adapter.py) は時刻1に出発し、3に到着し、3から4までに5 kgを引き渡す計画です。ここでは完了条件だけを変えます。コード全体を `python -` の標準入力、または1つのPythonファイルで実行します。`run_path` は同梱の試験データを読むための処理です。利用者の入力がJSONなら `json.loads(Path("problem.json").read_text(encoding="utf-8"))` を `raw` に代入し、目標を上書きする部分を外します。

```python
from runpy import run_path
from gmcnf_interface import GmcnfProblem, compile_route_table
from space_logistics_optimization.adapters import compile_from_gmcnf
from space_logistics_optimization.milp.gmcnf_physics import solve_gmcnf_milp
from space_logistics_optimization.artifacts.gmcnf_trace import export_execution_trace
from space_logistics_optimization.artifacts.gmcnf_replay import replay_execution_trace

make_input = run_path("tests/library/test_gmcnf_v1_adapter.py")["physical_problem_payload"]
for d in (3, 4):
    raw = make_input()
    raw["verification"]["goals"] = [
        {"kind": "service_completed", "service_id": "deliver_payload", "step": d}
    ]
    p = GmcnfProblem.model_validate(raw)
    bundle = compile_from_gmcnf(p, compile_route_table(p))
    result = solve_gmcnf_milp(bundle, solver="pyscipopt")
    print(d, result.optimality_claim, result.objective_value)
    if result.optimality_claim in ("feasible", "optimal"):
        trace = export_execution_trace(result, bundle=bundle)
        fixed = solve_gmcnf_milp(bundle, candidate_actions=trace.actions, solver="pyscipopt")
        print("fixed", fixed.optimality_claim, fixed.objective_value)
        checked = export_execution_trace(fixed, bundle=bundle)
        report = replay_execution_trace(checked, bundle=bundle, expected_actions=trace.actions)
        print([(level.level, level.status) for level in report.levels])
        assert all(level.status == "pass" for level in report.levels)
```

| 完了期限 | 自由探索 | 選択した行動を固定して再計算 | 根拠 |
| --- | --- | --- | --- |
| 3 | `infeasible`、値なし | 実施しない | 到着時点では引き渡しが未完了 |
| 4 | `optimal`、990 | `feasible`、990。L0～L4すべて `pass` | 完了時刻4を含み、収入1,000から経路費10を引く |

自由探索の履歴を1本だけ既定モードで再生すると、L5は比較相手が足りず `fail` です。上の例は実際に再計算した固定候補を照合しています。L5が必要な場合は [APIの比較条件](api.md) に従います。

## 3　Sarton第4章の短い例を解く

CPN-Z3が管理する経路機会表を使います。試験用の抜粋CSVとは収録する経路が異なります。

```bash
export SARTON_CH4_ROUTE_TABLE="$CPN_ROOT/config/v4/sarton/canonical/sarton_ch4_route_opportunities.csv"
test -s "$SARTON_CH4_ROUTE_TABLE"
```

```python
from space_logistics_optimization.datasets.sarton_ch4 import build_visible_labeled_8geo_dataset
from space_logistics_optimization.milp import solve_oos_milp

data = build_visible_labeled_8geo_dataset(
    architecture="distributed", payload_capacity_kg=100.0,
    refill_policy="initial_empty_depot_departure_refill", horizon_steps=12,
)
result = solve_oos_milp(data, solver="pyscipopt", time_limit_s=10)
print(result.status, result.objective_value, len(result.selected_services))
```

指定版での参考出力は `optimal 6783648.55 1` です。時間制限で停止した場合は終了状態を先に確認します。12ステップは動作確認用です。従来の100 kg補給条件の比較には `horizon_steps=62` を使い、サービス窓や終了条件も揃えます。8機は顧客衛星の数であり、サービス実施件数ではありません。

## 4　保存済みの結果を比較用JSONに変換する

ここでは手順3の計算結果を使わず、リポジトリに保存された4サービスの例を読みます。既存ファイルを残したい場合は出力先を変えます。

```bash
base=tests/fixtures/sarton_ch4_rev5_payload100_refill
mkdir -p verification-output
slopt-export-milp-bundle \
  --candidate-json "$base/candidates/mandatory4_payload100_refill_candidate_v4.json" \
  --objective-json "$base/solve/objective_breakdown.json" \
  --solve-result-json "$base/solve/solve_result.json" \
  --output verification-output/bundle.json
slopt-export-viewer-artifact \
  --milp-bundle verification-output/bundle.json \
  --output verification-output/viewer.json
```

`bundle.json` は経路5件、サービス4件を含みます。`viewer.json` は表示用で、CPN-Z3による新たな検証は行いません。列挙結果がない場合、共通の行動評価額は `null` のままです。

## 5　回帰試験を実行する

```bash
python -m pytest -q tests/library tests/artifacts tests/solver
python scripts/run_verification.py --cpn "$CPN_ROOT" --out verification-output
```

前者はローカル試験です。後者は統合試験とSartonの動作確認も実行します。`slo-verification.json` の `status`、`required`、`executed` と `slo.xml` の各試験の結果を確認します。試験数だけで合否を判断しません。

| 症状 | 最初に確かめること |
| --- | --- |
| `FileNotFoundError` | 経路表のパス、読み取り権限、環境変数を設定したシェル |
| `ValueError` | 入力の型、目標時刻、候補のID・出発・到着、変換前後の重複項目 |
| `infeasible` | [期限式T4](theory.md)、出発時の燃料、稼働中に予約した在庫。目標を一つずつ変えて再計算する |
| `unknown`・ソルバー例外 | `termination_condition`、制限時間、ソルバーの利用可否。実行不能と集計しない |
| 入力のハッシュが一致しない | 対象コミットと作業ツリーの差分を調べ、対応する版で再生成する |

原版の汎用ミッション計画を実行する場合は [upstream統合記録](upstream-dev-integration.md) の別環境を使います。研究用配布物の作成手順は [REPRODUCE](../REPRODUCE.md) にあります。

## 6　原版の汎用ミッション計画を扱う場合

原版の [導入手順](upstream/README.md) に従い、指定したソルバーが利用できる別環境で実行します。まず [機体設計を固定する例](../tests/test_opt_w_fixed_sc_design.py) で `RuntimeSettings` と使用ソルバーを照合し、次に [区分線形近似と分解の例](../tests/test_cvx_ncvx_decomposition.py) を試します。

```bash
PYTHONPATH="$PWD/src:$PWD" python -m pytest -q tests/test_opt_w_fixed_sc_design.py
PYTHONPATH="$PWD/src:$PWD" python -m pytest -q tests/test_cvx_ncvx_decomposition.py
```

これらは原版環境向けの手順です。SLOの必須試験には含まれません。固定設計の試験はIMLEOを参照値と相対許容誤差 `1e-4` で比較します。分解では目的値に加えて設計変数も照合します。対応する式は [T7](theory.md)、関数の戻り値は [原版API](api.md) に示します。
