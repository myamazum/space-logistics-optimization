# Rev8: GMCNF-based MILP implementation (historical)

This document records the Rev8 implementation. For current behavior, see [Compatibility](../COMPATIBILITY.md) and [API](api.md).

Version 0.2.2 uses the problem, route table, IR and execution trace schemas, as well as the validation functions, provided by `gmcnf-interface` 0.2.2. The adapter converts the shared index sets and affine propellant consumption coefficients into a Pyomo model using the supplied route data.

Supported constraints and features:

- finite node inventories, vehicle load and tank capacities, minimum propellant reserves, and resource balances;
- affine propellant consumption as a function of wet mass for high-thrust transfers, and fixed propellant consumption;
- route, service, and variable transfers associated with services;
- optimization with and without a fixed candidate plan;
- mission goals and supported invariants expressed as MILP constraints;
- state data at every discrete time, wet mass used to compute propellant consumption, solver status, version and runtime, execution
  trace export and validation, and export in the Rev7 format.

The presence of a vehicle at a parking node does not imply that refilling is available. A refill must be
declared as `PhysicalEffect.variable_transfers` in a service definition. Specifying the source and destination of a transfer restricts the eligible vehicles and nodes. Variable transfers during routes,
autonomous or unbound machine transitions, direct machine-transition effects,
unsupported objective coverage, and unsupported transfer directions fail at
compile time instead of being interpreted differently by the MILP and CPN-Z3 adapters.

Every service transfer and negative fixed service effect reserves its source stock at each discrete time in the half-open interval [start, finish):
`node_to_vehicle` reserves node inventory and `vehicle_to_node` reserves vehicle load.
An incoming action that completes in the same step therefore cannot supply resources to an outgoing action in that step. Services with no required vehicle type, required tool, or
variable transfer are node-only processes; they are outside the input classes supported by Rev8 and are rejected during conversion to the MILP input format. Commodities with `scope: global` are likewise outside
the Rev8 subset and are rejected explicitly rather than being treated as
duplicated node/vehicle resources.

If the solver reports `optimal` for a fixed candidate plan, the result establishes optimality only for the restricted problem. The reported `optimality_claim` is therefore `feasible`. The result can be reported as `optimal` for the original problem when the MILP is solved without fixing a candidate plan, subject to numerical tolerances.

Inventory bounds specified as invariants use `inventory_bound`
and are imposed at each discrete time, including the initial and final states.
The MILP uses continuous resource variables and numerical feasibility
tolerances. Standalone or guarded machine transitions, state-changing services
of multiple steps, and indivisible asset/count commodities are outside the
supported MILP subset. See [COMPATIBILITY.md](../COMPATIBILITY.md).

## Verification

```bash
PYTHONPATH=/path/to/gmcnf-interface/src:src \
python -m pytest -q tests/library tests/artifacts tests/solver
```

Representative cases for comparing the solvers are stored in the interface repository.
The research release retains the GMCNF-based scenario with eight identifiable customer satellites, a small case run with both solvers, and regression results for aggregate resource requirements at the start of services. The remaining experiments can be run separately from packaging.

## Rev8 research release

The interface repository provides the build process for the research archive:

```bash
make research-release
```

It builds the exact `space-logistics-optimization==0.2.2` wheel, records the
source commit or archive hash and whether there are uncommitted changes, and includes the wheel and source
snapshot in a flat research ZIP. The manifest and `SHA256SUMS` record the packages, input data, solver settings, execution traces from both solvers, validation report and visualization data. Installation and execution are checked in a fresh environment.
The Rev8 release procedure does not require nested archives with their own checksums, HMAC signatures, an offline wheelhouse or two byte-identical builds.
