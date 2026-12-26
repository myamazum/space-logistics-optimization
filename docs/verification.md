# 検証設計 ｜ 要求、試験、共通の依存先

[システム設計](system-design.md) ｜ [理論](theory.md) ｜ [実装](implementation.md) ｜ [実行方法](UserGuide.md)

## 1　判定の根拠を分ける

同じ変換処理が期限を落とすと、その後のMILPとGridや再生器が同じ解を受け入れる場合があります。このため、元入力に対する期待値、実装同士の比較、生成した履歴の再検査を区別します。

| 方法 | 確認すること | 残る依存関係・限界 |
| --- | --- | --- |
| 独立計算 | 元の入力を別プロセスで読み、時刻、燃料、残量、可否、目的値を求める。自由探索と候補固定を照合 | 参照計算は小規模な既知の問題に限定。問題自体の設定ミスは別に点検 |
| 条件を一つ変えた試験 | 重複や不正な候補を明示的に作り、各入口で拒否するかを調べる | 拒否の期待は独立に設定。候補検査の実装は共通 |
| 方式比較 | MILPとGridの可否を、手計算した区間の重なりや在庫条件と照合 | 経路表、入力契約、IRを共有。両方式の一致だけで入力の妥当性を判断しない |
| 履歴の再生 | 同一性、行動、時刻、資源、目標を再検査 | ソルバーの再実行は不要。共通IRの係数は別に検算 |
| 結果・収集の点検 | 終了理由と主張、試験名、未実行、欠落、重複を確認 | 試験の実行記録は一般定理の証明を代替しない |

## 2　SLOに割り当てられた要求

共通の要求IDに対して、SLOの試験で判定する範囲に絞って記載します。「試験群」は次節への索引です。複数要求が同じ試験を参照します。

| ID | 項目 | 合否の基準 | 理論・実装 | 試験群 | 保証の限界 |
| --- | --- | --- | --- | --- | --- |
| I01 | 期限の入力型 | 変換後の辞書でも負値、終端超過、真偽値、小数、文字列、nullを拒否する。 | T4・_add_verification_constraints | 独立例 | 全入力項目の型検査は含まない。 |
| G01 | サービス完了期限 | 開始と所要時間の和が期限以下の候補を要求する。完了4なら期限3で不可、4で可。 | T4・verification_goals | 独立例 | 単一配送の境界例。任意の作業列を網羅しない。 |
| G02 | 経路到着期限 | 到着が期限以下の候補を要求する。到着3なら期限2で不可、3で可。 | T4・verification_goals | 独立例 | 当該経路機会に限定。軌道伝播は対象外。 |
| G05 | 機体の占有 | 同一機の区間重複を拒否し、端点での接続と別機の同時作業を許す。 | T1・action_nonoverlap | 方式比較 | 任意の設備数・連続時刻での排他は未確認。 |
| G06 | 燃料と在庫の境界 | 初期燃料8と10、在庫下限15と16で可否を独立計算と照合する。 | T2・T3・load_balance | 独立例 | 数値境界は試験の初期条件に依存する。 |
| G08 | 終了理由の分類 | 時間切れ、複合状態、エラーを最適・実行可能・実行不能の根拠にしない。 | _failure_claim | 終了判定 | 探索の完全性や列挙数は検証しない。 |
| M01 | 入力変換と係数 | 正規入力、添字、燃料係数を保存し、不整合や対象外の入力を拒否する。 | compile_from_gmcnf / lower_to_current_slo | 入力変換 | 共通IR自体の誤りは変換前後の比較だけでは検出できない。 |
| M02 | 行動と履歴の復元 | 候補、移送量、出力の必須項目を保持し、実行可能例の履歴を照合する。 | fix_gmcnf_candidate / export_execution_trace | 候補・履歴 | 各試験は異なる項目を検査する。全履歴の一意性は要求しない。 |
| M03 | 物理制約と目的値 | 燃料、容量、在庫、作業時刻を満たす解を求め、小規模例の目的値を検算する。 | T1～T5・build_gmcnf_physical_model | 物理・独立例 | すべての入力に対する最適性の証明は含まない。 |
| M04 | MILPとGridの比較 | 共有在庫・下限・作業区間について両方式の可否を期待値と照合する。 | solve_gmcnf_milp / Grid | 方式比較 | 共通の入力契約を使う。任意の問題の等価性は導けない。 |
| H01 | 履歴の再検査 | 方式比較のうち自由探索で実行可能な例は両履歴を再生し、MILP候補をGridで固定する。 | export_execution_trace / validate_replay | 方式比較 | 不可例・区間固定例に全履歴の再生は要求しない。 |
| H02 | 固定計画の数量 | 重複と矛盾を拒否し、定数の省略、変数量の欠落、明示した0を区別する。 | validate_candidate_rows / fix_gmcnf_candidate | 候補・履歴 | 両方式の構造検査は共有。入力の全組合せは未確認。 |
| H03 | 結果の報告条件 | 判定不能を実行不能と報告せず、局所最適を大域最適としない。 | _is_optimal_termination | 終了判定 | 終了理由を模擬した試験。実環境の全障害は含まない。 |
| P01 | 実験入力の識別 | 順序のない集合やタプルキーを扱い、指定した保存場所の違いを除いて同じハッシュを得る。 | reproducibility.py | 再現性 | 実験全体の再現や配布物のバイト一致までは扱わない。 |
| P02 | 表示用データ | 全目的値、行動、列挙由来の評価額を区別して表示用JSONを出力する。 | artifacts/viewer.py | 表示出力 | ブラウザーの表示・操作は未確認。 |
| P03 | 導入と公開入口 | パッケージ、任意依存、CLI、ソルバーの呼出しを検査する。 | milp/solve.py / cli | 配布・API | 全OS・全ソルバーの導入保証は含まない。 |
| P04 | 経路表の指定 | 明示パスと環境変数の利用、未指定の拒否、インストール先での入力生成を確認する。 | datasets/sarton_ch4.py | 入力生成 | 第4章全体の追試や経路表の科学的妥当性は対象外。 |

## 3　試験群からコードを開く

| 試験群 | 対象 | 主な見方 |
| --- | --- | --- |
| 独立例 | [test_independent_mission](../tests/integration/test_independent_mission.py) | `test_milp_from_source` で期限省略と0～5を2種類の目標で比較。燃料・在庫と不正な期限を別に検査 |
| 方式比較 | [test_gmcnf_grid_parity](../tests/integration/test_gmcnf_grid_parity.py) | 自由探索8条件のうち実行可能な例で再生。固定した区間5条件は機体と時刻の組で重複を判定 |
| 候補・履歴 | [固定候補](../tests/integration/test_candidate_contract.py)、[出力契約](../tests/artifacts/test_milp_result_bundle_contract.py)、[ライブラリ](../tests/library/)、独立例・物理 | 正常1条件、単一の不整合19条件、数量3条件をGridとMILPで各1回。出力契約と復元を別途確認 |
| 終了判定 | [test_termination_contract](../tests/solver/test_termination_contract.py) | G08とH03が同じ関数を参照。独立した2組の試験として数えない |
| 入力変換・物理 | [変換](../tests/library/test_gmcnf_v1_adapter.py)、[物理モデル](../tests/solver/test_gmcnf_physical_mode.py) | 適格候補、係数、タンク、予備量、全境界の不変条件、状態遷移 |
| 再現性・表示出力 | [ハッシュ](../tests/library/test_reproducibility.py)、[表示用JSON](../tests/library/test_viewer_artifact_export.py) | 入力差と保存場所の違い、目的値と行動評価額の区別 |
| 配布・API・入力生成 | [パッケージ](../tests/library/)、[起動](../tests/solver/test_solver_oos_rev2_wrapper.py) | インストール後の呼出し、任意依存、経路表の指定 |

## 4　試験の収集と対象外の管理

[固定した版](../requirements/cpn-source-lock.json) の共通台帳でSLOに登録された必須試験は162件、要求は17項目です。試験と要求の対応は延べ268件です。G01とM03に対応する同一試験の実行は1件です。必須試験以外にも [Sarton実行](../tests/test_sarton_ch4_runner_smoke.py) と [可視化](../tests/test_sarton_ch4_rev5_visuals.py) の11件が同じ実行に含まれます。これらを第4章の結果全体の検証と解釈しません。

```bash
python scripts/run_verification.py --cpn "$CPN_ROOT" --out verification-output
```

[実行スクリプト](../scripts/run_verification.py) は台帳、参照計算と経路表の識別情報を検査します。登録ファイルの実行、パラメータ付き試験ID、失敗・スキップ・重複・欠落、実行前後の入力を照合します。`pytest` の既定の収集範囲には統合試験とSartonの上記2ファイルは含まれません。

[統合記録](upstream-dev-integration.md) にある4ファイルは共通台帳から除外されています。原版の汎用計画2件は原版環境が必要です。旧OOSの2件は旧データまたはAPIが足りません。`lib/alc/tests` の6ファイルも台帳外です。そのうち次の2ファイルはSLOの検証環境に `icecream`、`bidict`、`tqdm` を追加した環境で個別に検査できます。

```bash
mkdir -p verification-output
python -m pytest -c pytest.ini -q --import-mode=importlib \
  --junitxml=verification-output/alc.xml \
  lib/alc/tests/test_dimension_converter.py lib/alc/tests/test_ALC_inividual_modules.py
```

この補足試験は変数の対応とALCの各構成要素を調べます。IPOPTや旧PyGMOによる最適化例、CPN-Z3全体の回帰試験、Leanの定理監査は別の実行が必要です。

## 5　変更時の確認順序

1. 要求IDと判定が切り替わる入力を特定し、元の単位と時刻で期待値を記録します。
2. 共通変換を通さずに期待値を求めます。期限なら直前・一致・直後・省略・不正値を分けます。
3. モデルの制約を調べ、自由探索、固定候補、履歴の再生を目的別に実行します。共通処理が変わったら依存する要求にも戻ります。
4. 台帳の試験IDとJUnit結果を照合し、除外理由、版、今回確認した範囲を記録します。台帳の更新は所有元で行い、SLOには対応する版を固定します。
