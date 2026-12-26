# Reproducing tests and research results

SLO generates mission plans using MILP. The shared `gmcnf-interface` library
provides the GMCNF input schemas, route table, intermediate representation (IR),
execution trace format and trace validation. The compatible version is 0.2.2.
See the [tested revisions](COMPATIBILITY.md) for the exact commits.

For the Sarton Chapter 4 example, CPN-Z3 provides the following route table:

```text
cpn-z3-solver/config/v4/sarton/canonical/sarton_ch4_route_opportunities.csv
```

Supply its path via the `route_table` argument or the
`SARTON_CH4_ROUTE_TABLE` environment variable.

## Verification tests

Install the dependency revisions specified in [requirements/cpn-source-lock.json](requirements/cpn-source-lock.json).
Run the SLO tests registered in the CPN-Z3 verification suite:

```bash
python -m pip install /path/to/gmcnf-interface '/path/to/cpn-z3-solver[smt]'
python -m pip install --constraint requirements/verification-constraints.txt -e '.[solver,verification]'
python -m pip check
python scripts/run_verification.py --cpn /path/to/cpn-z3-solver
```

The script uses the test registry, independent reference calculation, and
route table from the specified CPN-Z3 checkout. It compares the required test
IDs with the JUnit XML results, checks that each registered test file was
executed, and fails if any tests are missing, skipped, duplicated or failing.
Reports are written to `verification-output/`. The full test suites of
CPN-Z3 and gmcnf-interface, and the Lean theorem checks, are outside the scope
of this command.

For installation and small examples, see the [How-to guide](docs/UserGuide.md).
For the tests and their relationship to requirements, see [Verification](docs/verification.md).

## Research release

Build the archive containing SLO, gmcnf-interface and CPN-Z3 from any of the
three sibling repositories:

```bash
make research-release
```

In SLO, this target invokes the corresponding build process provided by
gmcnf-interface. Specify the checkout locations and Python interpreter if
necessary:

```bash
make research-release \
  INTERFACE_ROOT=/path/to/gmcnf-interface \
  CPN_ROOT=/path/to/cpn-z3-solver \
  PYTHON=/path/to/python
```

The build process creates a wheel and a source snapshot for each package.
It runs representative cases using MILP and CPN-Z3 and includes the normalized
problem, route table, IR, execution traces, trace validation report, solver
status and visualization data. The manifest records package versions, source
revisions, uncommitted changes, file hashes, solver versions and options, and
random seeds. `SHA256SUMS` lists the checksums of the files in the archive.

This archive contains selected evidence for reproducing the research results.
The complete verification suite can be run separately. The release procedure
does not require HMAC signatures, an offline wheelhouse, a clean working tree,
nested archives, or two byte-identical builds.
