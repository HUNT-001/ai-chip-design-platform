# Diagnostic experiment planner

Code: `ava_graph/repair/experiments.py`, `ava_graph/repair/sandbox.py`. Tests: `test_experiment_planner_states_what_each_run_would_show`, the real-tool `test_real_tools_closed_loop`.

| Type | What changes | Supports if | Weakens if |
|---|---|---|---|
| RERUN_IDENTICAL | nothing | the same tests fail again (needed to confirm any cause) | a test passes: NONDETERMINISM gains |
| REVERT_REGION | one region restored to the passing baseline's bytes | every failing test passes: the region is sufficient | a failing test still fails |
| BASELINE_RTL_CURRENT_TB | RTL set to the baseline, verification files kept | the tests still fail: the verification change is at fault | they pass |
| RESEED | the seed (+1) | the outcome changes | it fails the same way |
| INDEPENDENT_ENGINE | another engine (a formal test of the module) that has not run | it also fails | it proves the property |

Every proposal states the hypotheses it tests, what changes, the supporting and weakening outcomes, the evidence it adds, the expected cost (measured runtime of the same tests, else the catalog's `cost_hint_s`) and its value (how many hypotheses it can move). `choose(proposals, budget_s)` takes RERUN_IDENTICAL first, then value per second, within the budget; anything over the budget does not run.

Runs happen in `sandbox.run_at`: a git worktree at the failing revision (with the restore diff applied and committed on a local `ava-validate/*` branch when there is one), run as a Day 14 campaign, worktree and branch removed in `finally`, every ref and the main worktree compared before and after. Results, restore diffs and the campaign directory stay in the case directory.

BASELINE_RTL_CURRENT_TB is planned only when the case holds a baseline-RTL diff; the Day 16 service does not build one yet, so it is proposed but has no diff (listed in the Day 17 backlog).
