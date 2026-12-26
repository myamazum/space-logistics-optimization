# Compatibility

| Component | Tested version and revision |
| --- | --- |
| space-logistics-optimization | 0.2.2, `dev` (based on upstream `main`, with the GMCNF/MILP implementation) |
| gmcnf-interface | 0.2.2, [fe32c42](https://github.com/myamazum/gmcnf-interface/commit/fe32c42d107ceb20cf3702ca69354098b41f0866) |
| cpn-z3-solver | 3.0.0, [f183c17](https://github.com/myamazum/cpn-z3-solver-dev/commit/f183c1799257e9a85a024ec0b5b8dcbe18860dee) (`dev-tcpn`) |

The tested CPN-Z3 commit has the same source tree as the previously verified
refactoring commit (af5fb0d4). The exact revisions and file hashes are recorded
in [requirements/cpn-source-lock.json](requirements/cpn-source-lock.json).
Install both dependencies from the specified commits. No compatibility patch
is required.

## Model assumptions and supported features

- The problem, route table, and intermediate representation (IR) use version 1,
  revision 2 of their schemas. The adapter checks their identities and consistency,
  including the order of commodities in the IR. Values repeated in a compiled
  input must agree with the original typed data.
- The interface computes the coefficients of the propellant consumption model.
  SLO reconstructs the common IR from the supplied data to check consistency.
  The SLO MILP adapter does not perform orbit propagation. Exported traces
  include the versions of SLO and the interface.
- Resource changes due to a route are applied at the first time step after
  departure. Changes due to a service are applied upon completion. For each
  discrete time in the half-open service interval, the sum of quantities required
  by active transfers and negative fixed resource changes must be available at
  their source. Incoming and outgoing quantities are accounted for separately.
  Upper bounds for resource production are derived from the finite set of
  actions and the permitted production per action.
- Inventory bounds specified as invariants apply at every discrete time,
  including the initial and final states.
- The finite-state machine (FSM) model shared with CPN-Z3 Grid supports one-step
  services explicitly associated with transitions via `attrs.service_id`.
  Standalone transitions, transition-specific guards or effects, autonomous
  transitions, and multi-step services associated with state transitions are
  rejected. Multi-step services without state transitions are supported.
- Commodities with `scope: global`, services without a vehicle, variable
  transfers during routes, and indivisible integer quantities (asset/count)
  are unsupported by this MILP adapter. The general Native TCPN model and
  affine transformations beyond the supported route and service effects are
  outside its scope.
- The MILP uses floating-point arithmetic and the solver's feasibility
  tolerances. Exact equivalence over rational or integer domains has not been
  established by these tests.
- For comparisons with the specified dependency revisions, regenerate the
  route table, IR and execution traces from the same problem and interface
  build. Earlier results may contain hashes and package versions that differ.

## Deadline semantics

For a `service_completed` goal with deadline `d`, at least one selected service
must satisfy `start + duration <= d`. For `route_used`, the specified route
must be selected and satisfy `arrival <= d`. A completion or arrival exactly
at the deadline is permitted. If the deadline is omitted, it is set to the
final time step. If there are no eligible candidates, the goal makes the
problem infeasible.

The tested CPN-Z3 Grid adapter enforces the same deadlines. An independent
reference calculation using the original problem input checks deadlines
before, at, and after completion or arrival, as well as omitted deadlines.
SLO tests both with and without fixing the candidate plan. Shared trace
validation provides an additional check. The interface rejects malformed or
contradictory action records before they are mapped to MILP decision variables.

## Installation and testing

The default pytest configuration runs the package-level tests. To include the
integration tests and Sarton scenario tests, install the specified dependency
revisions and run the SLO verification script:

```bash
python -m pip install /path/to/gmcnf-interface '/path/to/cpn-z3-solver[smt]'
python -m pip install --constraint requirements/verification-constraints.txt -e '.[solver,verification]'
python -m pip check
python scripts/run_verification.py --cpn /path/to/cpn-z3-solver
```

The script uses the existing CPN-Z3 test registry, checks the hashes of the
reference files, and detects missing, skipped, duplicate, and failing tests.
Four excluded test files are described in the [upstream integration record](docs/upstream-dev-integration.md).
Testing the general-purpose mission planning and ALC modules requires the
upstream software environment.

GitHub Actions checks out both private dependencies at the specified commits.
It requires credentials with read-only access to repository contents
(`GMCNF_INTERFACE_READ_TOKEN` and `CPN_Z3_READ_TOKEN`). Store the credentials
as secrets outside the source code. The SLO repository does not include the
private CPN-Z3 source or reference inputs.
