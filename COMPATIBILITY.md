# Compatibility

| Component | Tested revision |
| --- | --- |
| space-logistics-optimization | 0.2.2, `dev` (upstream main plus recovered GMCNF/MILP producer) |
| gmcnf-interface | 0.2.2, [fe32c42](https://github.com/myamazum/gmcnf-interface/commit/fe32c42d107ceb20cf3702ca69354098b41f0866) |
| cpn-z3-solver | 3.0.0, [f183c17](https://github.com/myamazum/cpn-z3-solver-dev/commit/f183c1799257e9a85a024ec0b5b8dcbe18860dee) (dev-tcpn) |

The CPN-Z3 dev-tcpn commit has the same source tree as the previously
verified public-cleanup refactor (af5fb0d4). The interface and CPN source
identities are recorded in [the verification lock](requirements/cpn-source-lock.json).
Install the exact interface and CPN-Z3 builds from their authorized source
checkouts; SLO has no source compatibility patch.

## Shared model and supported MILP subset

- The canonical problem, route table and IR retain v1 revision 2. The adapter
  validates their identities and consistency and uses the IR commodity order.
  Duplicate flattened fields may not contradict the corresponding typed input.
- Route physics coefficients are compiled by the interface. SLO reconstructs
  the common IR from the supplied physics records to check it without computing
  or propagating trajectories. All new traces contain the actual producer and
  interface build versions.
- A route effect is applied at the first boundary following departure.
  Service effects are applied at completion. Gross required source stock for
  transfers and negative fixed service effects remains reserved at every
  boundary from start through the last active step. Resource receipt and
  withdrawal terms are distinct. The MILP bounds repeatable resource production
  using the finite action candidate sets.
- All-boundary inventory invariants use the canonical normalization and
  apply at step zero, every intermediate step and the terminal step.
- The shared Grid FSM subset binds one-step node-local services explicitly to
  machine transitions using transition attrs.service_id. Standalone transitions,
  explicit transition guards or effects, autonomous transitions and multi-step
  state-changing services are rejected. Pure multi-step services without a
  machine binding remain supported.
- Global commodities, node-only processes, route variable transfers and
  indivisible asset/count commodities are unsupported in this MILP adapter.
  Native TCPN and general affine transformations outside the canonical route and
  service contracts are outside this revision.
- MILP resource quantities use floating-point solver arithmetic; exact
  rational and integer-domain equivalence is outside the verified claim.
- The earlier route/IR/trace artifacts can contain old producer identities and
  hashes; regenerate them from the same canonical problem and interface build
  for a new paired run. Prior release evidence remains historical.

For a service_completed goal with a step `d`, a selected service must satisfy
`start + duration <= d`. For route_used, the selected route must satisfy
`arrival <= d`. The boundary is inclusive and an omitted step means the
terminal boundary. A requested goal with no eligible candidate is infeasible.
The current CPN-Z3 Grid adapter enforces the same deadlines. The independent
raw-input reference exercises early, exact, late and omitted deadlines in
fixed and free search; common replay is an additional check, not the reference.
Invalid or contradictory fixed candidate rows are rejected by the shared
interface contract before reduction to MILP decision variables.

## Installation and testing

The default pytest target runs the maintained local package subset. To run the
entire SLO portion of the CPN-owned verification registry (including
cross-package and Sarton smoke tests), install the pinned checkouts:

```bash
python -m pip install /path/to/gmcnf-interface '/path/to/cpn-z3-solver[smt]'
python -m pip install --constraint requirements/verification-constraints.txt -e '.[solver,verification]'
python -m pip check
python scripts/run_verification.py --cpn /path/to/cpn-z3-solver
```

The runner checks the original CPN verification input identities, does not
duplicate the test registry, and fails on missing, skipped, duplicate, or
failing cases. The four excluded legacy SLO tests are explained in
[the integration record](docs/upstream-dev-integration.md). The upstream
generic Pyomo/ALC software is a separate scope.

GitHub Actions checks out both private dependencies at the pinned commits.
It requires read-only Contents credentials supplied as
`GMCNF_INTERFACE_READ_TOKEN` and `CPN_Z3_READ_TOKEN`. Do not put tokens into
the repository. No private CPN source or raw input is bundled in SLO.
