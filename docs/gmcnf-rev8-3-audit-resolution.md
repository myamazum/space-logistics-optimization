# GMCNF Rev8-3 SLO audit resolution

This record resolves the SLO findings in sections 5.1 and 5.2 of the Rev8-3
viewer/common-interface audit. It supplements the normative compatibility
description in `gmcnf-rev8.md`.

The temporary combined instruction/audit was retired after its requirements
were incorporated. This document is the SLO-specific implementation record;
the corresponding CPN-Z3 record is
`cpn-z3-solver-dev/doc/design/v5/gmcnf-rev8-3-audit-resolution.md`.

## Transfer availability

The physical MILP keeps transfer effects at service completion, but constrains
each transfer against the source state at service start:

```text
node_to_vehicle amount <= inventory[service node, commodity, start]
vehicle_to_node amount <= vehicle_load[vehicle, commodity, start]
```

This timing rule matches canonical replay and CPN-Z3. In particular, inventory
or load delivered by another service at the same completion step is not yet
available. The solver regression suite contains an exact two-vehicle candidate
whose node balance would be nonnegative only by crediting a simultaneous
incoming transfer; the corrected MILP classifies it as infeasible.

## Node-only services

Rev8 publication uses a deliberately restricted service subset. A service must
have at least one of:

- `required_vehicle_types`;
- `required_tools`;
- `effect.variable_transfers`.

A service with none of these signals is a node-only process. SLO does not yet
have a vehicle-independent service decision variable, so the adapter rejects
such a service through the canonical `assert_publication_problem` gate before
compilation, with a matching local lowering guard as defense in depth. It must
not enumerate every vehicle and thereby silently add a presence requirement.
This is a publication-subset limitation, not a claim that canonical GMCNF
forbids node-only processes.

## Global commodities

The Rev8 publication subset does not define solver parity for commodities with
`scope: global`. The shared canonical publication gate and SLO lowering guard
reject every such commodity; the adapter does not duplicate the resource across
nodes and vehicles or omit it from the mathematical model.

## Verification

The relevant tests are:

- `tests/library/test_gmcnf_v1_adapter.py::test_node_only_service_is_rejected_by_rev8_publication_subset`;
- `tests/library/test_gmcnf_v1_adapter.py::test_global_commodity_is_rejected_by_rev8_publication_subset`;
- `tests/solver/test_gmcnf_physical_mode.py::test_simultaneous_transfer_cannot_borrow_incoming_node_inventory`;
- `tests/solver/test_gmcnf_physical_mode.py::test_simultaneous_transfer_cannot_borrow_incoming_vehicle_load`;
- the existing depot shortage, tank capacity, reserve, conservation, and replay
  tests in `tests/solver/test_gmcnf_physical_mode.py`.

## Research release

The active release path is the cross-package research artifact owned by
`gmcnf-interface`:

```bash
make research-release
```

SLO contributes its exact `0.2.0` wheel, source snapshot, core/adapter/MILP
tests, and MILP side of the representative paired runs. The flat artifact has
one manifest and top-level `SHA256SUMS`; it records source commit and dirty
state, wheel/source hashes, solver version/seed/options, canonical
problem/route/IR hashes, common traces, and replay results. A fresh environment
install and import check is run once.

Packaging does not duplicate the canonical interface release or require an
SLO-specific nested handoff, sdist, HMAC key, offline wheelhouse, independent
audit layer, or byte-identical second build. Those supply-chain mechanisms do
not change the mathematical evidence and are outside the research-release
scope.

## Representative acceptance and tooling boundary

The research artifact retains a paired physical Sarton case, a fast minimal
paired case, and the exact aggregate start-state table. The broader negative
and free-search catalog remains available as experimental validation but is not
a packaging gate. MILP runs record seed `0`, solver version and options;
successful paired cases retain both traces and the common replay report.

The graphical config editor and interactive orbit-route builder are deferred
to Rev9. Rev8 SLO scope is the programmatic canonical problem, trajectory
compiler/common IR input, MILP lowering, common trace/replay output, and
read-only Viewer handoff.
