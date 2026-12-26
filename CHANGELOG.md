# Changelog

## 0.2.2 (dev integration)

- Base the development branch on upstream main bf29ce2 without replacing
  its generic Pyomo/ALC code with an older snapshot.
- Restore the tested GMCNF/MILP implementation and its tests. Specify the compatible commits of CPN-Z3 (`dev-tcpn`) and gmcnf-interface.
- Run every SLO test registered in CPN-Z3, including independent checks of deadlines, inventory, propellant, and fixed plans. Fail if required tests are missing or skipped.

## 0.2.2 (verification integration)

- Require gmcnf-interface 0.2.2, matching CPN-Z3.
- Validate the explicit fixed-candidate contract and exact quantities.
- Exercise fuel, inventory and completion constraints against independent tests.

## 0.2.1

- Incorporate the Rev8-6 interface compatibility changes and use the actual
  interface build in compile and trace metadata.
- Validate canonical problem, route table and common IR and reject conflicting
  flattened compile data. Use canonical resource ordering and route physics.
- Constrain aggregate resource requirements during service execution, including fixed withdrawals. Bound resource production for repeatable actions.
- Apply normalized inventory bounds at every discrete time and enforce route
  arrival deadlines. Restrict machine bindings to the supported Grid subset.
- Update installation, provenance, CI and regression tests.
