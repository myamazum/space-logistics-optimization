# V7 Final Closeout

V7 is closed as research release `rev7-final`.
V7 verification: `PASS`. Release readiness: `PASS`.

| Dimension | Status |
| --- | --- |
| Research verification | `PASS` |
| Release | `PASS` |
| Scope | `DECLARED_SCOPE` |
| Solution-space evidence | `LOWER_BOUND_ONLY` |
| Auxiliary threshold analysis | `UNKNOWN_TIMEOUT` |

The canonical scenario ID is `sarton_ch4_visible_labeled_8_geo`.

The CPN-Z3 document
`doc/design/v4/v7-closeout.md` is the narrative master. This repository's
[`v7-claim-matrix.json`](v7-claim-matrix.json) is automatically compared with
the CPN-Z3 master matrix during cross-repository closeout verification.

## SLO role

SLO is the MILP producer for the Sarton Ch.4 visible/labeled 8-GEO
reconstruction. It optimizes the reference route/service schedule and exports
the machine-readable candidate and MILP full-objective breakdown.

CPN-Z3 then performs fixed candidate verification and objective-free forward
witness exploration. The shared free-witness comparison uses
`sarton_ch4_action_profit_usd.v1` in USD, not the MILP full objective.

## Final claim matrix

| Claim | V7 value |
| --- | --- |
| MILP reference schedule | optimized |
| CPN-Z3 fixed candidate | exact-match SAT |
| Saved free witnesses | `20+` lower bound |
| Fixed-action replay | `20 / 20 SAT` |
| CPN-Z3 free-search optimality | not claimed |
| Continuous transfer/full state equality | not verified |
| Vehicle bipropellant depot refill | not modeled in MILP |
| Wet-mass-dependent route consumption | not modeled |
| Full private Sarton data reproduction | not claimed |

The above-candidate threshold result is `UNKNOWN(timeout)`, not `UNSAT`.
The max observed witness score is a sample maximum, not a global optimum.

## Scope and non-claims

- SLO optimizes the declared MILP objective; CPN-Z3 is not treated as an
  optimizer.
- The scenario is the declared visible/labeled 8-GEO reconstruction, not the
  private full Sarton data set.
- Bipropellant depot refill and wet-mass-dependent route consumption are V8
  work.

## Evidence limitations

- Continuous transfer quantities and full state trajectories are not checked
  for equality between MILP and CPN-Z3.
- The 20 saved witnesses establish a lower bound only.
- The auxiliary threshold query remains `UNKNOWN(timeout)`.

## Release identity

SLO retains the Rev7.7 solver core and adds final documentation and artifact
contracts. The V7 claim matrix remains as historical metadata for the closed
study. Its former package-specific identity template, audit, and ZIP builders
are no longer an active release path.

Current source identity and scientific evidence are recorded by the shared
Rev8 research release. Run `make research-release`; its manifest records the
repository commit or source archive hash and the dirty state without requiring
a clean-worktree hard gate.
