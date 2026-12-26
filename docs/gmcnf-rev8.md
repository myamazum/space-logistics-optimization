# GMCNF Rev8 MILP producer

Version 0.2.2 consumes the refactored `gmcnf-interface` build `0.2.2` as the sole problem, route,
IR, trace, replay, and viewer contract owner. The adapter lowers canonical
indices and affine fuel coefficients into Pyomo; it never recomputes route
physics.

Implemented physical semantics:

- finite node inventory, vehicle load/tank capacity, reserve, and conservation;
- high-thrust wet-mass affine fuel and canonical fixed consumption;
- route, service, and service-owned variable-transfer actions;
- exact fixed-candidate and constrained free-search modes;
- canonical mission goals and supported invariants as MILP constraints;
- full snapshots, wet-mass provenance, solver status/version/runtime, common
  trace export, replay, and Rev7 dual export.

Refill is never inferred merely from parking-node co-location. A refill must be
declared as `PhysicalEffect.variable_transfers` on a canonical service. Explicit
node/vehicle endpoints restrict the service binding. Route-level transfers,
autonomous or unbound machine transitions, direct machine-transition effects,
unsupported objective coverage, and unsupported transfer directions fail at
compile time instead of receiving different MILP/CPN meanings.

Every service transfer and negative fixed service effect reserves its source stock at each boundary in the half-open interval [start, finish):
`node_to_vehicle` reserves node inventory and `vehicle_to_node` reserves vehicle load.
An incoming action that completes in the same step therefore cannot finance an
outgoing action. Services with no required vehicle type, required tool, or
variable transfer are node-only processes; they are outside the Rev8
publication subset and fail during SLO lowering instead of acquiring an
implicit vehicle binding. Commodities with `scope: global` are likewise outside
the Rev8 subset and are rejected explicitly rather than being treated as
duplicated node/vehicle resources.

A solver `optimal` result after fixing a candidate proves only the fixed
subproblem. The exported original-problem claim is therefore `feasible`; global
`optimal` is emitted only for an unfixed optimization solve.

Shared resource-bound invariants use the canonical `inventory_bound` syntax
and are imposed at every boundary including the initial and terminal states.
The MILP uses continuous resource variables and numerical feasibility
tolerances. Standalone or guarded machine transitions, state-changing services
of multiple steps, and indivisible asset/count commodities are outside the
supported MILP subset. See [COMPATIBILITY.md](../COMPATIBILITY.md).

## Verification

```bash
PYTHONPATH=/path/to/gmcnf-interface/src:src \
python -m pytest -q tests/library tests/artifacts tests/solver
```

Cross-solver representative cases live in the canonical interface repository.
The research release retains the physical visible-8 case, a fast paired smoke
case, and the aggregate start-state regression table. The wider experimental
case catalog remains runnable independently of packaging.

## Rev8 research release

The three-package artifact is assembled by the canonical interface repository.
This repository delegates to it:

```bash
make research-release
```

It builds the exact `space-logistics-optimization==0.2.2` wheel, records the
source commit or archive hash and dirty state, and includes the wheel and source
snapshot in a flat research ZIP. A single manifest and top-level `SHA256SUMS`
bind the packages, canonical inputs, solver settings, paired traces, replay
report, and viewer artifact. A fresh environment smoke run is performed once.
Strict supply-chain mechanisms such as nested self-hashed handoffs, HMAC keys,
offline wheelhouses, and byte-identical double builds are intentionally outside
the research-release threat model.
