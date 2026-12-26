# Changelog

## 0.2.2 (dev integration)

- Base the development branch on upstream main bf29ce2 without replacing
  its generic Pyomo/ALC code with an older snapshot.
- Restore the verified GMCNF/MILP producer and its tests; pin the matching
  CPN-Z3 dev-tcpn and interface sources.
- Run all active SLO cases from the CPN registry, including independent
  deadline, inventory, fuel and fixed-candidate checks. Fail on missing or
  skipped cases.

## 0.2.2 (verification integration)

- Require gmcnf-interface 0.2.2, matching CPN-Z3.
- Validate the explicit fixed-candidate contract and exact quantities.
- Exercise fuel, inventory and completion constraints against independent tests.

## 0.2.1

- Incorporate the Rev8-6 interface compatibility changes and use the actual
  interface build in compile and trace metadata.
- Validate canonical problem, route table and common IR and reject conflicting
  flattened compile data. Use canonical resource ordering and route physics.
- Reserve shared input stock across the complete service interval, including
  fixed withdrawals, and bound resource production for repeatable actions.
- Apply normalized inventory invariants to all boundaries and enforce route
  arrival deadlines. Restrict machine bindings to the supported Grid subset.
- Update installation, provenance, CI and regression tests.
