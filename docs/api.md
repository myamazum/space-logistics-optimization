# APIリファレンス ｜ SLO 0.2.2

[実行例](UserGuide.md) ｜ [実装](implementation.md) ｜ [入力の対応範囲](../COMPATIBILITY.md)

以下の相対モジュール名には `space_logistics_optimization.` を付けます。たとえば `from space_logistics_optimization.milp.gmcnf_physics import solve_gmcnf_milp` と書きます。`*` 以降はキーワード引数です。

## 1　GMCNFの入力変換

| `adapters` の関数 | 引数と戻り値 | 検査内容 |
| --- | --- | --- |
| `compile_from_gmcnf(problem, route_table)` | `gmcnf_interface.GmcnfProblem`、`RouteTable` → 辞書 `gmcnf.slo_compile_bundle.v1` | 適用範囲、入力と経路表、共通IRの対応 |
| `lower_to_current_slo(bundle)` | 上記の変換結果 → 辞書 `space_logistics.gmcnf_lowering.v1` | 正規入力、重複項目、ハッシュ、係数。返り値にはタプルのキーを含む |

問題は `GmcnfProblem.model_validate(raw)`、経路表は `gmcnf_interface.compile_route_table(problem)` で用意します。入力はv1 revision 2です。履歴出力のために元の変換結果を残します。資産個数など不可分の整数資源、グローバル資源、機体を伴わない処理、経路上の可変移送、独立した状態遷移はこの物理MILPの対象外です。

| `verification.goals` の `kind` | 主なキー | `step` の意味 |
| --- | --- | --- |
| `service_completed` | `service_id` | 完了期限 |
| `route_used` | `route_opportunity_id` または `route_id` | 当該経路機会の到着期限 |
| `vehicle_at` | `vehicle_id`、`node_id` | 所在の確認時刻 |
| `node_state` | `node_id`、`state` | 状態の確認時刻 |
| `resource_at_least`、`resource_at_most`、`resource_equals` | `scope`（`node` / `vehicle`）、`owner_id`、`commodity`、`quantity` | 量を評価する時刻 |

`step` は0から終端までの整数です。省略時に限り終端です。`null`、真偽値、文字列、小数、範囲外の値を指定しないでください。

## 2　物理MILPの構築、固定、求解

[`milp.gmcnf_physics`](../src/space_logistics_optimization/milp/gmcnf_physics.py)

```python
build_gmcnf_physical_model(bundle_or_lowered)
fix_gmcnf_candidate(model, actions, *, exact=True)
solve_gmcnf_milp(bundle_or_lowered, *, candidate_actions=None,
                 exact_candidate=True, solver="appsi_highs",
                 time_limit_s=None, mip_gap=0.0, random_seed=0, tee=False)
```

- `build_gmcnf_physical_model` はPyomoの `ConcreteModel` を返します。入力は元の変換結果またはSLOの変換済み辞書です。
- `fix_gmcnf_candidate` はモデルの変数を直接固定し、`None` を返します。別の候補は新たにモデルを作って試します。`solve_gmcnf_milp` は内部でモデルを作るため、構築済みモデルを引数には取りません。
- `actions` は辞書または対応する型付き行動の列です。経路は機体と経路機会、サービスは機体・サービス・開始時刻で指定します。移送は数量 `quantities` と、対応する `attrs.transfer_index`・方向で識別します。整合する例は [候補試験](../tests/integration/test_candidate_contract.py) の `plan()` にあります。
- `time_limit_s` は秒、`random_seed` は乱数の種、`mip_gap` は最適性ギャップの設定です。適用されるオプションはソルバーによります。`pyscipopt` 経路では制限時間と種を渡し、`mip_gap` と `tee` は渡しません。

| 指定 | 拘束 | 解が得られたときの主張 |
| --- | --- | --- |
| `candidate_actions=None` | 自由探索 | 終了理由に応じ `optimal` または `feasible` |
| `candidate_actions=[]`、既定の全部固定 | 行動を一つも選ばない計画に固定 | `feasible` |
| 候補あり、`exact_candidate=True` | 指定外の選択を0に固定。選択したサービスの数量省略は上下限が一致するときだけ | `feasible` |
| 候補あり、`exact_candidate=False` | 指定した選択・数量を固定し、残りは探索 | `feasible` |

不明なID、矛盾する時刻や数量、重複、未指定の可変量などは `ValueError` になり得ます。行の型が不適切なら `TypeError`、ソルバーが利用できない場合などは `RuntimeError` または依存先の例外になります。

### 戻り値 `GmcnfMilpResult`

`to_dict()` で辞書にできます。判定には `optimality_claim` を用い、`termination_condition` と `status` を併記します。

| フィールド | 解釈 |
| --- | --- |
| `optimality_claim` | 自由探索の `optimal` / `globallyOptimal` は最適、`locallyOptimal` は実行可能。明示的な `infeasible` のみ実行不能。`timelimit`、`infeasibleOrUnbounded` などの未確定結果は `unknown` |
| `objective_value`、`objective_breakdown` | 解があれば値と内訳。解を確定できない場合は `None` と空辞書 |
| `actions`、`states` | 選択した行動と各境界の状態。解の根拠がなければ空リスト |
| `gap`、`diagnostics` | 候補を固定して実行可能なら `gap=None`。固定条件、入力ハッシュ、元の終了理由などを診断情報で確認 |
| `solver`、`solver_version`、`wall_time_s`、`random_seed` | 計算環境と測定時間 |

## 3　履歴出力と再生

| モジュールと呼出し | 出力・条件 |
| --- | --- |
| `artifacts.gmcnf_trace.export_execution_trace(raw_result, *, bundle, trace_id=None)` | `ExecutionTrace`。実行可能な解で時刻0～Hの状態に欠落・順序違いがあると `ValueError` |
| `artifacts.gmcnf_trace.export_dual_artifacts(raw_result, *, bundle, trace_id=None)` | `GmcnfDualExport` の `execution_trace` と `legacy_bundle`。旧形式には全情報が残らない |
| `artifacts.gmcnf_trace.write_dual_artifacts(artifacts, *, trace_path, legacy_path)` | 両JSONを保存し、2つの `Path` を返す |
| `artifacts.gmcnf_replay.replay_execution_trace(trace, *, bundle, expected_actions=None, comparison_mode=None, tolerance=1e-8, signing_key=None)` | `ReplayReport`。期待する行動が一致しなければ `ValueError`。許容誤差は有限な正数 |

`bundle` は `compile_from_gmcnf` の出力です。`report.levels` を順に調べます。L0は同一性、L1は行動、L2は時刻、L3は資源、L4は目標です。既定の比較モードは履歴の候補設定から選ばれます。

`fixed_candidate` は固定計画を扱います。`free_search` のL5は複数の探索証拠を要求します。SLOの単一履歴用関数に自由探索の結果を1本渡すだけではL5が失敗します。対比較には `gmcnf_interface.validate_replay(problem, routes, ir, [milp_trace, grid_trace], comparison_mode="free_search")` を使います。CPN-Z3の探索条件・終了情報も必要です。[比較試験](../tests/integration/test_gmcnf_grid_parity.py) はL0～L4の `pass` とL5の `alternative` を確認します。行動の完全一致や最適値の一致は要求していません。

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

経路CSVは `route_table`（文字列または `Path`）を優先し、未指定時に `SARTON_CH4_ROUTE_TABLE` を使います。参照できない場合は `FileNotFoundError` です。返す辞書には `meta`、`sets`、`params`、`route_opportunities` が含まれます。`**kwargs` は [入力生成処理](../src/space_logistics_optimization/datasets/_sarton_ch4_shortterm_visible.py) へ渡します。

`solve_oos_milp` は `MilpSolveResult` を返します。`status`、`solver_stats`、`objective_value`、`objective_breakdown`、`selected_routes`、`selected_services` を確認します。現行のOOS実行処理では `mip_gap` を受理しても使用しません。この戻り値に物理MILPの `optimality_claim` はありません。

## 5　OOS結果とCLI

- `result.to_milp_result_bundle(*, case_id, scenario_id, dt_days=2.0, planning_horizon_days=100.0, dataset_metadata=None, raw_paths=None)` は `MilpResultBundle` を返します。日数は対象実験に合わせて明示してください。
- `artifacts.export.build_milp_result_bundle(*, case_id, scenario_id, candidate, objective, solve_result, dt_days=2.0, planning_horizon_days=100.0, dataset_metadata=None, raw_paths=None, reproducibility=None, allow_empty_action_set=False)` は既存の3辞書から構成します。空の行動集合は既定で拒否します。`export_milp_result_bundle(bundle, output_path)` は保存した `Path` を返します。
- `artifacts.viewer.build_milp_viewer_artifact(bundle, *, cpnz3_check=None, enumeration_summary=None)` は表示用辞書、`export_milp_viewer_artifact(artifact, output_path)` は保存した `Path` を返します。

| CLI | 必須オプション | 主な任意オプション |
| --- | --- | --- |
| `slopt-export-milp-bundle` | `--candidate-json`、`--objective-json`、`--solve-result-json`、`--output` | `--scenario`、`--route-table`、`--objective-contract-json`、`--allow-empty-action-set` |
| `slopt-export-viewer-artifact` | `--milp-bundle`、`--output` | `--cpnz3-check`、`--enumeration-summary` |

各コマンドの全引数は `--help` で確認できます。どちらも既存の結果を変換します。[How To](UserGuide.md) に同梱データを使う例があります。

## 6　原版の汎用計画用API

原版のソース環境で `from space_logistics import SpaceLogistics` とし、`sl = SpaceLogistics(input_data)` を構成します。[入力型](../src/input_data_class.py) の `InputData` にはミッション、機体、現地資源利用、ALC、物資、ノード、実行設定を渡します。具体的な引数は [原版の実行例](../src/run.py) にあります。

| 呼出し | 入力と戻り値 |
| --- | --- |
| [`sl.optimizer.fixed_sc.solve_network_flow_MILP(fixed_sc_vars)`](../src/optimizer/fixed_sc_problem.py) | 設計数×設計変数数のNumPy配列を受け取り、IMLEOを返す |
| [`sl.optimizer.pwl.solve_w_pwl_approx(pwl_increment)`](../src/optimizer/pwl_approx_problems.py) | 区分線形近似の刻み幅を受け取り、`obj` と `design vars` の辞書を返す |
| [`sl.optimizer.admm.run_alc_loop()`](../src/optimizer/alc_subproblems.py) | `objectives` と `design vars` を返す。現行の実装は最初の刻み幅の反復後に戻るため、複数の刻み幅を比較するときは1回に1値を設定する |

これらはソースを確認して記載したAPIです。現行パッケージの試験では原版の求解結果を検証しません。
