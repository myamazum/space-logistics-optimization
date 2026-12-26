# Rev7 Final Verification Report (historical)

This document records the results for release `rev7-final`. The Rev7 verification and release checks both passed within their specified scope. For current model assumptions, see [Compatibility](../COMPATIBILITY.md).

| Dimension | Status |
| --- | --- |
| Research verification | `PASS` |
| Release | `PASS` |
| Scope | `DECLARED_SCOPE` |
| Solution-space evidence | `LOWER_BOUND_ONLY` |
| Auxiliary threshold analysis | `UNKNOWN_TIMEOUT` |

The canonical scenario ID is `sarton_ch4_visible_labeled_8_geo`.

The CPN-Z3 document
`doc/design/v4/v7-closeout.md` contains the complete Rev7 report. This repository's
[`v7-claim-matrix.json`](v7-claim-matrix.json) is automatically compared with the corresponding CPN-Z3 matrix during verification of the Rev7 release.

## SLO role

SLO optimizes a schedule for the eight GEO customer satellites identifiable in Sarton Chapter 4. It exports the selected routes and services and the MILP objective and its components.

CPN-Z3 then verifies the fixed MILP plan and searches for other feasible plans without an objective function. For comparing the resulting plans, `sarton_ch4_action_profit_usd.v1` evaluates service revenue minus delay and route costs in USD. The MILP objective includes additional cost terms.

## Verification results and limitations

| Claim | V7 value |
| --- | --- |
| MILP reference schedule | optimized |
| CPN-Z3 fixed candidate | exact-match SAT |
| Feasible plans saved from the search | `20+` lower bound |
| Verification with selected actions fixed | `20 / 20 SAT` |
| CPN-Z3 free-search optimality | not claimed |
| Continuous transfer/full state equality | not verified |
| Vehicle bipropellant depot refill | not modeled in MILP |
| Wet-mass-dependent route consumption | not modeled |
| Full private Sarton data reproduction | not claimed |

The search for a plan above the reference plan's score stopped at the time limit (`UNKNOWN(timeout)`). The largest score among the saved feasible plans is a sample maximum. Global optimality was not established.

## Scope of the Rev7 study

- SLO optimizes the specified MILP objective. CPN-Z3 is used for feasibility checks and feasible plan enumeration.
- The scenario includes eight customer satellites identifiable from the published figures and tables. The complete private Sarton dataset was unavailable for this study.
- Bipropellant depot refill and wet-mass-dependent propellant consumption were planned for Rev8.

## Evidence limitations

- Continuous transfer quantities and full state trajectories are not checked
  for equality between MILP and CPN-Z3.
- The saved feasible plans establish a lower bound only.
- The auxiliary threshold query remains `UNKNOWN(timeout)`.

## Release identity

SLO retains the Rev7.7 solver core and adds final documentation and artifact
contracts. The V7 claim matrix remains as historical metadata for the closed
study. Its former package-specific metadata, audit, and archive scripts have been retired.

Source revisions and verification results for the later Rev8 research release are recorded separately. Run `make research-release`; its manifest records the
repository commit or source archive hash and whether there are uncommitted changes.
