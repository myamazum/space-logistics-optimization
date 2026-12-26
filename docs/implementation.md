# 実装解説

[文書一覧](README.md) ｜ [理論](theory.md) ｜ [API](api.md) ｜ [検証](verification.md)

## 1　モジュールの構成

| 処理 | 主な処理と関連モジュール | 出力 |
| --- | --- | --- |
| GMCNFのMILPモデル | [入力変換](../src/space_logistics_optimization/adapters/gmcnf_v1.py) → [モデル・最適化](../src/space_logistics_optimization/milp/gmcnf_physics.py) → [履歴](../src/space_logistics_optimization/artifacts/gmcnf_trace.py) → [履歴検証](../src/space_logistics_optimization/artifacts/gmcnf_replay.py) | 選択した行動、各時刻の状態、終了状態 |
| Sarton第4章 | [入力生成](../src/space_logistics_optimization/datasets/sarton_ch4.py) → [公開関数](../src/space_logistics_optimization/milp/solve.py) → [実行処理](../src/space_logistics_optimization/milp/runner.py) → [OOSモデル](../src/space_logistics_optimization/_backend/gmcnf_oos_rev2.py) | 選択経路、サービス、利益の内訳 |
| 汎用ミッション計画 | [SpaceLogistics](../src/space_logistics.py) → [機体設計](../src/component_designer/)・[ネットワーク](../src/network_builder/)・[数理モデル](../src/opt_model_builder/)・[最適化](../src/optimizer/) | 個別問題の設計変数・目的値 |

## 2　GMCNF形式の入力からMILPモデルへの変換

1. `compile_from_gmcnf` は入力がモデルの適用範囲に含まれることを確認します。問題の入力データと経路候補表から `gmcnf-interface` の関数を用いて中間表現（IR）を構築し、入力データ、ハッシュ値、係数を保持します。推進剤消費量の係数には、このIRの値を用います。
2. `lower_to_current_slo` は共通形式の入力データと、MILPへの変換に用いる項目との整合性を検査します。Pyomoに渡す添字集合 `sets`、パラメータ `params`、元の入力データ `source` を生成します。`VQ` は機体×経路候補、`VST` は機体×サービス×開始時刻です。各直積のうち条件を満たす組合せだけを残します。
3. `build_gmcnf_physical_model` は `VST` の添字にサービス中の移送の識別番号を加えた `VSTX` を定義し、同じ資源に対する複数の移送を区別します。`NVT_refill` はノード、機体、補給開始時刻の組合せです。`T` はすべての離散時刻、`T_action` は時刻0から $H-1$ までの各区間の開始時刻です。
4. `_ensure_lowered` は変換済み形式を受け取ると入力変換を省略します。変換済みの辞書を直接渡すと入力変換時の検査が省略されるため、通常の利用では `compile_from_gmcnf` の出力を使用してください。試験では変換済みの辞書に不正な期限を直接設定し、モデル構築時にも拒否されることを確認しています。

## 3　制約を調べるときの対応表

以下の名前は [gmcnf_physics.py](../src/space_logistics_optimization/milp/gmcnf_physics.py) のPyomoコンポーネントまたは関数です。

| 理論と要求 | 調べる変数・関数 | 確認する条件 |
| --- | --- | --- |
| T1・G05 | `position_balance`、`route_departure_presence`、`location_or_transit` | 出発時の所在、飛行中と到着時刻の区別 |
| T1・G05 | `action_nonoverlap`、`service_presence`、`service_once` | 区間の端点、同一機の行動の重複、サービスの反復可否 |
| T1・M01 | `_machine_bindings`、`service_machine_guard`、`machine_state_balance`、`machine_occurrence_exclusion` | サービスに対応する遷移、遷移元、更新時刻、排他 |
| T2・G06 | `service_amount_lower`、`service_amount_upper`、`_reservation_terms`、`aggregate_node_source_available`、`aggregate_vehicle_source_available` | 資源の供給元と種類ごとに、実行中の行動に必要な量を合計 |
| T2・M03 | `load_balance`、`inventory_balance`、`load_capacity`、`inventory_capacity`、`propellant_reserve` | 各離散時刻での増減・上限・推進剤の最低残量 |
| T3・G06 | `_resource_upper_bounds`、`_fuel_expression`、`fuel_upper_activation`、`fuel_relation_lower`、`fuel_relation_upper` | 経路選択時の推進剤消費量、非選択時の消費量0 |
| T4・I01/G01/G02 | `_add_verification_constraints` → `verification_goals` | 期限付き候補の抽出、空集合の扱い、すべての離散時刻の不変条件 |
| T5・M03 | `objective`、`_objective_breakdown` | 係数の符号、開始時刻に基づく遅延、最小化・最大化の指定 |

## 4　候補計画の固定、計算結果と履歴の検証

`fix_gmcnf_candidate` は候補計画の各行を辞書や集合に変換する前に `validate_candidate_rows` を呼び出します。先に変換すると、重複や矛盾する移送量が上書きされる可能性があるためです。選択する行動をすべて固定する場合と一部だけ固定する場合を区別し、移送量の指定がない場合と明示的に0を指定した場合を区別します。

PySCIPOptを使用する場合、`_solve_with_pyscipopt` が変数名を保持したLPファイルをソルバーに渡し、求められた変数値を読み戻します。それ以外の対応ソルバーはPyomoの `SolverFactory` を使用します。`_is_optimal_termination`、`_is_feasible_termination`、`_failure_claim` で終了状態を分類します。実行可能解を得た場合、`_selected_actions` と `_state_samples` で選択した行動と各時刻の状態を取り出します。候補計画を固定して得た最適解は、元の問題に対する最適解としては報告しません。

`export_execution_trace` は実行可能解について、すべての離散時刻の状態が揃っていることを確認します。`replay_execution_trace` は保存した問題、経路候補表、IRを型付きデータに変換し、`gmcnf-interface` の履歴検証関数に渡します。この処理ではMILPを再度解く必要はありません。共通の入力変換に起因する誤りを検出するため、別途、元の入力から期待値を計算する試験も実施します。

## 5　OOSモデルとupstreamの実装

Sarton第4章に基づくOOSモデルは、[添字集合](../src/space_logistics_optimization/_backend/model/indicies_cls.py)、[変数](../src/space_logistics_optimization/_backend/model/variables_cls.py)、[制約](../src/space_logistics_optimization/_backend/model/constraints_cls.py)、[目的関数](../src/space_logistics_optimization/_backend/model/objective_cls.py) を別モジュールで定義するPyomo kernelモデルです。比較用の [集計と検査](../src/space_logistics_optimization/artifacts/export.py) と [可視化](../src/space_logistics_optimization/artifacts/viewer.py) では、MILPの目的関数値と比較用の利益評価式による値を区別して出力します。

upstreamでは `SpaceLogistics(input_data)` の初期化時に、機体設計、ネットワーク生成、数理モデルの構築、最適化を担当する4つのオブジェクトを生成します。ネットワークで移動・待機アークを区別し、飛行時間や時間窓を決めます。機体設計を固定して最適化する例と [ALC](../lib/alc/README.md) を用いた分解の例は [固定設計試験](../tests/test_opt_w_fixed_sc_design.py) と [分解試験](../tests/test_cvx_ncvx_decomposition.py) にあります。これらの機能は現行のSLOパッケージのwheelには収録されません。

## 6　不一致が生じた場合の調査例

配送例で期限を4に指定したにもかかわらず実行不可能と判定された場合、まず元の入力でサービス開始時刻3、所要時間1、完了時刻4であることを確認します。次に `VST` に時刻3の開始候補が含まれるか、`verification_goals` がその候補を要求しているかを調べます。候補が存在しても実行不可能な場合は、宇宙機の所在、行動の排他制約、必要な資源量、状態遷移の順に確認します。実行可能な結果については、履歴に記録された完了時刻と資源量も照合します。修正後は [検証手順](verification.md) に従って、独立した参照計算、MILP単体試験、CPN-Z3との比較試験を実行します。
