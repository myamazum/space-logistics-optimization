# space-logistics-optimization

Python tooling and sample data sets for studying on-orbit servicing (OOS) logistics and integrated space mission planning with Pyomo-based mixed-integer optimization models.

For the Sarton Chapter 4 comparison line, this repository is the **MILP producer**. `cpn-z3-solver` is the **bounded-verification consumer** that checks the fixed MILP-selected route/service action tuple set.

## Development branch (0.2.2)

This branch starts from the latest upstream main (Masafumi Isaji,
`bf29ce24f2aedfc9877fdcfc1bf9bd996517c316`). It preserves the upstream
generic mission planner and ALC implementation and adds the recovered,
verified GMCNF/MILP producer. See
[the integration record](docs/upstream-dev-integration.md) and
[the compatibility contract](COMPATIBILITY.md).
Use the current package interface for GMCNF/OOS; the upstream original
installation and citations are in [the upstream README](docs/upstream/README.md).

## Closed V7 scope (historical)

V7 is frozen as research release `rev7-final`.
V7 verification: `PASS`. Release readiness: `PASS`. The canonical SLO closeout is
[`docs/v7-closeout.md`](docs/v7-closeout.md).

```text
SLO: optimize a candidate schedule for the Sarton Ch.4-inspired visible/labeled GEO reconstruction.
CPN-Z3: verify the fixed selected route/service action tuple set under bounded resource and procedure constraints.
Not claimed: CPN-Z3 free-search optimality, equality of all continuous MILP variables, full state-trace equality, or exact reproduction of Sarton's private 10-customer data set.
```

## Features

- Generalized multi-commodity network flow (GMCNF) and OOS scheduling formulations
- Sarton Ch.4 visible/labeled 8-GEO dataset builder
- MILP solve API that exports a `MilpResultBundle` for CPN-Z3 verification
- Solver runners that produce objective-component breakdowns
- Visualization helpers for mission timelines and solver outputs
- Canonical GMCNF v1 revision 2 adapter, physical MILP mode, common trace/replay,
  and research-release workflow ([details](docs/gmcnf-rev8.md)); the
  Rev8-3 semantic parity findings are closed in
  [the audit resolution](docs/gmcnf-rev8-3-audit-resolution.md)

## Installation

Linux or WSL is recommended. The repository supports a Conda environment file
and a standard editable pip installation.

### Conda environment file

```bash
conda env create -f environment.yml
conda activate spacelogistics-py
python -m pip install /path/to/gmcnf_interface-0.2.2-py3-none-any.whl
python -m pip install -e '.[dev,solver,visualization]'
python -m pytest -q tests/library tests/artifacts tests/solver
```

### Locked editable development install

```bash
conda create -n slpy python=3.11
conda activate slpy
python -m pip install /path/to/gmcnf_interface-0.2.2-py3-none-any.whl
python -m pip install \
  --constraint requirements/rev7-dev-constraints.txt \
  -e '.[dev,solver,visualization]'
python -m pip check
python -m pytest -q tests/library tests/artifacts tests/solver
```

Version 0.2.2 incorporates the verification contract changes and
uses the exact `gmcnf-interface==0.2.2` dependency, shared with CPN-Z3.
Build the interface wheel from the corresponding source checkout, then install
SLO. No source compatibility patch is needed. An older wheel without the
shared invariant and alias normalization APIs is not supported.
[Compatibility and supported subset](COMPATIBILITY.md) describe the checked
consumer revisions and semantics.


### Solvers

Most examples rely on a mixed-integer optimization solver. Commercial solvers such as Gurobi and CPLEX typically offer better performance when available. Open-source solvers such as SCIP and HiGHS can also be used for supported model classes.

- SCIP: `docs/scip_installation_on_linux.md`
- Gurobi: `docs/gurobi_installation_on_linux.md`
- Windows/WSL notes: `docs/windows_installation_guide.md`

## Sarton Ch.4 route table

This repository does **not** own the canonical route opportunity table. Use the table provided by `cpn-z3-solver`:

```text
cpn-z3-solver/config/v4/sarton/canonical/sarton_ch4_route_opportunities.csv
```

Pass it explicitly:

```bash
export SARTON_CH4_ROUTE_TABLE=/path/to/cpn-z3-solver/config/v4/sarton/canonical/sarton_ch4_route_opportunities.csv
```

or in Python:

```python
from space_logistics_optimization.datasets.sarton_ch4 import build_visible_labeled_8geo_dataset

dataset = build_visible_labeled_8geo_dataset(route_table="/path/to/sarton_ch4_route_opportunities.csv")
```

## Verification and research release

For the local package subset, run:

```bash
python -m pytest -q tests/library tests/artifacts tests/solver
```

For the complete maintained SLO inventory, install the exact CPN-Z3 checkout
and the verification extras, then use the shared requirement registry:

```bash
python -m pip install '/path/to/cpn-z3-solver[smt]' -e '.[solver,verification]'
python scripts/run_verification.py --cpn /path/to/cpn-z3-solver
```

See [Compatibility](COMPATIBILITY.md) for pinned source identities and the
locked verification environment.

The cross-package research artifact is assembled by `gmcnf-interface`. This
repository provides a thin delegate so the same command works here:

```bash
make research-release
```

Sibling checkout locations and the Python interpreter are configurable:

```bash
make research-release \
  INTERFACE_ROOT=/path/to/gmcnf-interface \
  CPN_ROOT=/path/to/cpn-z3-solver \
  PYTHON=/path/to/python
```

The research release builds one wheel per package, records source and scientific
input hashes, runs representative paired MILP/CPN-Z3 cases and common replay,
and emits a flat ZIP with `manifest.json` and `SHA256SUMS`. Historical strict
handoff, nested-manifest, signing, and byte-identical double-build tooling is
not part of the active SLO path.

## General usage

For the maintained Sarton Ch.4 route, build the dataset through the package API and call the solver facade. The route table must be supplied explicitly.

```python
from space_logistics_optimization.datasets.sarton_ch4 import build_visible_labeled_8geo_dataset
from space_logistics_optimization.milp.solve import solve_oos_milp

dataset = build_visible_labeled_8geo_dataset(
    route_table="/path/to/sarton_ch4_route_opportunities.csv",
    payload_capacity_kg=100.0,
)
result = solve_oos_milp(dataset, solver="pyscipopt", time_limit_s=120)
print(result.status)
```

For artifact exchange with CPN-Z3, use the bundle exporter:

```bash
PYTHONPATH=src python -m space_logistics_optimization.cli.export_milp_bundle \
  --candidate-json tests/fixtures/sarton_ch4_rev5_payload100_refill/candidates/mandatory4_payload100_refill_candidate_v4.json \
  --objective-json tests/fixtures/sarton_ch4_rev5_payload100_refill/solve/objective_breakdown.json \
  --solve-result-json tests/fixtures/sarton_ch4_rev5_payload100_refill/solve/solve_result.json \
  --scenario ../cpn-z3-solver/analysis/cases/sarton_ch4_rev5_payload100_refill/canonical/scenario.yaml \
  --route-table ../cpn-z3-solver/config/v4/sarton/canonical/sarton_ch4_route_opportunities.csv \
  --objective-contract-json ../cpn-z3-solver/config/v4/sarton/canonical/sarton_ch4_action_profit_usd.v1.json \
  --output /tmp/milp_result_bundle.json
```

For viewer-centered reporting, export a MILP-owned viewer artifact. The optional
enumeration summary may be the CPN-Z3 V7 final `divergence_summary.json`; action
scores remain separate from the full MILP objective.

```bash
PYTHONPATH=src python -m space_logistics_optimization.cli.export_viewer_artifact \
  --milp-bundle /tmp/milp_result_bundle.json \
  --enumeration-summary ../cpn-z3-solver/analysis/v4_rev77/divergence/divergence_summary.json \
  --output /tmp/milp_viewer_artifact.json
```

Explore results with JSON summaries, exported CSVs, and maintained tools under `tools/`.

## Project structure

- `src/space_logistics_optimization/` — maintained package namespace
- `src/gmcnf_oos_rev2.py`, `src/solver_oos_rev2.py` — compatibility wrappers for existing solver workflows
- `data/dataset_sarton_ch4_shortterm_visible.py` — retained Sarton Ch.4 dataset module used by smoke tests
- `docs/` — compact current model notes, user guides, solver installation notes, and Rev7 curation notes
- `tests/` — regression checks for the library, solver, artifacts, visualization contracts, and retained fixtures
- `tools/` — maintained post-processing and visualization utilities
- `notebooks/` — Sarton Ch.4 comparison notebooks used for research analysis

## Documentation

- `docs/README.md`
- `docs/v7-closeout.md`
- `docs/release-zip-layout-rev7.md`
- `docs/UserGuide.md`
- `docs/model-notes-rev7.md`
- `docs/tutorial.md`

## Development status

- The maintained Sarton Ch.4 dataset, MILP solve facade, artifact exporter, and visualization route are under `src/space_logistics_optimization/`.
- Chapter 5/6 exploratory and pre-Rev7 root-level development assets are excluded from the curated source release unless explicitly referenced by current tests or documentation.
- The Rev7 paper-facing Sarton Ch.4 route is an 8 visible/labeled GEO reconstruction, not a full private 10-customer reproduction.

## V7 final MILP/CPN-Z3 objective comparison policy

When comparing with relaxed CPN-Z3 enumeration, distinguish the MILP full objective from the route/service action score. The main V7 metric is CPN-Z3 forward-witness loss/regret against the MILP action-score baseline. See `docs/v7-closeout.md`.

The CPN-Z3 viewer should be the report surface for the combined result. Use
`cpn-z3-solver` to serve `/#/sarton-ch4-rev5`; use this repository to export
MILP-owned bundles and viewer artifacts for that page.

The historical V7 MILP viewer artifact also exports a two-commodity `resource_model`.
`service_payload_kg` is identified as customer monopropellant and its current
depot loading constraint is enabled. Route `propellant_kg` is identified as
servicer bipropellant consumption, but the MILP currently has no propulsion-tank
balance or depot-to-servicer bipropellant refill constraint. The artifact marks
route consumption as fixed/precomputed and does not claim wet-mass-dependent
fuel scaling.

Action-score fields remain `null` unless an explicit CPN-Z3 enumeration summary
provides `candidate_action_score_usd`. The exporter does not substitute the full
MILP objective for a missing action score.

## Upstream attribution

The original upstream README retains the citation instructions, BibTeX entries,
and NSF acknowledgment: [upstream README](docs/upstream/README.md).
The upstream generic mission-planning source, its original tests and its
MIT license notices are retained. For the original Poetry environment,
see [upstream environment](docs/upstream-dev-integration.md).

## License

Distributed under the terms of the license in `LICENSE`.
