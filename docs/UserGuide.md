# 使い方（How-to guide）

[文書一覧](README.md) ｜ [APIの引数](api.md) ｜ [検証の範囲](verification.md)

## 1　インストールとバージョンの確認

LinuxまたはWSL（Windows Subsystem for Linux）のbashを使用します。Python 3.12での手順を示します。SLOと同じ親ディレクトリに、`gmcnf-interface` とCPN-Z3の [指定コミット](../requirements/cpn-source-lock.json) のソースコードを取得してください。各非公開リポジトリの読み取り権限が必要です。手順2と4のみを実行する場合は、[READMEのインストール手順](../README.md) の環境で十分です。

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

両リポジトリのコミットハッシュを [Compatibility](../COMPATIBILITY.md) の記載と照合します。パッケージのバージョン番号が同じ場合でも、燃料消費量の係数や入力の仕様が異なることがあります。`pip check` で依存関係の問題がないことを確認してください。

## 2　配送を期限までに完了できるか調べる

[同梱の入力例](../tests/library/test_gmcnf_v1_adapter.py) では、宇宙機は時刻1に出発し、時刻3に到着します。時刻3から4までに5 kgの物資を引き渡します（1ステップは1日）。完了期限を3または4に変更し、実行可能性を比較します。以下のコードをSLOのルートディレクトリでPythonファイルとして実行してください。`run_path` を用いて試験用の入力を読み込んでいます。独自のJSONファイルを使用する場合は、`json` および `pathlib.Path` をインポートし、`json.loads(Path("problem.json").read_text(encoding="utf-8"))` で入力を読み込み、`verification.goals` を上書きする処理と期限の比較ループを除いてください。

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
| 4 | `optimal`、990 USD | `feasible`、990 USD。L0～L4すべて `pass` | 完了時刻4を含み、収入1,000 USDから経路の利用費用10 USDを引く |

計画を固定せずに得た実行履歴を1件だけ既定のモードで検証した場合、比較する履歴が不足するため、L5は `fail` になります。上の例では、MILPで選択した行動を固定して再び解き、その履歴に対してL0～L4を検証しています。MILPとCPN-Z3の履歴を比較する場合は [APIの履歴検証](api.md) を参照してください。

## 3　Sarton du Jonchayの第4章に基づく例を実行する

CPN-Z3が管理する経路候補表を使用します。SLOに同梱されている試験用CSVには、経路候補の一部のみが収録されています。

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

指定コミットの実行環境での出力例は `optimal 6783648.55 1`（終了状態、目的関数値［USD］、選択されたサービス数）です。制限時間に達した場合は終了状態を確認してから結果を解釈してください。12ステップは動作確認用の計画期間です。従来の100 kg補給条件の比較では `horizon_steps=62` を使用し、サービスの開始可能時間帯や終了条件もそろえてください。シナリオには8機の顧客衛星が含まれます。

## 4　保存済みの結果を比較用JSONに変換する

ここでは手順3の計算結果を使わず、リポジトリに保存されている、4件のサービスを実施する計画を読み込みます。既存ファイルを残したい場合は出力先を変えます。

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

`bundle.json` には選択した経路5件とサービス4件が含まれます。`viewer.json` は可視化用のデータです。この変換ではCPN-Z3による新たな検証は実施しません。CPN-Z3の列挙結果に基づく比較用の利益が未提供の場合、対応するフィールドは `null` になります。

## 5　回帰試験を実行する

```bash
python -m pytest -q tests/library tests/artifacts tests/solver
python scripts/run_verification.py --cpn "$CPN_ROOT" --out verification-output
```

前者はパッケージ内の試験です。後者はCPN-Z3との統合試験およびSartonのシナリオによる動作確認も実行します。`slo-verification.json` の `status`、`required`、`executed` と `slo.xml` の各試験の結果を確認します。試験数だけで合否を判断しません。

| 症状 | 最初に確かめること |
| --- | --- |
| `FileNotFoundError` | 経路候補表のパス、読み取り権限、環境変数を設定したシェル |
| `ValueError` | 入力の型、目標を判定する時刻、候補のID・出発・到着、変換前後の重複項目 |
| `infeasible` | [期限式T4](theory.md)、出発時の推進剤量、サービス実行中に確保する必要がある在庫。目標を一つずつ変更して再計算する |
| `unknown`・ソルバー例外 | `termination_condition`、制限時間、ソルバーの利用可否。実行可能解が存在しないと判断しない |
| 入力のハッシュが一致しない | 対象コミットと作業ツリーを確認し、同一のソースコードと入力から再生成する |

upstreamの汎用ミッション計画を実行する場合は [upstream統合記録](upstream-dev-integration.md) の別環境を使います。研究用配布物の作成手順は [REPRODUCE](../REPRODUCE.md) にあります。

## 6　upstreamの汎用ミッション計画を扱う場合

upstreamの [導入手順](upstream/README.md) に従い、指定したソルバーが利用できる別環境で実行します。まず [機体設計を固定する例](../tests/test_opt_w_fixed_sc_design.py) で `RuntimeSettings` と使用ソルバーを照合し、次に [区分線形近似と分解の例](../tests/test_cvx_ncvx_decomposition.py) を試します。

```bash
PYTHONPATH="$PWD/src:$PWD" python -m pytest -q tests/test_opt_w_fixed_sc_design.py
PYTHONPATH="$PWD/src:$PWD" python -m pytest -q tests/test_cvx_ncvx_decomposition.py
```

これらはupstreamの環境向けの手順です。SLOの必須試験には含まれません。固定設計の試験はIMLEOを参照値と相対許容誤差 `1e-4` で比較します。分解では目的値に加えて設計変数も照合します。対応する式は [T7](theory.md)、関数の戻り値は [upstreamのAPI](api.md) に示します。
