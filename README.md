# Space Logistics Optimization (SLO)

SLOは、宇宙機の移動、サービス、物資の移送を混合整数線形計画法（MILP）で計画します。`dev` のパッケージは `0.2.2` です。**初めて使う方は [How To](docs/UserGuide.md) の5ステップの配送例**で、期限を1ステップ変えたときの判定と履歴を確認できます。

| 目的 | 入力 → 出力 | 最初に読む文書 |
| --- | --- | --- |
| 燃料、在庫、期限を指定して計画する | GMCNF問題・経路表 → 物理MILPの解・実行履歴 | [理論](docs/theory.md)・[API](docs/api.md) |
| 軌道上サービス（OOS）の研究例を実行する | Sarton第4章の経路機会表 → 8機の再構成例・比較用JSON | [How To](docs/UserGuide.md) |
| 実装を変更し、影響を調べる | 要求ID → 数式 → 実装箇所 → 検証方法 | [システム設計](docs/system-design.md)・[実装](docs/implementation.md)・[検証](docs/verification.md) |
| 原版のミッション計画・機体設計を調べる | `InputData` → ネットワーク・最適化モデル | [upstreamの手順・引用](docs/upstream/README.md)・[統合記録](docs/upstream-dev-integration.md) |

## 最小の実行環境

Python 3.11以上を使います。以下はSLOのルートで、[指定版](requirements/cpn-source-lock.json)の `gmcnf-interface` の取得権限があり、そのソースを隣に置いた場合です。

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -c requirements/verification-constraints.txt ../gmcnf-interface -e '.[solver,verification]'
python -m pip check
python -m pytest -q tests/library tests/artifacts tests/solver
```

このコマンドで実行するのはパッケージ内の試験です。CPN-Z3との照合、独立計算、Sartonの動作確認を含む試験には、[How To](docs/UserGuide.md) に従って指定版のCPN-Z3も用意します。`gmcnf-interface==0.2.2` の対応ビルドを使用し、互換性パッチは適用しません。

## 結果を読むときの注意

- SLOはMILPの候補を生成します。CPN-Z3では、同じ候補を固定して検査する場合と、探索範囲内で別の候補を求める場合があります。固定候補の実行可能性だけでは最適性を判定できません。
- Sartonの例は図表から識別できる8機が対象です。非公開の10機分の完全な追試は範囲外です。MILP全目的値と共通の行動評価額は別の指標です。
- [対応範囲](COMPATIBILITY.md)・[試験と研究用配布物の再現](REPRODUCE.md)・[文書一覧](docs/README.md) に依存関係と過去版の記録があります。

## Upstream and license

This branch retains the generic planner and ALC code from Masafumi Isaji's [upstream project](https://github.com/masaisaji/space-logistics-optimization/tree/bf29ce24f2aedfc9877fdcfc1bf9bd996517c316). See the [original README](docs/upstream/README.md) for installation, citations, BibTeX and the NSF acknowledgment. The [license](LICENSE) applies.
