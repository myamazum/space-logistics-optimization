# Rev7: Model for comparison with Sarton Chapter 4 (historical)

This note describes the model used in the completed Rev7 study. Earlier GMCNF, Petri net and CPNML notes are in the historical source archive. See [Theory](theory.md) for the current formulation.

## Model scope in Rev7

`space-logistics-optimization` builds a dataset for the eight GEO customer satellites identifiable in Sarton Chapter 4, solves the MILP scheduling problem, and exports a `MilpResultBundle` containing the selected routes and services.

`cpn-z3-solver` checks whether the plan selected by MILP satisfies resource, timing and procedure constraints within the specified finite horizon. Other feasible plans obtained by CPN-Z3 without an objective function are evaluated after the search. This does not establish their optimality.

## Route data

The canonical route opportunity table is maintained in `cpn-z3-solver`:

```text
cpn-z3-solver/config/v4/sarton/canonical/sarton_ch4_route_opportunities.csv
```

SLO must receive the table explicitly with `route_table=...` or
`SARTON_CH4_ROUTE_TABLE=...`.  Library code must not infer sibling checkout
locations.

## Retained source-release inputs

The source release contains reusable package code, compact example data,
notebooks, tests, and the minimal fixture at:

```text
tests/fixtures/sarton_ch4_rev5_payload100_refill/
```

Generated solver directories under `analysis/` are reproducible outputs.  They
are staged outside the source release and are not regression-test inputs.
