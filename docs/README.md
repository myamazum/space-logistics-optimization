# SLO 文書一覧

[リポジトリの入口](../README.md) ｜ [対応するソースと制約](../COMPATIBILITY.md) ｜ [試験・配布手順](../REPRODUCE.md)

## 現行の設計資料

| 読む順序 | 文書 | 確認できること | 変更時に一緒に見直す箇所 |
| --- | --- | --- | --- |
| 1 | [システム設計](system-design.md) | 利用者、システム境界、機能分担、処理の流れ、要求間の関係 | 要求・入出力の変更時に検証表とAPI |
| 2 | [How To](UserGuide.md) | 導入、期限の境界例、候補固定、Sarton、JSON出力 | API変更時にコード例を再実行 |
| 3 | [理論](theory.md) | 時刻と占有、資源保存、燃料、期限、目的関数 | 制約変更時に実装対応表と独立例 |
| 4 | [実装](implementation.md) | ファイル、変数、制約生成、ソルバーと再生処理 | 処理の移管時に依存先と試験 |
| 5 | [API](api.md) | 公開関数、返り値、例外、入出力形式、CLI | 契約変更時に利用例と互換性文書 |
| 6 | [検証](verification.md) | 要求ID、合否条件、独立性、検査の限界 | 試験登録・除外変更時に実行記録と照合 |

例としてサービス期限を調べる場合は、要求 `G01` → 理論 `T4` → 実装 `_add_verification_constraints` → `test_milp_from_source` の順に読みます。実行結果はコミットごとの記録として管理し、試験登録の正本はCPN-Z3側に置きます。

## 環境別の参考資料

- 原版の構成は [upstream統合記録](upstream-dev-integration.md)、[原版README](upstream/README.md)、[クラス図](class_diagram.md)、[チュートリアル](tutorial.md) を参照してください。原版のPoetry環境と現行パッケージの依存関係は別です。
- 原版・個別環境用の資料に [Poetry](poetry_installation.md)、[Windows](windows_installation_guide.md)、[SCIP](scip_installation_on_linux.md)、[IPOPT](ipopt_installation.md)、[Gurobi](gurobi_installation.md)、[Gurobi Linux](gurobi_installation_on_linux.md)、[比較メモ](gurobi-vs-scip.md) があります。導入手順はまず現行のHow Toを参照してください。

## 過去の設計と検証記録

| 世代 | 一次記録 | 読む際の注意 |
| --- | --- | --- |
| Rev8 | [GMCNF連携](gmcnf-rev8.md)、[監査の修正](gmcnf-rev8-3-audit-resolution.md)、[共有資源の監査](gmcnf-rev8-final-audit-closure.md) | 修正の由来を確認する資料です。現行の対応範囲は [COMPATIBILITY](../COMPATIBILITY.md) を参照します。 |
| Rev7 | [最終報告](v7-closeout.md)、[主張一覧](v7-claim-matrix.json)、[モデル](model-notes-rev7.md)、[配布構成](release-zip-layout-rev7.md)、[当時の残件](v8-backlog.md) | `rev7-final` の報告です。過去版にだけ存在するファイルへの参照や当時の合否を含みます。 |

旧版の作業用データ、生成された解析結果や論文PDFは現行リポジトリに含めていません。
