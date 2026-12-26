# APIリファレンス（SLO 0.2.2）

[実行例](UserGuide.md) ｜ [実装](implementation.md) ｜ [入力の対応範囲](../COMPATIBILITY.md)

以下ではパッケージ名 `space_logistics_optimization.` を省略してモジュール名を記載します。たとえば `from space_logistics_optimization.milp.gmcnf_physics import solve_gmcnf_milp` と書きます。関数シグネチャ内の `*` より後のパラメータは、呼び出し時にキーワードで指定します。

## 1　GMCNFの入力変換

| `adapters` の関数 | 引数と戻り値 | 検査内容 |
| --- | --- | --- |
| `compile_from_gmcnf(problem, route_table)` | `gmcnf_interface.GmcnfProblem`、`RouteTable` → 辞書 `gmcnf.slo_compile_bundle.v1` | 適用範囲、入力と経路表、共通IRの対応 |
| `lower_to_current_slo(bundle)` | 上記の変換結果 → 辞書 `space_logistics.gmcnf_lowering.v1` | 正規化された入力、重複項目、ハッシュ、係数。返り値にはタプルのキーを含む |

問題の入力データは `GmcnfProblem.model_validate(raw)` で検証し、`gmcnf_interface.compile_route_table(problem)` で経路候補表を作成します。入力形式はv1 revision 2です。実行履歴の出力に必要なため、`compile_from_gmcnf` の戻り値を保持してください。

個数で扱う不可分の資産（整数資源）、システム全体に属する資源（`scope: global`）、宇宙機を必要としないサービス、経路移動中に移送量を決定する処理、サービスに対応付けられていない状態遷移は、このMILPモデルの適用範囲外です。

| `verification.goals` の `kind` | 主なキー | `step` の意味 |
| --- | --- | --- |
| `service_completed` | `service_id` | 完了期限 |
| `route_used` | `route_opportunity_id` または `route_id` | 当該経路候補の到着期限 |
| `vehicle_at` | `vehicle_id`、`node_id` | 所在の確認時刻 |
| `node_state` | `node_id`、`state` | 状態の確認時刻 |
| `resource_at_least`、`resource_at_most`、`resource_equals` | `scope`（`node` / `vehicle`）、`owner_id`、`commodity`、`quantity` | 量を評価する時刻 |

`step` は0から計画期間の終了時刻 $H$ までの整数です。指定を省略した場合は $H$ を使用します。`null`、真偽値、文字列、小数、範囲外の値は不正な入力として扱います。

## 2　MILPモデルの構築と計画の最適化

[`milp.gmcnf_physics`](../src/space_logistics_optimization/milp/gmcnf_physics.py)

```python
build_gmcnf_physical_model(bundle_or_lowered)
fix_gmcnf_candidate(model, actions, *, exact=True)
solve_gmcnf_milp(bundle_or_lowered, *, candidate_actions=None,
                 exact_candidate=True, solver="appsi_highs",
                 time_limit_s=None, mip_gap=0.0, random_seed=0, tee=False)
```

- `build_gmcnf_physical_model` はPyomoの `ConcreteModel` を返します。入力は元の変換結果またはSLOの変換済み辞書です。
- `fix_gmcnf_candidate` は指定されたモデルの行動選択変数と移送量を固定し、`None` を返します。異なる候補計画を検証する場合は、モデルを新しく構築してください。`solve_gmcnf_milp` はモデルを内部で構築する関数で、構築済みのモデルを受け取る引数はありません。
- `actions` には、行動を記述した辞書または対応する型のオブジェクトの列を指定します。経路は機体と経路候補、サービスは機体・サービス・開始時刻で指定します。移送量は `quantities` に記載します。サービス中の移送は対応する `attrs.transfer_index` と移送方向を明示できます。入力例は [候補試験](../tests/integration/test_candidate_contract.py) の `plan()` にあります。
- `time_limit_s` は秒、`random_seed` は乱数シード、`mip_gap` は相対MIPギャップの許容値です。適用される設定はソルバーによって異なります。`pyscipopt` を使用する場合は制限時間と乱数シードを設定しますが、`mip_gap` と `tee` は使用されません。

| 指定 | 変数の固定方法 | 実行可能解を得た場合の `optimality_claim` |
| --- | --- | --- |
| `candidate_actions=None` | 候補計画を固定せずに最適化 | 終了理由に応じ `optimal` または `feasible` |
| `candidate_actions=[]`、`exact_candidate=True` | 行動を一つも選ばない計画に固定 | `feasible` |
| 候補あり、`exact_candidate=True` | 選択していない行動の選択変数を0に固定する。選択したサービスの移送量の省略は上下限が等しい場合に限る。 | `feasible` |
| 候補あり、`exact_candidate=False` | 指定された行動・移送量を固定し、残りの変数を最適化する。 | `feasible` |

存在しないID、矛盾する時刻や数量、重複、固定時に必要な移送量の指定漏れなどがある場合は `ValueError` が発生します。行動のデータ型が不適切な場合は `TypeError`、ソルバーが利用できない場合などは `RuntimeError` または依存ライブラリの例外が発生することがあります。

### 戻り値 `GmcnfMilpResult`

`to_dict()` で辞書にできます。判定には `optimality_claim` を用い、`termination_condition` と `status` を併記します。

| フィールド | 解釈 |
| --- | --- |
| `optimality_claim` | `optimal`（元の問題の最適解）、`feasible`（実行可能）、`infeasible`（実行不可能）、`unknown`（判定不能）のいずれか。分類方法は下記の表を参照。 |
| `objective_value`、`objective_breakdown` | 目的関数値とその内訳。実行可能解を確認できなかった場合は `None` と空辞書 |
| `actions`、`states` | 選択した行動と各離散時刻の状態。実行可能解を確認できなかった場合は空リスト。 |
| `gap`、`diagnostics` | 候補を固定して実行可能なら `gap=None`。固定条件、入力ハッシュ、元の終了理由などを診断情報で確認 |
| `solver`、`solver_version`、`wall_time_s`、`random_seed` | 計算環境と測定時間 |

ソルバーの終了理由（`termination_condition`）に基づく判定は次のとおりです。

| `termination_condition` の例 | `optimality_claim`（計画を固定しない場合） |
| --- | --- |
| `optimal`、`globallyOptimal` | `optimal` |
| `locallyOptimal`、`feasible` | `feasible` |
| `infeasible` | `infeasible` |
| `timelimit`、`infeasibleOrUnbounded`、その他の未確定状態 | `unknown` |

候補計画を全部または一部固定した場合、固定した問題の最適解が得られても、元の問題に対しては `feasible` を返します。固定した問題に対する `infeasible` は、その固定条件の下で実行可能解が存在しないことを示します。元の問題全体の実行不可能性までは判定できません。

## 3　実行履歴の出力と検証

| モジュールと呼び出し | 出力・条件 |
| --- | --- |
| `artifacts.gmcnf_trace.export_execution_trace(raw_result, *, bundle, trace_id=None)` | `ExecutionTrace`。実行可能解の時刻0から $H$ までの状態に欠落がある場合、または時刻の順序が異なる場合に `ValueError` |
| `artifacts.gmcnf_trace.export_dual_artifacts(raw_result, *, bundle, trace_id=None)` | `GmcnfDualExport` の `execution_trace` と `legacy_bundle`。旧形式には全情報が残らない |
| `artifacts.gmcnf_trace.write_dual_artifacts(artifacts, *, trace_path, legacy_path)` | 2種類のJSONファイルを保存し、2つの `Path` を返す |
| `artifacts.gmcnf_replay.replay_execution_trace(trace, *, bundle, expected_actions=None, comparison_mode=None, tolerance=1e-8, signing_key=None)` | `ReplayReport`。指定した期待値 `expected_actions` と行動が一致しなければ `ValueError`。許容誤差は有限な正数 |

`bundle` は `compile_from_gmcnf` の出力です。`report.levels` には `gmcnf-interface` の各検査項目の結果が格納されます。L0は入力と履歴の識別情報の整合性、L1は行動、L2は実行時刻、L3は資源量、L4は目標の検証です。既定の比較モードは履歴に記録された設定から選ばれます。

`fixed_candidate` では固定された計画を検証します。`free_search` のL5ではMILPとCPN-Z3の双方の実行履歴と探索条件を比較します。SLOの単一履歴用の関数に、計画を固定しない最適化の履歴を1件だけ渡した場合、L5は不合格になります。双方の履歴を比較するには `gmcnf_interface.validate_replay(problem, routes, ir, [milp_trace, grid_trace], comparison_mode="free_search")` を使います。CPN-Z3の探索条件・終了情報も必要です。[比較試験](../tests/integration/test_gmcnf_grid_parity.py) はL0～L4の `pass` とL5の `alternative`（異なる計画を許容する比較の結果）を確認します。L5では行動の完全一致や最適値の一致を要求しません。

## 4　SartonのOOS計算

```python
# datasets.sarton_ch4
build_visible_labeled_8geo_dataset(*, architecture="distributed",
    payload_capacity_kg=100.0, refill_policy="initial_empty_depot_departure_refill",
    route_table=None, horizon_steps=62, **kwargs)
# milp
solve_oos_milp(dataset, *, solver="pyscipopt", time_limit_s=None,
               mip_gap=0.0, random_seed=0)
```

経路候補表（CSV）は `route_table`（文字列または `Path`）を優先し、未指定時に `SARTON_CH4_ROUTE_TABLE` を使います。参照できない場合は `FileNotFoundError` です。戻り値の辞書には `meta`、`sets`、`params`、`route_opportunities` が含まれます。`**kwargs` は [入力生成処理](../src/space_logistics_optimization/datasets/_sarton_ch4_shortterm_visible.py) へ渡します。

`solve_oos_milp` は `MilpSolveResult` を返します。`status`、`solver_stats`、`objective_value`、`objective_breakdown`、`selected_routes`、`selected_services` を確認します。現行のOOS用APIでは `mip_gap` が引数に含まれていますが、ソルバーのオプションには反映されません。`MilpSolveResult` の仕様には `optimality_claim` フィールドはありません。

## 5　OOS結果とCLI

- `result.to_milp_result_bundle(*, case_id, scenario_id, dt_days=2.0, planning_horizon_days=100.0, dataset_metadata=None, raw_paths=None)` は `MilpResultBundle` を返します。日数は対象実験に合わせて明示してください。
- `artifacts.export.build_milp_result_bundle(*, case_id, scenario_id, candidate, objective, solve_result, dt_days=2.0, planning_horizon_days=100.0, dataset_metadata=None, raw_paths=None, reproducibility=None, allow_empty_action_set=False)` は既存の3辞書から構成します。空の行動集合は既定で拒否します。`export_milp_result_bundle(bundle, output_path)` は保存した `Path` を返します。
- `artifacts.viewer.build_milp_viewer_artifact(bundle, *, cpnz3_check=None, enumeration_summary=None)` は表示用辞書、`export_milp_viewer_artifact(artifact, output_path)` は保存した `Path` を返します。

| CLI | 必須オプション | 主な任意オプション |
| --- | --- | --- |
| `slopt-export-milp-bundle` | `--candidate-json`、`--objective-json`、`--solve-result-json`、`--output` | `--scenario`、`--route-table`、`--objective-contract-json`、`--allow-empty-action-set` |
| `slopt-export-viewer-artifact` | `--milp-bundle`、`--output` | `--cpnz3-check`、`--enumeration-summary` |

各コマンドの全引数は `--help` で確認できます。どちらも既存の結果を変換します。[使い方（How-to guide）](UserGuide.md) に同梱データを使う例があります。

## 6　upstreamの汎用計画用API

upstreamのソース環境で `from space_logistics import SpaceLogistics` とし、`sl = SpaceLogistics(input_data)` を構成します。[入力型](../src/input_data_class.py) の `InputData` にはミッション、機体、現地資源利用、ALC、物資、ノード、実行設定を渡します。具体的な引数は [upstreamの実行例](../src/run.py) にあります。

| 呼び出し | 入力と戻り値 |
| --- | --- |
| [`sl.optimizer.fixed_sc.solve_network_flow_MILP(fixed_sc_vars)`](../src/optimizer/fixed_sc_problem.py) | 機体設計の種類数×設計変数の数のNumPy配列を受け取り、低軌道投入質量（IMLEO）を返す |
| [`sl.optimizer.pwl.solve_w_pwl_approx(pwl_increment)`](../src/optimizer/pwl_approx_problems.py) | 区分線形近似の刻み幅を受け取り、`obj` と `design vars` の辞書を返す |
| [`sl.optimizer.admm.run_alc_loop()`](../src/optimizer/alc_subproblems.py) | `objectives` と `design vars` を返す。現行の実装は最初に指定した刻み幅の計算終了後に値を返す。複数の刻み幅を比較する場合は、一度に一つの値を設定する。 |

これらの仕様はupstreamのソースコードに基づいています。現行パッケージの必須試験の範囲には、upstreamの最適化結果の検証は含まれません。
