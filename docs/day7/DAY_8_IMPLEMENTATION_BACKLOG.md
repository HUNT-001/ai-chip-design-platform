# Day 8 implementation backlog

Ordered by what unblocks the most. Estimates are for one person on the laptop.

| # | Item | Why | Size |
|---|---|---|---|
| 1 | Merge PR #225, then rebase Day 7 on `main` | Day 7 stacks on the open baseline fix | 15 min once approved |
| 2 | Run `docs/day7/demo/demo3_handoff_validate.sh`-style validation for one real Ibex patch in WSL (Verilator lint plus `validation/ibex/*.sh`, patched and control) | No patch has run on Ibex; this is the first real-design evidence | 1 to 2 h, most of it the Ibex build |
| 3 | An Ibex runner for `patch_validation.validate` (wrap `run_ibex.sh`, record with `ava_evidence`, keep run dirs outside the worktree) | Lets Ibex patches reach a real status instead of PATCH_NOT_TESTED | half a day |
| 4 | Sandbox every runner: memory, CPU time, process count, no network (`ulimit` or a container) | Security S4, S5 | 2 to 3 h |
| 5 | A fixture with shared includes (a package read by every test) | Test selection: Day 6 ranking showed no benefit over dependency lookup because this fixture makes dependency exact | 2 h |
| 6 | Control runs on real campaigns: re-run each `ibex-mut:*` failure without the fault | The only way a real injected-fault conclusion can be confirmed under the Day 7 rule | 1 h of laptop time per campaign |
| 7 | Anchor the audit chain head outside the patch directory (or sign it) | Security S6 | 1 to 2 h |
| 8 | A second author's fault classes for the generator (or real regressions from Ibex history) | The holdout is independent of the dev seeds, not of my assumptions | open |
| 9 | Forge panel H4 on `ava-triage-forge`, after M7 (Dec 21) | Decision X7 | 1 day, Forge side |
| 10 | Parallel test runs in validation | Validation runs tests serially | 2 h |
| 11 | `test_ava_generate_suite_smoke` fails on unmodified `main` here | Environmental; decide whether to mark or fix | 30 min |

Not to do: an API op that runs tests or applies patches; automatic acceptance;
any push or merge from the engine.
