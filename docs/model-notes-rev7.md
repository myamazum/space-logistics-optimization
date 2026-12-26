# Rev7 Model Notes for the Sarton Ch.4 Comparison Route

This note is the compact entry point for the model background used by the
closed V7 line. Longer GMCNF, Petri-net, and CPNML notes are historical context and are
preserved under `docs/old/rev7/`.

## Current model boundary

`space-logistics-optimization` is the MILP producer.  It builds the
Sarton-Chapter-4-inspired visible/labeled GEO data set, solves the mixed-integer
candidate scheduling problem, and exports a `MilpResultBundle` containing the
selected route and service action tuples.

`cpn-z3-solver` is the bounded verifier. It consumes the fixed MILP-selected
action tuple set and checks bounded feasibility under resource, timing, and
procedure constraints. Objective-free CPN-Z3 witnesses are post-scored feasible
alternatives, not optimization results.

## Data ownership

The canonical route opportunity table is owned by `cpn-z3-solver`:

```text
cpn-z3-solver/config/v4/sarton/canonical/sarton_ch4_route_opportunities.csv
```

SLO must receive the table explicitly with `route_table=...` or
`SARTON_CH4_ROUTE_TABLE=...`.  Library code must not infer sibling checkout
locations.

## Retained source-release inputs

The source release keeps only reusable package code, compact example data,
notebooks, tests, and the minimal fixture at:

```text
tests/fixtures/sarton_ch4_rev5_payload100_refill/
```

Generated solver directories under `analysis/` are reproducible outputs.  They
are staged outside the source release and are not regression-test inputs.
