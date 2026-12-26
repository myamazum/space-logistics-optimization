# GMCNF Rev8-final SLO aggregate-resource closure

This record supplements `gmcnf-rev8-3-audit-resolution.md` and closes the
Rev8-4 shared-source finding for the physical MILP.

The model groups every variable transfer by `(source, commodity, start_step)`.
For node sources it constrains the sum of all `node_to_vehicle` service amounts
and any explicit refill amounts by `inventory[source, commodity, start_step]`.
For vehicle sources it constrains all `vehicle_to_node` rows by
`vehicle_load[source, commodity, start_step]`. The grouping includes multiple
services and multiple rows of one service, so a simultaneous incoming transfer
cannot be borrowed before completion.

The canonical-to-IR-to-MILP fixed-candidate tests cover both node and vehicle
sources with the audit table:

| start stock | incoming | withdrawals | expected |
| ---: | ---: | ---: | --- |
| 10 | 10 | 10 + 10 | infeasible |
| 10 | 10 | 5 + 5 | feasible |
| 20 | 10 | 10 + 10 | feasible |

The earlier empty-source pairwise regressions remain part of the maintained
scientific test targets. The canonical `gmcnf-interface` research-release
builder runs the representative aggregate cases with the exact
`gmcnf-interface==0.2.0`, SLO, and CPN-Z3 wheels and retains both solver results
plus the common replay evidence.
