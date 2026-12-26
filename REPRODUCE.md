# Rev8 Research Reproduction

`space-logistics-optimization` is the MILP producer. Canonical GMCNF schemas,
route/IR compilation, common trace, and replay are provided by the exact
`gmcnf-interface==0.2.2` dependency with the tested build `0.2.2`. The Sarton route opportunity table is
provided by `cpn-z3-solver`:

```text
cpn-z3-solver/config/v4/sarton/canonical/sarton_ch4_route_opportunities.csv
```

Pass that file explicitly with `route_table=...` or with
`SARTON_CH4_ROUTE_TABLE` for legacy Sarton entry points.

## Development verification

Install the exact separate CPN-Z3 and interface checkouts identified in
[the source lock](requirements/cpn-source-lock.json). Then run the maintained
SLO portion of the requirement-driven test suite:

```bash
python -m pip install /path/to/gmcnf-interface '/path/to/cpn-z3-solver[smt]'
python -m pip install --constraint requirements/verification-constraints.txt -e '.[solver,verification]'
python -m pip check
python scripts/run_verification.py --cpn /path/to/cpn-z3-solver
```

The runner uses the original CPN registry, source-level independent reference
and canonical table from the specified checkout. It checks individual
mandatory case IDs against JUnit results, requires every active file, and
rejects skipped tests. Local verification reports are in `verification-output/`.
It does not run the other repositories' complete suites or the Lean audit.

## Research release

Build the three-package research artifact from any of the sibling repositories:

```bash
make research-release
```

From this repository the target delegates to `gmcnf-interface`. Override
checkout locations or the interpreter when necessary:

```bash
make research-release \
  INTERFACE_ROOT=/path/to/gmcnf-interface \
  CPN_ROOT=/path/to/cpn-z3-solver \
  PYTHON=/path/to/python
```

The active release path builds one wheel for each package, takes one source
snapshot for each repository, runs representative paired MILP/CPN-Z3 cases,
and retains the normalized problem, route table, common IR, execution traces,
replay report, solver status, and viewer bundle. Its single manifest records
package versions and commits, dirty state, wheel/source hashes, solver versions,
seeds/options, and problem/route/IR hashes. `SHA256SUMS` covers the flat
artifact payload.

Release packaging is intentionally separate from the wider experimental test
catalog. HMAC signing, an offline wheelhouse, nested handoffs, clean-worktree
hard failures, and byte-identical double builds are not required for the
research release.
