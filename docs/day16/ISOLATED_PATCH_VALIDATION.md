# Isolated patch validation

Code: `ava_graph/repair/validate.py`, `ava_graph/repair/sandbox.py`.

## Isolation

`intel.patch.isolate` creates a worktree on a local `ava-patch/<validation id>` branch at the failing revision, runs `git apply --check`, applies and commits as `ava-patch-engine`. The control runs in a separate detached worktree at the failing revision. Both are removed in `finally`; every ref and the main worktree's status are compared before and after and a difference raises. Repository hooks are disabled for git calls (Day 7). The original revision is never touched, and nothing is pushed.

## Sequence

| Step | Executed by | Recorded |
|---|---|---|
| 1 integrity and scope | Day 7 `check_diff` + Day 16 `static_check` on the stored bytes; audit chain | problems, diff digest |
| 2 isolation | `intel.patch.isolate` | candidate commit, branch, refs unchanged |
| 3 lint | `verilator --lint-only` on all design sources, top module | command, exit status, errors, tool version |
| 4 synthesis sanity | `yosys synth -top <module>` on the changed module | command, result; no timing or target library |
| 5 plan | Day 15 `planning.service.plan_change(failing revision, candidate commit)`, the group's failing tests added as mandatory | plan id, selected, mandatory, impact bands |
| 6 run | Day 15 adaptive engine (`planning.engine.execute`), expansion E1-E4 allowed, no cache reuse | rounds, campaigns, expansion decisions, stop |
| 7 control | every settled test again at the failing revision | campaign, outcomes |
| 8 comparison | `compare(control, candidate)` | fixed / still_failing / newly_failing / unchanged / no_verdict per test |
| 9 formal | which formal tests of the changed module ran | applicable, executed, results |
| (eval only) full regression | every catalog test on the candidate | to check what the selection missed |

Screening (`screen`) runs only the original failing tests on a candidate first. It is a filter, never a validation.

A step that could not run is recorded `executed: false` and caps the outcome at PATCH_VALIDATION_INCOMPLETE; it is never reported as passed.
