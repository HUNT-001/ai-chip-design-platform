# Day 16 readiness and historical audit

I read the code, tests and git history on `main` 7ff0f9c (Days 1-15 merged) before writing anything for Day 16. Every row below was checked against source and a test run on this machine (Python 3.13, Verilator 5.020, Icarus 12.0, Yosys 0.33, Z3 4.8.12, cocotb 1.9.2). Full suite on `main` here: 3,958 passed, 13 skipped, 8 xfailed.

## What Day 6 and Day 7 actually built

**Day 6** (PR #223, merge 4bbaf02), `ava_graph/intel/`:
- `history.py`: execution facts from the graph, `differences(a, b)` field by field (config digest, seed, tools, input digests, source digests), `classify_failure`, timelines.
- `investigate.py`: hypotheses about one failing run (commit, configuration, environment, intermittency) with evidence tiers `confirmed / strongly_supported / weak / insufficient_evidence`, contradictions and next steps.
- `clusters.py`, `recommend.py`, `impact.py`, `explain.py`.
- Tests: `tests/test_intel.py` (24 tests).

**Day 7** (PR #226, merge 8478826):
- `intel/debug.py`: the nine-step `debug_failure` report.
- `intel/patch.py`: revert-only patch proposal (`propose`), `propose_from_diff`, `check_diff` (size, paths, no build/test files), `isolate` (git worktree on `ava-patch/*`, refs checked before and after), hash-chained `audit.jsonl`, the engineer-gated state machine.
- `intel/patch_validation.py`: patched and control worktrees, targeted/recommended/broader tests, statuses (`VALIDATED_IN_AVAILABLE_ENVIRONMENT` ...).
- Tests: `tests/test_day7.py` (18 tests), including `test_unreproduced_cause_is_not_confirmed`, `test_unsafe_diffs_are_flagged`, `test_repository_hooks_never_run`.
- The Day 7 confirmation rule (`DAY_7_DAY_6_AUDIT.md` F1): a cause is confirmed only by an independent check, never by the fault label.

## Readiness matrix

| Capability | Designed | Implemented | Tested | Real execution | Integrated |
|---|---|---|---|---|---|
| Failure normalization | yes | `vcampaign/normalize.py` (11 classes), `eda/contract.py` + `eda/classify.py` (16 error classes) | `test_day14_vcampaign.py`, `test_day13_eda.py` | yes (Day 14/15 real runs) | yes |
| Failure clustering | yes | `intel/clusters.py` (Day 4 bug signatures), `vcampaign/correlate.py` C1-C6 | yes | Day 4 format only for clusters | **partial**: clusters read Day 4 bug reports, not Day 14 results |
| Regression identification | yes | `intel/history.py`, `vcampaign/correlate.py` C6 (REGRESSION_CANDIDATE) | yes | yes | partial: C6 names a candidate, no confirmation step |
| Root-cause analysis | yes | `intel/investigate.py`, `intel/debug.py` | yes | Day 4/Ibex sample graph | **gap G1**: needs `Failure` nodes from Day 4 bug reports; Day 14 campaigns write none |
| Evidence correlation | yes | `vcampaign/correlate.py` | yes | yes | yes |
| Module localization | partial | Day 15 `planning/rtl.py` (modules, instances), `planning/revdiff.py` (module change classes) | yes | yes | no region/line localization anywhere |
| Patch generation | yes | `intel/patch.py`: revert of a suspect commit's hunks only | yes | tinysoc fixture | **gap G2**: reverts every hunk of the commit in the files read; no region granularity; only for a commit conclusion |
| Patch validation | yes | `intel/patch_validation.py` with an injected runner | yes | tinysoc fixture | **gap G3**: no runner for Day 14 campaigns; selection is Day 6 `recommend_tests`, not the Day 15 planner |
| Regression expansion | yes | Day 15 `planning/engine.py` E1-E4 | `test_day15_planning*.py` | yes | not wired to patch validation |
| VOE assessment | yes | `ava_evidence/trust.py`, `vcampaign/assess.py` | yes | yes | not applied to patches |
| Forge workflow | yes | `forge.py` `debug_panel` (Day 7, read-only), Day 15 `forge_panel` | yes | n/a | the Forge UI repo is separate; this repo serves payloads |

## Decision: PARTIALLY READY

The execution, evidence and planning foundations (Days 13-15) are executable on real tools. The diagnosis and repair foundations (Days 6-7) are sound in their rules but cannot read the evidence the platform now produces (G1), patch at commit granularity (G2) and have no validation runner for real campaigns (G3).

What I did about each, reusing rather than replacing:

- **G1.** I did not write a second evidence model. Day 16 triage (`repair/triage.py`) turns Day 14 normalized results plus Day 13 error classes into failure records, and `repair/rootcause.py` keeps the Day 6/7 tier names (`intel.investigate.TIERS`) and the Day 7 confirmation rule (an intervention plus a reproduction). Day 6/7 code still serves Day 4-format graphs unchanged.
- **G2.** `repair/localize.py` adds statement-level regions; `repair/repair.py` restores only the region's lines (git's joined hunks are split line by line) and reuses `intel.patch.check_diff`, `isolate`, `refs_snapshot` and the audit log.
- **G3.** `repair/validate.py` runs the candidate through the Day 15 planner and adaptive engine on the Day 14 executor, with a control run at the failing revision.

## Other checks

- Patch isolation (`intel.patch.isolate`): verified again in Day 16 runs: every ref and the main worktree are unchanged after each experiment and validation (`repair/sandbox.py` raises otherwise).
- Security: Day 7 `check_diff` refuses build and test files; repository hooks are disabled for git calls. Subprocesses use argument lists, no shell. Day 14 runners have timeouts; CPU/memory limits exist only where the Day 14 isolation sets them.
- No language model integration exists in the repository that writes RTL (`requirements-ml.txt` lists optional clients; no code path uses them for patches). This machine has no API key and no local Ollama server (`python -m ava_graph.repair engines`).
