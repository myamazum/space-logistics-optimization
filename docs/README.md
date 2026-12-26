# SLO 文書一覧

[README](../README.md) ｜ [対応バージョンと制約](../COMPATIBILITY.md) ｜ [試験・再現手順](../REPRODUCE.md)

## 現行の設計資料

| 文書 | 内容 | 関連する変更箇所 |
| --- | --- | --- |
| [システム設計](system-design.md) | 利用者、システム境界、機能分担、処理の流れ、要求間の関係 | 要求、入出力、検証方法 |
| [使い方（How-to guide）](UserGuide.md) | インストール、サービス完了期限の例、計画の固定、Sarton第4章の例、JSON出力 | API、実行例 |
| [理論](theory.md) | 時刻、排他制約、資源収支、推進剤消費量、期限、目的関数 | 数式、制約生成、検証用の参照計算 |
| [実装](implementation.md) | ソースコードの構成、変数と制約、ソルバー、履歴検証 | 処理の依存関係、試験 |
| [API](api.md) | 公開関数、引数と戻り値、例外、データ形式、CLI | 入出力仕様、利用例 |
| [検証](verification.md) | 要求ID、合否条件、試験の独立性、検証範囲と限界 | 試験登録、除外理由、実行結果 |

サービス完了期限を調べる場合は、要求 `G01`、数式 `T4`、実装 `_add_verification_constraints`、試験 `test_milp_from_source` の順に参照します。試験の実行結果は対象コミットごとに記録します。必須試験の登録情報はCPN-Z3リポジトリで管理します。

## 用語と表記

一般的な専門用語には、必要に応じて英語表記を添えます。実装固有の名称はAPIやデータ形式の識別子として明示します。

| 文書での表記 | 英語表記・意味 |
| --- | --- |
| 混合整数線形計画法 | Mixed-Integer Linear Programming（MILP） |
| 一般化多品種ネットワークフロー | Generalized Multi-Commodity Network Flow（GMCNF） |
| 軌道上サービス | On-Orbit Servicing（OOS） |
| 推進剤 | propellant。酸化剤を含む推進用の物質を指す。 |
| 実行可能解 | feasible solution。すべての制約を満たす解。 |
| 実行不可能 | infeasible。すべての制約を満たす解が存在しないこと。 |
| 中間表現 | intermediate representation（IR）。SLOとCPN-Z3が参照するデータ構造。 |
| 経路候補 | 実装のroute opportunity。出発地、到着地、出発時刻、所要時間などが定まった経路の選択肢。 |
| 候補計画の固定 | 実装のfixed candidate。経路、サービス、移送量の全部または一部を指定して制約を満たすか調べる。 |
| 実行履歴の検証 | 実装のreplay validation。保存された行動・状態を入力と制約に照らして検証する。 |
| 比較用の利益評価式 | 実装のaction score（`sarton_ch4_action_profit_usd.v1`）。サービス収入からサービス遅延費用と経路利用費用を引く。一般的な評価指標の名称ではない。 |
| ALC | Augmented Lagrangian Coordination。分解した部分問題の共有変数を拡張ラグランジュ法で調整する手法。 |

`GmcnfProblem`、`ExecutionTrace`、`Grid`、`L0`～`L5` などは既存の型、機能、検査項目の名称です。ソース中の名称と対応させるため、そのまま記載します。

## upstreamの資料と環境別の参考資料

- [upstreamのREADME](upstream/README.md)、[統合記録](upstream-dev-integration.md)、[クラス図](class_diagram.md)、[チュートリアル](tutorial.md) には、upstreamから継承した機能の構成と利用方法を記載しています。upstreamのPoetry環境と現行パッケージの依存関係は異なります。
- [Poetry](poetry_installation.md)、[Windows](windows_installation_guide.md)、[SCIP](scip_installation_on_linux.md)、[IPOPT](ipopt_installation.md)、[Gurobi](gurobi_installation.md)、[LinuxでのGurobi](gurobi_installation_on_linux.md)、[GurobiとSCIPの比較](gurobi-vs-scip.md) は、upstream、個別環境、または過去のソルバー比較に関する参考資料です。現行環境の導入は [使い方](UserGuide.md) を参照してください。

## 過去の設計と検証記録

| 世代 | 設計・検証資料 | 注意事項 |
| --- | --- | --- |
| Rev8 | [GMCNF連携](gmcnf-rev8.md)、[監査結果への対応](gmcnf-rev8-3-audit-resolution.md)、[共有在庫に関する修正](gmcnf-rev8-final-audit-closure.md) | 修正の経緯を示す。現行の対応範囲は [Compatibility](../COMPATIBILITY.md) を参照する。 |
| Rev7 | [最終報告](v7-closeout.md)、[検証結果一覧](v7-claim-matrix.json)、[モデル](model-notes-rev7.md)、[配布構成](release-zip-layout-rev7.md)、[当時の開発予定](v8-backlog.md) | `rev7-final` の記録。過去版にだけ存在するファイルへの参照や当時の試験結果を含む。 |

過去の作業用データ、生成された解析結果、論文PDFは現行リポジトリに含めていません。
