# Integration with upstream

## Source revisions and scope

- Upstream: `masaisaji/space-logistics-optimization`, branch `main`,
  commit `bf29ce24f2aedfc9877fdcfc1bf9bd996517c316`.
- The fork's `main` was at the same commit. The `dev` branch was created
  from that commit. The separate simplified branch was not merged.
- The GMCNF/MILP implementation (version 0.2.2, source tree
  `07e3f7f4c86eef4d76c26483ca9c879099d9dfd6`) had previously been tested
  against the refactored CPN-Z3 source tree
  `af5fb0d42e25146758b2a71d2356a1222555ac84`.
- The tested `dev-tcpn` commit has the same CPN-Z3 source tree. The tests use
  gmcnf-interface 0.2.2 and CPN-Z3 3.0.0 without compatibility patches.
  See the [specified commits and file hashes](../requirements/cpn-source-lock.json).

The upstream Pyomo models, spacecraft design, network construction,
optimization and Augmented Lagrangian Coordination (ALC) modules are retained,
together with the original tests. The original Poetry configuration is
preserved in `upstream-env/`. The root directory contains the packaging
configuration of the current installable SLO package.

To use the original Poetry environment, check out upstream commit bf29ce2
separately and follow the [upstream README](upstream/README.md). The original
MIT license notices and citation information are retained. The integration
tests do not cover the complete upstream continuous optimization and
decomposition algorithms.

The current SLO package is located in `src/space_logistics_optimization/`.
The integration retains its tests, research inputs, tools and documentation.
Generated analysis files, LP files, archived papers and duplicate source
snapshots were omitted.

## Incorporated corrections

| Requirement | Implementation and verification |
| --- | --- |
| Input specification | Validate the typed problem, route table and IR. Reject contradictory duplicate values and unsupported model types. |
| Completion and arrival deadlines | Require service completion or route arrival at or before the specified deadline. Use the final time step if omitted. Compare both fixed and unrestricted MILP plans with an independent reference calculation. |
| Vehicle eligibility and mutual exclusion | Restrict action candidates to eligible vehicles. Prevent overlapping actions on one vehicle while permitting concurrent actions on different vehicles. |
| Resource conservation and availability | Account for changes in onboard mass and propellant. Apply inventory bounds at each discrete time. Constrain the sum of resource withdrawals during active services by the source inventory. Compare with independent calculations and trace validation. |
| Fixed plans | Reject ambiguous, malformed, fractional or contradictory identifiers and time indices, and duplicate action records. Distinguish unspecified transfer quantities from explicitly specified zero quantities. |
| Solver results | Classify termination conditions, distinguish feasibility from optimality, and verify execution traces and JUnit results. Calculate expected results independently of the shared input conversion. |

The solver source remains the previously tested 0.2.2 implementation. The SLO
verification script uses the original CPN-Z3 test registry and the JUnit
result checks. It verifies the hashes of the reference files and of the SLO
source files before and after execution.

## Verification scope

The CPN-Z3 test registry specifies 25 SLO test files for execution and four
excluded files. Two of the excluded files are upstream tests:

- `tests/test_cvx_ncvx_decomposition.py`
- `tests/test_opt_w_fixed_sc_design.py`

Both files are present in the integrated repository and require the upstream
optimization environment and its solvers. Two historical OOS tests
(`tests/test_gmcnf_oos_ch6.py` and `tests/test_gmcnf_oos_checklist.py`)
depend on a missing dataset or an obsolete API. The earlier exclusion reason
concerning missing ALC source files refers to the previous archive. All four
files remain excluded by the specified CPN-Z3 test registry, and no passing
result is recorded for them. The ALC module's own tests are also outside that
registry.

The SLO tests cover the specified input classes and finite-horizon problems
supported by the CPN-Z3 Grid adapter. They do not establish equivalence for
arbitrary models or exact MILP optimality for all missions. The full CPN-Z3
test suite and Lean theorem checks are separate. See [Compatibility](../COMPATIBILITY.md).
