# Technical differentiation evidence

> Scope: synthetic fixtures plus an Ibex sample with no passing runs. This is a demo, not validation. There is no sandbox and no project isolation.

Only items with a Day 11 measurement are listed. Each row gives the evidence, the baseline that loses to it, and how far it can be pushed.

| # | Differentiator | Measured result | Baseline that loses | Raw file | Generalises? |
|---|---|---|---|---|---|
| 1 | Integrity and contradiction detection in execution records | 10/10 caught for each of 13 tamper, damage and contradiction attacks; 0/20 false rejections on clean controls | trusting the record's outcome field (accepts 91% of bad records) | `e1_trust.json` | Likely. The rules are structural, not design-specific. |
| 2 | Evidence-gated confirmation | 0 of 45 confirmed causes wrong. Abstained on every contradictory or unprovenanced failure. Without trust labels, the same engine named a wrong cause on 25 of 25 contradictory failures. | naive and careful scripts | `e4_rca.json` | Unknown on real bugs |
| 3 | Validation against an unpatched control in isolated worktrees | 12/12 bad patches rejected, including one that fixes the target and breaks another module | accept-if-target-passes | `e7_patch.json` | The mechanism is general. The test set is synthetic. |
| 4 | Cost-aware, structure-aware selection | Recall 0.77 at 25% of run-all's cost, against 0.30 for truncated run-all and 0.25 for random | run-all, random, history | `e6_selection.json` | Depends on real dependency data |
| 5 | Repeat scheduling for intermittent tests | The only strategy to catch the intermittent fault (10/10 seeds), when the budget allows | run-all once, dependency, risk | `e6_selection.json` | Plausible |
| 6 | Crash-safe campaign lifecycle | 35/35 fault-injection cases correct; kill-and-resume reused every verified record with 0 duplicates | n/a | `e2_ava.json` | Single host only |

**What is not a differentiator on today's evidence:** the graph itself (SQL answers identically), the combined planner at a fixed budget (ties dependency), the regression engine's logic beyond trust labels (a script ties it), and autonomous patch generation (revert by construction).

**What would make 2 and 3 publishable:** the same measurements on third-party real bugs (HWE-Bench Verilator subset, RTL-Repair), compared with testbench-pass acceptance, as in Day 9B's Paper 1 plan.
