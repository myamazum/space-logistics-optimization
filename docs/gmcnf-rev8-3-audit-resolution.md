# Rev8-3: Corrections following the GMCNF implementation review (historical)

This document records the corrections addressing sections 5.1 and 5.2 of the Rev8-3 review of the viewer and common interface. The current compatibility requirements are documented in [Compatibility](../COMPATIBILITY.md).

The earlier combined review document was retired after its requirements were incorporated. This document is the SLO implementation record.
the corresponding CPN-Z3 record is
`cpn-z3-solver-dev/doc/design/v5/gmcnf-rev8-3-audit-resolution.md`.

## Resource availability at service start

In Rev8-3, the MILP applies changes in resource quantities at service completion and constrains
each transfer against the source state at service start:

```text
node_to_vehicle amount <= inventory[service node, commodity, start]
vehicle_to_node amount <= vehicle_load[vehicle, commodity, start]
```

This timing rule is consistent with the shared trace validation and CPN-Z3. Resources delivered by another service at the same completion time are unavailable at the start of the service. A regression test fixes a plan for two vehicles in which the final node inventory is nonnegative only because it includes the simultaneous incoming transfer. The corrected MILP classifies that plan as infeasible.

## Node-only services

The Rev8 implementation supports a restricted set of services. A service must
have at least one of:

- `required_vehicle_types`;
- `required_tools`;
- `effect.variable_transfers`.

A service with none of these attributes is a node-only process. SLO does not yet
have a vehicle-independent service decision variable, so the adapter rejects
such a service through `assert_publication_problem` before compilation and checks the same condition during the conversion to the MILP input format. It must
not enumerate every vehicle and thereby silently add a presence requirement.
This restriction applies to the Rev8 MILP model. The general GMCNF formulation may include node-only processes.

## Global commodities

The Rev8 model does not support commodities with `scope: global`. Both the shared input validation and SLO adapter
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

The research archive for this revision is built using `gmcnf-interface`:

```bash
make research-release
```

SLO contributes its exact `0.2.0` wheel, source snapshot, core/adapter/MILP
tests, and MILP side of the representative paired runs. The manifest and `SHA256SUMS` record the source commit, uncommitted changes, wheel and source hashes, solver version, random seed, options, input hashes, execution traces and validation results. A fresh environment
install and import check is run once.

Packaging does not duplicate the interface's release procedure or require an
separate nested SLO archive, sdist, HMAC key, offline wheelhouse, additional audit, or byte-identical second build. These mechanisms were outside the scope of the Rev8 research release.

## Representative cases and implementation scope

The research artifact retains a Sarton case and a smaller case run with both solvers, and results for the aggregate resource requirements at service start. The remaining tests of invalid inputs and searches without a fixed plan can be run separately. They are omitted from the archive build checks. MILP runs record random seed `0`, solver version, and options. For cases that pass, results from both solvers and the shared trace validation report are retained.

The graphical config editor and interactive orbit-route builder are deferred
to Rev9. Rev8 SLO scope is the programmatic problem input, route table and IR, conversion to the MILP, trace export and validation, and export of data for the read-only viewer.
