# Upstream / dev integration

## Source baseline and scope

- Upstream: masaisaji/space-logistics-optimization, default branch `main`,
  commit `bf29ce24f2aedfc9877fdcfc1bf9bd996517c316`.
- The fork main was already at this exact commit; the new dev branch
  derives directly from it. The separate simplified branch is not merged.
- Recovered SLO producer: 0.2.2, verified source tree
  `07e3f7f4c86eef4d76c26483ca9c879099d9dfd6`, previously tested against the
  refactor tree `af5fb0d42e25146758b2a71d2356a1222555ac84`.
- The current CPN-Z3 dev-tcpn uses that same tree. Interface 0.2.2 and CPN-Z3
  3.0.0 are installed without source compatibility patches. See the
  [pinned source lock](../requirements/cpn-source-lock.json).

The upstream generic Pyomo modeller, component designer, network builder,
optimizer, ALC source and original tests remain in place. The existing
upstream Poetry configuration was moved intact to `upstream-env/` because
the root packaging is now the installable SLO producer. For an unchanged
original Poetry workflow, use a separate checkout at bf29ce2 and follow
the [upstream README](upstream/README.md). The original MIT notices and
citation requirements are retained. This integration does not claim to
validate the full original continuous optimization/decomposition stack.

The modern package lives in `src/space_logistics_optimization/`. Recover
its maintained tests, research inputs, tools and documentation, not generated
historic analysis / LP outputs, archive PDFs, or nested copies of old code.
The original upstream generic code is not replaced by the older archive's
versions.

## Recovered corrections

| Requirement | SLO implementation / verification |
| --- | --- |
| Input contract | Typed problem, route table and IR; reject contradictory flattened input and unsupported model classes. |
| Inclusive completion deadlines | Filter service completions by start + duration <= step, route use by arrival <= step; omitted step is terminal. Independent raw-input boundary tests compare free and fixed MILP. |
| Vehicle binding and exclusivity | Explicit required vehicle eligibility, no overlapping occupied steps for one vehicle; separate vehicles may execute concurrently. |
| Resource conservation, fuel, inventory | Route mass/propellant effects; all-boundary inventory bounds, aggregate stock reservation over active intervals; independent numerical predictions and trace checks. |
| Fixed candidate | Shared interface rejects ambiguous, invalid, fractional, duplicated or contradictory rows before MILP reduction; unknown amounts and explicit zero are distinguished. |
| Status and evidence | Do not claim feasibility/optimality from unknown or non-feasible termination; validate trace and JUnit records; shared input compilation is not the independent oracle. |

The recovered package-level model source remains the previously verified
0.2.2 implementation. The new runner uses the original CPN plan and its
JUnit acceptance logic. It verifies all locked input blobs before and
after the run and compares SLO source digests. It is a SLO-only test run;
full CPN-Z3 and Lean are not rerun by it.

## Verification boundaries

The CPN registry declares 25 active SLO files. The two original upstream
tests (`tests/test_cvx_ncvx_decomposition.py`,
`tests/test_opt_w_fixed_sc_design.py`) are now present at their latest
upstream revisions. They are outside the recovered canonical GMCNF/MILP
scope and need the original optimization environment and solvers. Two
other historical OOS tests (`tests/test_gmcnf_oos_ch6.py`,
`tests/test_gmcnf_oos_checklist.py`) still need missing legacy data/API.
These four files are explicitly excluded by the pinned CPN registry;
its earlier missing-ALC explanation applies to the old archive, not this
upstream integration. Their exclusion is not a passing result.
The ALC subtree's own tests are likewise retained outside the CPN registry.

The current SLO test run does not prove arbitrary input/model equivalence
or MILP optimality for all missions. It covers the declared bounded,
supported Grid-compatible cases. See [Compatibility](../COMPATIBILITY.md).
