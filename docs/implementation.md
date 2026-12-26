# 実装解説 ｜ 入力が制約と履歴になるまで

[文書一覧](README.md) ｜ [理論](theory.md) ｜ [API](api.md) ｜ [検証](verification.md)

## 1　入口を選ぶ

| 処理 | 呼出し元から実装への順序 | 管理する結果 |
| --- | --- | --- |
| 物理MILP | [入力変換](../src/space_logistics_optimization/adapters/gmcnf_v1.py) → [モデル・求解](../src/space_logistics_optimization/milp/gmcnf_physics.py) → [履歴](../src/space_logistics_optimization/artifacts/gmcnf_trace.py) → [再生](../src/space_logistics_optimization/artifacts/gmcnf_replay.py) | 正規化した問題に対応する行動・状態・判定 |
| Sarton第4章 | [入力生成](../src/space_logistics_optimization/datasets/sarton_ch4.py) → [公開関数](../src/space_logistics_optimization/milp/solve.py) → [実行処理](../src/space_logistics_optimization/milp/runner.py) → [OOSモデル](../src/space_logistics_optimization/_backend/gmcnf_oos_rev2.py) | 選択経路、サービス、利益の内訳 |
| 汎用ミッション計画 | [SpaceLogistics](../src/space_logistics.py) → [機体設計](../src/component_designer/)・[ネットワーク](../src/network_builder/)・[数理モデル](../src/opt_model_builder/)・[最適化](../src/optimizer/) | 個別問題の設計変数・目的値 |

## 2　物理MILPのデータ変換

1. `compile_from_gmcnf` は問題の対応範囲を調べ、入力と経路表から共通IRを構築します。原本、ハッシュ、係数を保持します。推進剤の係数をSLO独自の式で再生成すると、共通IRの計算と出発時の搭載量の対応が崩れます。
2. `lower_to_current_slo` は正規データと展開済みの項目を照合し、Pyomoに渡す集合 `sets`、パラメータ `params`、元データ `source` を作ります。`VQ` は機体×経路機会、`VST` は機体×サービス×開始境界です。各直積のうち適格な組だけを残します。
3. `build_gmcnf_physical_model` は `VSTX` に移送の通し番号を追加し、同一資源の複数行を区別します。`NVT_refill` はノード、機体、補給開始の組です。`T` は全境界、`T_action` は終端を除く区間の始点です。
4. `_ensure_lowered` は変換済み形式を受け取ると入力変換を省略します。外部から渡された辞書の妥当性をここだけに依存させず、通常は元の問題から構築します。試験ではこの経路にも不正な期限を直接注入して拒否を確認します。

## 3　制約を調べるときの対応表

以下の名前は [gmcnf_physics.py](../src/space_logistics_optimization/milp/gmcnf_physics.py) のPyomoコンポーネントまたは関数です。

| 理論と要求 | 調べる変数・関数 | 確認する条件 |
| --- | --- | --- |
| T1・G05 | `position_balance`、`route_departure_presence`、`location_or_transit` | 出発時の所在、飛行中と到着境界の区別 |
| T1・G05 | `action_nonoverlap`、`service_presence`、`service_once` | 連続する区間の端点、同一機の重複、反復の許可 |
| T1・M01 | `_machine_bindings`、`service_machine_guard`、`machine_state_balance`、`machine_occurrence_exclusion` | サービスに対応する遷移、遷移元、更新時刻、排他 |
| T2・G06 | `service_amount_lower/upper`、`_reservation_terms`、`aggregate_node_source_available`、`aggregate_vehicle_source_available` | 出庫元と資源ごとに稼働中の全要求を合算 |
| T2・M03 | `load_balance`、`inventory_balance`、`load_capacity`、`inventory_capacity`、`propellant_reserve` | 境界ごとの増減と上限、予備量 |
| T3・G06 | `_resource_upper_bounds`、`_fuel_expression`、`fuel_upper_activation`、`fuel_relation_lower/upper` | 選択時の搭載量と消費量、非選択時のゼロ |
| T4・I01/G01/G02 | `_add_verification_constraints` → `verification_goals` | 期限付き候補の抽出、空集合の扱い、全境界の不変条件 |
| T5・M03 | `objective`、`_objective_breakdown` | 係数の符号、開始時刻に基づく遅延、目的の向き |

## 4　候補と判定の記録

`fix_gmcnf_candidate` で行をキーに変換する前に `validate_candidate_rows` を呼びます。先に集合や辞書へ縮約すると、重複行や矛盾する数量が消えるためです。全部固定と部分固定を区別し、未指定と明示した0を分けます。

PySCIPOptを選ぶと `_solve_with_pyscipopt` が記号名付きLPを渡して変数値を読み戻します。ほかの対応経路はPyomoの `SolverFactory` を使います。`_is_feasible_termination` と `_failure_claim` が判定を分類し、解の根拠がある場合に `_selected_actions` と `_state_samples` が出力を構築します。固定時は元問題の最適性を主張しません。

`export_execution_trace` は全時刻の状態が揃うかを調べます。`replay_execution_trace` は保存した問題、経路表、IRを型付きデータに戻し、共通再生器に渡します。ここではMILPを再求解しません。変換処理を共有するため、入力の解釈は別に検算します。

## 5　Sartonと原版の違い

OOSは [添字集合](../src/space_logistics_optimization/_backend/model/indicies_cls.py)、[変数](../src/space_logistics_optimization/_backend/model/variables_cls.py)、[制約](../src/space_logistics_optimization/_backend/model/constraints_cls.py)、[目的](../src/space_logistics_optimization/_backend/model/objective_cls.py) を分けたPyomo kernelモデルです。比較用の [集計と検査](../src/space_logistics_optimization/artifacts/export.py) と [表示](../src/space_logistics_optimization/artifacts/viewer.py) では、全目的値と行動評価額の出典を保ちます。

原版は `SpaceLogistics(input_data)` が機体設計、ネットワーク、数理モデル、最適化の4オブジェクトを構成します。ネットワークで移動・待機アークを区別し、飛行時間や時間窓を決めます。機体設計を固定する経路と [ALC](../lib/alc/README.md) を用いた分解の例は [固定設計試験](../tests/test_opt_w_fixed_sc_design.py) と [分解試験](../tests/test_cvx_ncvx_decomposition.py) にあります。これらはルートでビルドするwheelの公開APIに含まれません。

## 6　不一致の切り分け例

期限4だけで失敗する場合は、まず元入力の開始3と所要1を足します。次に `VST` に開始3があるか、`verification_goals` にその変数が含まれるかを順に調べます。候補があっても実行不能なら、機体の所在、作業排他、在庫予約、状態遷移を確認します。最後に履歴の完了時刻と資源量を照合します。変更時は [検証手順](verification.md) の独立例、モデル単体、比較試験をそれぞれ実行します。
