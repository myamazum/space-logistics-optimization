# Space Logistics Optimization (SLO)

宇宙物流とミッション計画のためのPythonライブラリです。混合整数線形計画法（Mixed-Integer Linear Programming: MILP）を用いて、宇宙機の移動、サービスの実施時期、物資の移送を最適化します。

開発ブランチ `dev` のパッケージはバージョン `0.2.2` です。初めて利用する場合は、[使い方](docs/UserGuide.md) の5ステップの配送例から始めてください。

| 用途 | 入力と出力 | 参照文書 |
| --- | --- | --- |
| 燃料、在庫、期限の制約を考慮した計画 | GMCNF形式の問題と経路候補表から計画・実行履歴を生成 | [理論](docs/theory.md)・[API](docs/api.md) |
| 軌道上サービス（On-Orbit Servicing: OOS）の研究 | Sarton du Jonchay（2022）の第4章に基づく8顧客衛星のシナリオを最適化 | [使い方](docs/UserGuide.md) |
| 実装の変更と検証 | 要求IDから数式、実装箇所、試験を確認 | [システム設計](docs/system-design.md)・[実装](docs/implementation.md)・[検証](docs/verification.md) |
| ミッション計画と宇宙機設計（upstreamの実装） | `InputData` からネットワークと最適化モデルを構築 | [upstreamのREADME](docs/upstream/README.md)・[統合記録](docs/upstream-dev-integration.md) |

## インストール

Python 3.11以上が必要です。以下は、[指定コミット](requirements/cpn-source-lock.json) の `gmcnf-interface` をSLOと同じ親ディレクトリに取得済みの場合の手順です。SLOのリポジトリのルートディレクトリで実行します。

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -c requirements/verification-constraints.txt ../gmcnf-interface -e '.[solver,verification]'
python -m pip check
python -m pytest -q tests/library tests/artifacts tests/solver
```

この手順ではパッケージ内の試験を実施します。CPN-Z3との比較、元の入力に対する独立した計算、Sartonのシナリオを用いた動作確認を含む試験については、[使い方](docs/UserGuide.md) に従って指定コミットのCPN-Z3も用意してください。`gmcnf-interface` は指定コミットに対応するバージョン0.2.2を使用します。互換性パッチは不要です。

## 結果の解釈

- SLOはMILPによって計画を生成します。CPN-Z3では、選択された行動を固定して実行可能性を検証することも、探索範囲内で他の実行可能解を求めることもできます。固定した計画の実行可能性の確認だけでは、元の最適化問題の最適性は保証されません。
- Sarton第4章の例は、公開された図表から識別できる8機の顧客衛星を対象とします。非公開データを含む10機の問題の完全な再現は検証の対象外です。MILPの目的関数値と比較用の利益評価式の違いは [理論（T6）](docs/theory.md) に記載しています。
- 対応バージョンとモデルの制約は [Compatibility](COMPATIBILITY.md)、試験と研究結果の再現手順は [Reproduction](REPRODUCE.md)、その他の資料は [文書一覧](docs/README.md) を参照してください。

## Upstream and license

This branch retains the general-purpose mission planning and spacecraft design code, including the Augmented Lagrangian Coordination (ALC) implementation, from Masafumi Isaji's [upstream repository](https://github.com/masaisaji/space-logistics-optimization/tree/bf29ce24f2aedfc9877fdcfc1bf9bd996517c316). For the original installation instructions, citation information, BibTeX entries, and NSF acknowledgment, see the [upstream README](docs/upstream/README.md). The original [license](LICENSE) is retained.
