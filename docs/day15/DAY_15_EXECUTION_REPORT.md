# Day 15 execution report

Branch `feat/day15-risk-aware-planning` from `main` a7800cf, local only (not pushed). Audit decision: PARTIALLY READY; the one blocker (Day 8 could not see Day 14 records) was fixed first. New code is in `ava_graph/planning/`; reports, samples and raw results are in `docs/day15/`.

## Test counts

| Run | Result |
|---|---|
| Day 15 tests (`tests/test_day15_planning.py`, `tests/test_day15_planning_realtools.py`) | 57 passed (real-tool test runs Verilator, Icarus, cocotb, yosys-smtbmc) |
| Day 15 + Day 8 + Day 14 + script invariant | 269 passed |
| Full suite, branch (Python 3.13, plugin autoload off) | 3,957 passed, 1 failed, 13 skipped, 8 xfailed |
| Full suite, `main` a7800cf, same environment | 3,900 passed, 1 failed, 13 skipped, 8 xfailed |

The one failure on both is `tests/test_agents.py::TestAVAOrchestrator::test_ava_generate_suite_smoke`: an async test that needs pytest-asyncio, which this run did not load. It is environmental and not a Day 15 regression. No CI has run on this branch yet.

## Answers

1. **Day 8 and reuse.** Day 8 delivered `campaign/risk.py` (F1-F9), `campaign/planner.py`, `campaign/optimize.py` (budget fit that keeps mandatory tests), the scheduler with named-engineer approval and the hash-chained audit log, and `campaign/adaptive.py`. Day 15 reuses `optimize.select` for the budget fit inside `planning/select.py`, the Day 7 audit chain for plan state, and the Day 8 approval rule (no run op in the API). Day 8 is also the second baseline in every comparison.
2. **Day 14 and what runs.** `ava_graph/vcampaign/` builds and runs real Verilator, Icarus, cocotb and yosys-smtbmc stages, seals `ava-evidence/1.0` records, normalises results and runs VOE intake. All of it is executable; `planning/engine.py` drives it through `day14_executor`.
3. **Real RTL changes.** Yes. `planning/rtl.py` parses modules, instances, parameters and macro use; `planning/revdiff.py` diffs two git revisions and classifies each module change. Evidence: the ten fault commits S01-S10 in `scripts/day15_eval.py`, raw in `raw/day15_impact.json`.
4. **Impact accuracy.** On the ten fault commits: direct-impact precision 0.80, recall 1.0, 0 affected modules wrongly excluded, median analysis 0.021 s (`DAY_15_FAULT_INJECTION_RESULTS.md`). This is ten synthetic faults on a six-module fixture, not production accuracy.
5. **Risk.** `planning/risk.py` adds fixed points per factor (C1-C3 change type, D1-D2 dependency, O1 objective criticality, H1-H3 history, M1-M4 missing data, D8 Day 8 risk) and bands them HIGH at 6, MEDIUM at 3. Missing history raises the score. `VERIFICATION_RISK_MODEL.md`.
6. **Indicator types.** Deterministic: change class, interface and reset changes, dependency depth, policy. Statistical: failure rate and instability from execution history (H1-H3). Heuristic: point weights and band thresholds, inferred links. Scores are not calibrated probabilities: there is too little history (`RISK_MODEL_CALIBRATION_AND_LIMITATIONS.md`).
7. **Mandatory tests.** Yes. Rules M1-M9 mark them, the budget fit cannot drop them, and a budget too small returns BLOCKED (scenario S16; `test_budget_never_drops_a_mandatory_test_it_blocks_the_plan`). Unknown impact forces full regression (M7).
8. **Tests selected.** Across S01-S10: Day 15 60 tests, Day 8 58, full regression 120. On a benign doc change (B01) Day 15 ran 5 of 12.
9. **Objectives.** Every required objective was planned in all ten scenarios. S11 (missing mapping) left one objective unresolved; the plan says so and the engine stopped as UNRESOLVED_OBJECTIVES instead of reporting success.
10. **Detection.** Yes: full regression, Day 8, Day 15 selection and Day 15 adaptive each detected 10 of 10 injected faults, with real tools.
11. **Missed regressions.** None missed against full regression; 0 false successes. S11's fault was missed by the narrowed plan, but the plan was flagged unresolved, not passed.
12. **Execution identity.** Yes. `planning/cache.py` keys on spec `ava-vplan-identity/1.0`: RTL and testbench hashes, tool versions, seed, defines, parameters, driver files, command. `EXECUTION_CACHE_IDENTITY_SPEC.md`, sample `samples/cache_identity_t_alu_sim.json`.
13. **Stale or corrupt entries.** Rejected. All ten cache cases pass (`CACHE_CORRECTNESS_TEST_REPORT.md`); the stale entry in S14 missed because the RTL hash differed; stale acceptance 0.
14. **Adaptive expansion.** Yes, from real failures only: rules E1-E4 add tests after a failing or conflicting result (S04 run report `samples/S04_run_report.json`). Expansion only adds tests.
15. **VOE.** Yes. New runs go through Day 14 VOE intake; reused entries are re-assessed with `ava_evidence.trust` on every lookup, and only SUPPORTED, VERIFIED or FAILED records are reused.
16. **Forge.** API ops `vplan_create`, `vplan_status`, `vplan_explain`, `vplan_decision` in `ava_graph/api.py`, plus the comparison panel from `planning/service.forge_panel`. Launching a run stays on the CLI (`python -m ava_graph.planning run`) after approval, as Day 8 decided. No new UI screen.
17. **Savings.** Tool time across S01-S10: Day 15 306.3 s, Day 8 315.6 s, full 660 s. Adaptive wall time 202.9 s against 275.0 s for full. Reruns reused 70 of 70 stages in 16.7 s. Baseline full regression 27-31 s wall.
18. **Overhead.** Planning median 3.1 s per change, of which analysis is 0.02 s; the rest is git and catalog reads.
19. **Real EDA tools.** Verilator 5.020, Icarus 12.0, yosys 0.33 with yosys-smtbmc, z3 4.8.12, cocotb 1.9.2: baseline, S01-S18 and B01 runs, cache reuse runs, and `test_day15_planning_realtools.py`. Raw: `raw/day15_eval.json`, `raw/day15_post.json`.
20. **Synthetic.** The minicore fixture design (`phase15/`), its catalog and its ten injected faults; the execution history used by H1-H3; the tool-free unit tests; `raw/day15_selection_toolfree.json`.
21. **Incomplete.** No real-project validation (Ibex and the #217 round need the laptop); no instrumented coverage, so selection is module-targeted, not coverage closure; risk is uncalibrated; impact parsing is regex-based (no full SystemVerilog elaboration); no Forge screen; cross-simulator tests share a testbench, so they are not independent.
22. **Day 16.** Validate on a real public core with real history, add measured coverage, and replace the regex parser with an elaborated netlist. Ordered list in `DAY_16_IMPLEMENTATION_BACKLOG.md`.

## Status

| Capability | Status | Actual evidence | Remaining blocker |
|---|---|---|---|
| Day 8 readiness | Done, blocker fixed | `ingest/git.py` repo-based links; Day 8 detects 10/10 | none |
| Day 14 readiness | Done | `vcampaign/` driven by `planning/engine.py` | none |
| Change impact analysis | Done on fixture | precision 0.80, recall 1.0, `raw/day15_impact.json` | regex parser, no real core |
| Verification risk model | Done, uncalibrated | `planning/risk.py`, samples `*_risk.json` | not enough history to calibrate |
| Test selection | Done | 60 vs 58 vs 120 tests, 10/10 detected | real-project validation |
| Mandatory test policy | Done | M1-M9, S16 BLOCKED | none |
| Incremental verification | Done | 70/70 reused on rerun | none |
| Evidence reuse and cache validation | Done | 10/10 cache cases, stale acceptance 0 | none |
| Adaptive execution | Done | E1-E4, S04, S17 resume | none |
| VOE integration | Done | re-assessment on every reuse | none |
| Graph integration | Done | 5 node kinds, 15 edge kinds, `planning/graph.py` | none |
| Forge integration | API only | four `vplan_*` ops | no UI screen; run stays on CLI |
| Evaluation and benchmarks | Done on synthetic fixture | `scripts/day15_eval.py`, `raw/` | no real-project dataset |
