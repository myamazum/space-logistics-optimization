# Rev8: Corrections to shared resource constraints (historical)

This document records the correction made in Rev8-4 to the constraints on resources drawn from a shared source. It supplements [the Rev8-3 implementation review](gmcnf-rev8-3-audit-resolution.md). For the subsequent extension of resource constraints to every active time step, see [Compatibility](../COMPATIBILITY.md).

At that revision, the model grouped every variable transfer by `(source, commodity, start_step)`.
For node sources it constrained the sum of all `node_to_vehicle` service amounts
and any explicit refill amounts by `inventory[source, commodity, start_step]`.
For vehicle sources it constrained all `vehicle_to_node` rows by
`vehicle_load[source, commodity, start_step]`. The grouping included multiple
services and multiple rows of one service, so a simultaneous incoming transfer
was unavailable before completion.

The tests that fix the candidate plan after converting the problem and IR to the MILP cover both node and vehicle
sources with the audit table:

| start stock | incoming | withdrawals | expected |
| ---: | ---: | ---: | --- |
| 10 | 10 | 10 + 10 | infeasible |
| 10 | 10 | 5 + 5 | feasible |
| 20 | 10 | 10 + 10 | feasible |

Earlier regression tests for simultaneous incoming and outgoing transfers remain in the test suite. For that revision, the `gmcnf-interface` research release included the representative aggregate cases using `gmcnf-interface==0.2.0` and the corresponding SLO and CPN-Z3 wheels. Results from both solvers and execution trace validation were retained.
