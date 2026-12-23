# Day 16 execution report

Branch `feat/day16-guarded-repair` (local, from `main` 7ff0f9c). Readiness decision: **PARTIALLY READY** (`DAY_16_READINESS_AND_HISTORICAL_AUDIT.md`): Day 7's debugger needs Day 4 bug-report nodes that Day 14 campaigns never write (G1), Day 7 reverts whole commit hunks (G2), and nothing validated a patch through Day 14 campaigns (G3). Day 16 fills those gaps and reuses the rest.

Test counts on this machine (Python 3.13): branch 3,992 passed, 13 skipped, 8 xfailed (972 s); `main` 7ff0f9c 3,958 passed, 13 skipped, 8 xfailed. The difference is the 34 tests in `tests/test_day16_repair.py`; nothing else changed. CI has not run: the branch is not pushed.

## Answers

1. **Day 6** (PR #223): `ava_graph/intel/` history, `investigate.py` hypotheses with tiers confirmed / strongly_supported / weak / insufficient_evidence, clusters, impact. It reads graph `Failure` nodes from Day 4 bug reports.
2. **Day 7** (PR #226): `intel/debug.py` nine-step report; `intel/patch.py` revert-only patches, `check_diff`, worktree `isolate`, hash-chained audit log, engineer-gated states; `intel/patch_validation.py`.
3. **Reused**: Day 6 tier names and the Day 7 confirmation rule (intervention plus reproduction); Day 7 `check_diff`, `isolate`, `refs_snapshot`, `remove_worktree`, `append_log` / `verify_log`; Day 14 orchestration, normalization, sealed records and correlation; Day 13 error classes; Day 15 planner, engine (`create/approve/execute`, E1-E4 expansion), `rtl.py` parser and `revdiff`.
4. **RTL vs tool vs testbench**: yes, rules T1-T9 in `ava_graph/repair/triage.py`. S09 (testbench) -> VERIFICATION, S10 (syntax error) -> INFRASTRUCTURE, S17 (not reproduced) -> INCONCLUSIVE. Tests: `test_triage_tool_and_infrastructure_failures_are_not_rtl_defects`, `test_triage_verification_only_change_on_identical_rtl_is_a_verification_failure`.
5. **Grouping**: `repair/correlate.py` relates each pair as EXACT_DUPLICATE / STRONGLY_CORRELATED / POTENTIALLY_RELATED / UNRELATED / INSUFFICIENT_EVIDENCE and groups by union of the first two only; every record is kept. A shared module alone is only "potentially related" (`test_shared_module_alone_is_only_potentially_related`).
6. **Hypotheses**: `repair/rootcause.py` builds region, define, module, testbench/reference, configuration, toolchain and nondeterminism hypotheses from triage, localization, diffs and history; ranks by an ordinal evidence sum (each support kind counted once); tiers need an intervention and a reproduction for CONFIRMED.
7. **Top diagnosis evidence (S03)**: region changed since the passing baseline, operation decode of the failing check names the SLTU case item, the rerun reproduced, restoring the region fixed every failing test, restoring the decoy did not (`raw/S03.json`, `raw/graph_queries_S03.json` q1).
8. **Contradiction and abstention**: yes. S08 WEAK (independent ALU proof passes), S11 WEAK (no baseline), S12 MULTIPLE_PLAUSIBLE, S17 no RTL repair; 0 unsupported strong diagnoses (`raw/metrics.json`).
9. **Correct revision**: every localization carries the revision and content hash; line numbers from old records are re-mapped through the diff, not trusted (`repair/localize.py`, `test_regions_and_operation_decode_localise_the_sltu_case_item`).
10. **Real candidate patch**: yes, 29 candidate entries, 11 fully validated, 9 for review (`DAY_16_REPAIR_EVALUATION.md`).
11. **Engine**: `ava-guarded-repair/1.0 (deterministic: region restore + single-edit search; no language model)`. No model access exists on this machine; `test_available_engines_is_honest_about_models`.
12. **From evidence, not fixtures**: candidates come from the diagnosed region and the git baseline (or the single-edit search); the engine never sees the scenario's fault edit.
13. **Isolated**: yes, a git worktree per validation on an `ava-patch/*` branch, refs checked before and after, Day 14 stage limits (allow-listed env, cpu 900 s, 4096 MB, 512 MB files).
14. **Fixed the original failure**: in 9 validated-for-review candidates, the control run reproduced the failure and the candidate fixed it.
15. **Regressions**: none in the 9; the evaluation-only full regression of each found 0 failures. S12's candidate and the S13/S14 engineer diffs were rejected for exactly this.
16. **Tests run (S03)**: mandatory and selected `t_alu_cocotb`, `t_alu_formal`, `t_alu_sim`, `t_top_random_iv`, `t_top_smoke`; Day 15 expansion added none; control on the same set; full regression for evaluation only.
17. **Formal**: yes where the plan holds a formal test (yosys-smtbmc + Z3), e.g. `t_alu_formal` in S03. In S18 formal was withheld on purpose and the outcome is PATCH_VALIDATION_INCOMPLETE, not validated.
18. **VOE**: `repair/assess.py verify` checks record digests, candidate diff hash, audit chain, validation campaign blobs and the approval record; a failure blocks VALIDATED. S03 candidate: VOE VALIDATED.
19. **Graph trace**: yes, `repair/graph.py export_case` (8 node kinds, the spec's edges) and queries q1-q10; S03 export: 196 edges, answers in `raw/graph_queries_S03.json`.
20. **Forge**: backend only. `service.forge_panel`, API ops `repair_case`, `repair_candidate` (reader), `repair_decision` (admin). The Forge UI is in another repository and was not changed; experiments and repair runs go through the CLI on the runner.
21. **Manual / human**: starting validation needs a named engineer; approve or reject is always a person (`assess.decide`); applying, committing, merging and pushing a candidate are outside the system.
22. **Measured**: 19/19 expectations met; top-1 localization 11/11, decoy first 0/3; 9 validated for review, 1 rejected, 1 incomplete; 3/3 bad engineer diffs rejected; median 163 s per scenario.
23. **Real vs synthetic**: every campaign, experiment and validation ran on real tools; every fault is synthetic. No historical or public-project bug.
24. **Incomplete**: multi-region repairs (S08, S12), real bugs (Ibex, #217), Forge UI, coverage comparison, held-out faults, calibration, Day 13 commit-relative VOE.
25. **Day 17**: `DAY_17_IMPLEMENTATION_BACKLOG.md`, starting with multi-region interventions and real bugs on the laptop.

## Capability table

| Capability | Status | Actual Evidence | Remaining Blocker |
|---|---|---|---|
| Historical Day 6/7 audit | done | `DAY_16_READINESS_AND_HISTORICAL_AUDIT.md` | none |
| Failure triage | done | `repair/triage.py`, triage tests, `metrics.json` triage | Day 13 VOE view is checkout-relative |
| Failure correlation | done | `repair/correlate.py`, correlation tests | none |
| Root-cause analysis | done for single regions | `repair/rootcause.py`, S01-S19 | multi-region causes stay WEAK |
| Source localization | done | `repair/localize.py`, Verilator XML check test, 11/11 top-1 | synthetic faults only |
| Candidate patch generation | done, deterministic | `repair/repair.py`, 29 candidates | no language model available |
| Isolated patch validation | done | `repair/validate.py`, `validation.json` per candidate | none |
| Regression expansion | done through Day 15 | `steps.plan` rounds and expansion | evidence reuse off in validation |
| VOE integration | done | `assess.verify`, VOE VALIDATED on S03 | none |
| Graph integration | done | `repair/graph.py`, `raw/graph_queries_S03.json` | none |
| Forge workflow | backend only | `service.forge_panel`, API ops | Forge UI not changed |
| Human approval | done | `assess.decide`, lifecycle tests | none |
| Evaluation and reproducibility | done, synthetic | `scripts/day16_eval.py`, `raw/*` | no real bugs, no held-out set |
