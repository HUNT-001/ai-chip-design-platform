# Day 11 dataset catalog

> Scope: Day 11 results come from synthetic fixtures and one Ibex sample that has no passing runs. They are a demonstration, not validation. There is no sandbox and no project isolation. Nothing here is hardware-validated.

## What Day 11 actually used

| ID | Dataset | Category | Size used | Ground truth | Used by |
|---|---|---|---|---|---|
| D1 | tinysoc holdout histories (`ava_graph.intel.holdout`), fresh seeds 301–315 | Synthetic controlled fixture | 15 histories, 2,970 regression rows, 280+ failures | Generator truth, hidden from the engines | E4 |
| D2 | tinysoc holdout, out-of-distribution fault model, seeds 401–410 | Synthetic controlled fixture | 10 histories | Generator truth plus the swapped fault operators | E4 |
| D3 | tinysoc-c campaign fixture (`ava_graph.campaign.benchmark`), seeds 501–510 | Synthetic controlled fixture | 100 change scenarios. Every test was run on every changed tree | Executed runs on the changed tree | E6 |
| D4 | tinysoc holdout, seeds 601–606 | Synthetic controlled fixture | One failing run per distinct fault commit, plus 2 injected patches per history | Truth mutation (from → to) | E7 |
| D5 | Evidence chains (`research/day11/exp_trust.py`), chains 1101–1110 | Synthetic controlled fixture | 10 chains × 20 cases | Attack construction, written before the run | E1 |
| D6 | Campaign lifecycle fixture, seed 701 | Synthetic controlled fixture | 7 cases × 5 repetitions | Case construction | E2 |
| D7 | Graph benchmark generator (`ava_graph.bench.generator`), generator seeds 11 and 12 | Synthetic controlled fixture | 1k, 5k, 20k and 50k executions | Identical answers on both sides (checked) | E3 |
| D8 | Ibex sample graph (Day 4), 14,289 nodes, 480 executions | Genuine executions of the platform's comparator on real Ibex/Spike traces, with **injected trace faults** | 1 graph | None usable for regression: 0 passing runs | E3, E9 |

D8 is the only dataset touching a real design. Its failures are trace mutations applied to Ibex/Spike recordings, not RTL bugs. It has no passing execution, so the brief rules it out as a regression baseline, and it is not used as one.

## Candidates that were not used, and why

| ID | Dataset | What it would give | Why not today |
|---|---|---|---|
| X1 | #217 Ibex one-line RTL bugs (`validation/ibex/rtl_bugs.py`, 7 bugs) | Real RTL edits on a real core, run on Verilator and Spike | Needs Verilator and Spike (laptop, WSL). Its pre-registered round has not run, and no catch count may be quoted before it does. |
| X2 | Ibex RVFI round 3 (`round3-preregistration.md`) | First passing Ibex baseline, which E4 and E7 on real data need | Laptop. Frozen, pre-registered and not yet run. |
| X3 | HWE-Bench, Verilator-runnable subset (172 of 417 tasks) | Real issue-linked hardware bug fixes with fail→pass tests: the strongest independent holdout for E4 and E7 | Docker images per task, and upstream code licences per task still unchecked (Day 9B). Not runnable here. |
| X4 | RTL-Repair benchmark (12 real git bugs plus 32 CirFix defects) | Patch-validation holdout with ground-truth fixes | Licence and harness not yet checked. Needs Icarus/Verilator. |
| X5 | Replayed lowRISC/ibex history around known fix commits | Real culprit-finding holdout | Mining plus many builds. Laptop-scale compute. |
| X6 | OpenTitan, CVA6 | Larger RTL scope, nightly regression dashboards | No execution history ships with them. A static RTL tree is not verification evidence. Their dashboards are summaries, not per-run records. |

## What a real evaluation needs next

1. X2, so there is a passing Ibex baseline. Then rerun E4 and E7 on Ibex with one RTL bug at a time (X1).
2. A 5-task trial of X3 to check the Docker flow and the licences, then E4/E7 on the Ibex and CVA6 tasks.
3. X5 for culprit finding against real history.

The exact commands are in `RESEARCH_REPRODUCIBILITY_GUIDE.md`, section "Laptop experiments".
