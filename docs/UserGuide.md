# Space Logistics Optimization ユーザーガイド

このガイドは Rev7 の保守対象である Sarton Ch.4 MILP producer route の利用手順をまとめたものです。過去の root-level 実装 (`src/gmcnf_oos.py`, `src/solver_oss.py`, generic `dataset_usecase*.py`) は curated source release の対象外です。

## 1. 保守対象の構成

| パス | 役割 |
| --- | --- |
| `src/space_logistics_optimization/` | 保守対象の Python package。dataset builder、MILP solve facade、artifact exporter、visualization を含む。 |
| `src/gmcnf_oos_rev2.py` | 既存 workflow 向けの GMCNF-OOS compatibility wrapper。 |
| `src/solver_oos_rev2.py` | 既存 CLI workflow 向けの Sarton OOS solver wrapper。 |
| `data/dataset_sarton_ch4_shortterm_visible.py` | smoke test 用に保持する Sarton Ch.4 visible/labeled dataset module。 |
| `tools/` | Sarton Ch.4 candidate audit と visualization utility。 |
| `tests/fixtures/` | generated analysis directory に依存しない最小 regression fixture。 |

## 2. 前提環境

Rev8-6 更新版（SLO 0.2.2）では、更新済み `gmcnf-interface`
0.2.2 の wheel を先にインストールします。
既存の互換性パッチを適用する必要はありません。

```bash
python -m pip install /path/to/gmcnf_interface-0.2.2-py3-none-any.whl
python -m pip install -e '.[dev,solver,visualization]'
python -m pip check
```

共通入力の制約と対応範囲は [COMPATIBILITY.md](../COMPATIBILITY.md) を参照してください。


```bash
export PYTHONPATH=src
export SARTON_CH4_ROUTE_TABLE=/path/to/cpn-z3-solver/config/v4/sarton/canonical/sarton_ch4_route_opportunities.csv
```

この repository は canonical route table を所有しません。`route_table=...` を Python API に渡すか、`SARTON_CH4_ROUTE_TABLE` を設定してください。

## 3. Dataset builder

```python
from space_logistics_optimization.datasets.sarton_ch4 import build_visible_labeled_8geo_dataset

dataset = build_visible_labeled_8geo_dataset(
    route_table="/path/to/sarton_ch4_route_opportunities.csv",
    architecture="distributed",
    payload_capacity_kg=100.0,
    refill_policy="initial_empty_depot_departure_refill",
    horizon_steps=62,
)
```

`horizon_steps=62` は payload100/refill regression fixture と整合する解析 horizon です。

## 4. MILP solve facade

Solver extra を導入した環境では、package API から solver を実行できます。

```python
from space_logistics_optimization.milp.solve import solve_oos_milp

result = solve_oos_milp(
    dataset,
    solver="pyscipopt",
    time_limit_s=120,
)
print(result.status)
print(result.objective_value)
```

`pyscipopt` または Pyomo-compatible solver backend が無い環境では、library import と artifact validation tests のみを実行してください。

## 5. CPN-Z3 連携 artifact

CPN-Z3 に渡す MILP result bundle は CLI で生成できます。

```bash
PYTHONPATH=src python -m space_logistics_optimization.cli.export_milp_bundle \
  --candidate-json tests/fixtures/sarton_ch4_rev5_payload100_refill/candidates/mandatory4_payload100_refill_candidate_v4.json \
  --objective-json tests/fixtures/sarton_ch4_rev5_payload100_refill/solve/objective_breakdown.json \
  --solve-result-json tests/fixtures/sarton_ch4_rev5_payload100_refill/solve/solve_result.json \
  --output /tmp/milp_result_bundle.json
```

この bundle は `space_logistics.milp_result_bundle.v1` schema に従います。

## 6. Visualization

```bash
python tools/sarton_ch4_compare_visuals.py \
  --candidate-json tests/fixtures/sarton_ch4_rev5_payload100_refill/candidates/mandatory4_payload100_refill_candidate_v4.json \
  --objective-json tests/fixtures/sarton_ch4_rev5_payload100_refill/solve/objective_breakdown.json \
  --outdir /tmp/sarton_ch4_figures
```

`tools/oos_visualize.py` は retained utility ですが、Rev7 paper route では `space_logistics_optimization.visualization.sarton_ch4` と fixture-based tests が primary boundary です。

## 7. Research release

三 package の研究用 artifact は `gmcnf-interface` が一括生成します。この
repository からは thin delegate を実行します。

```bash
make research-release
```

artifact は三つの wheel と source snapshot、代表 config/result、viewer
bundle、単一 `manifest.json`、`SHA256SUMS` を含みます。SLO の source commit
または archive hash、dirty state、solver version/seed/options、canonical
problem/route/IR hash が記録されます。生成済み `analysis/`、`old/`、solver
`.lp`、cache は配布対象外です。
