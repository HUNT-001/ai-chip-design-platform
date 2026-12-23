# Mandatory and optional verification policy

Mandatory rules (nothing later removes these tests):

| Rule | Source |
|---|---|
| M1 | `policy.always_run` |
| M2 | `policy.release_gate` when the request says `release` |
| M3 | named in the request (`constraints.mandatory`) |
| M4 | a `policy.required_objectives` entry exposed directly, related or unknown: its strongest verifying test (declared or stronger); for a critical objective one per independence group. Exposure `potential` (heuristic) does not trigger it |
| M5 | test declared (or measured) to exercise a directly changed module |
| M6 | `policy.class_rules`: a change class present in the diff requires tests by tag or id |
| M7 | unknown impact and `policy.unknown_impact = full_regression`: every test |
| M8 | prerequisite of a mandatory or selected test |
| M9 | a verification file the test reads changed, or its catalog definition changed |

Optional: S1 (adds an objective or module the campaign lacks), S2 (independent engine for a high-risk module).

Exclusions: X1 no rule links it (its earlier evidence applies if its cache identity matches), X2 redundant, X3 budget, X4 tool missing, X5 inferred link to a potentially affected module below the threshold.

If the budget cannot hold the mandatory tests the plan is BLOCKED; a BLOCKED plan cannot be approved (`engine.approve`). Budgets never weaken requirements.

Minicore policy (`phase15/catalog.json`): always_run t_top_smoke; required objectives mc.alu.arith, mc.fifo.protocol, mc.ctrl.fsm, mc.rst.sync, mc.top.integration, mc.rf.storage; release gate = the three formal tests; interface and parameter changes require the integration-tagged tests; reset changes require t_rst_sim and t_regfile_sim; unknown impact runs everything.
