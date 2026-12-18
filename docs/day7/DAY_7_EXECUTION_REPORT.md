# Day 7 execution report

Branch `feat/day7-debugging`, local only. It is stacked on
`fix/intel-baseline-overclaims` (PR #225, open), so it contains #225's two
commits. Nothing was pushed, merged or deployed.

## Implemented

| Part | Result | Doc |
|---|---|---|
| 1 Audit of Day 6 (merged on `main`) | 6 findings; 2 fixed (F1 confirmation rule, F4 separate episodes), F5 fixed in #225 | `DAY_7_DAY_6_AUDIT.md` |
| 2 Validation framework | dev seeds 1–3, holdout seeds 101–105, 11 classes covering the brief's 10; engine in a separate process; leak and import checks | `ROOT_CAUSE_VALIDATION_FRAMEWORK.md`, `FAULT_INJECTION_AND_MUTATION_TESTING.md` |
| 3 Debugging workflow | 9 steps with an audit trail; tiers confirmed / strongly supported / weak / insufficient; confirmed needs a reproduction (and a control for configuration faults) | `AUTONOMOUS_DEBUGGING_ARCHITECTURE.md` |
| 4 Patch proposals | revert of the suspect hunks, or a registered hand-written diff; full record; files outside the repo; throwaway worktrees only | `PATCH_GENERATION_SPECIFICATION.md` |
| 5 Patch validation | six statuses; patched versus control runs; new-failure and provenance checks; handoff script when no runner | `PATCH_VALIDATION_ENGINE.md` |
| 6 Test selection | random, dependency, history, Day 6 on 25 mutation events | `INTELLIGENT_TEST_SELECTION_EVALUATION.md` |
| 7 Forge integration | platform payload, 4 API ops, approval checkpoints; Forge repo untouched (X7) | `FORGE_DEBUGGING_INTEGRATION.md` |
| 8 Coordination | register (T49–T58) and handoff H4 in the project folder `ai-chip-design-platform/day7/` | not in the repo |
| 9 Security | 14 checks; 3 fixed (repo hooks, patching test scripts, unbounded shifts); 2 open (runner limits, chain anchoring) | `SECURITY_REVIEW_DAY_7.md` |
| 10 Reports | 12 documents in `docs/day7/` | this folder |

## The three demonstrations (`docs/day7/demo/`, real runs on the synthetic fixture)

1. **Known failure investigated** (`demo1_investigation.md/json`): t-and fails at
   commit 575408168b25. Conclusion: strongly supported, that commit changed
   `rtl/alu_and.sv`, the only file whose bytes differ from the passing baseline.
   Not confirmed, because the failing run was not reproduced. The ground truth,
   kept apart from the engine, names the same commit. Two more reports show a tool
   change (environment) and a dirty run (insufficient evidence).
2. **Patch generated without touching main** (`demo2_patch_revert/`,
   `demo2_isolation_check.json`): P-18b9b0360183 reverts `a ^ b` to `a & b` in
   `rtl/alu_and.sv`. Every ref is identical before and after; only `main`
   remains; no worktree is left.
3. **Patch tested** (`demo3_*`): after an engineer approval, the good patch is
   VALIDATED_IN_AVAILABLE_ENVIRONMENT (t-and fail to pass, 8 other tests pass on
   both sides, 18 strong and clean runs). A bad patch is TESTS_FAILED (5 new
   failures). A stale patch and a tampered patch are PATCH_REJECTED. Validation
   before approval is refused. With no runner the result is PATCH_NOT_TESTED plus
   a handoff script.

On the real Ibex sample (`demo4_*`) the conclusion is an injected trace fault
recorded in the configuration, now strongly supported rather than confirmed, so
no source patch is proposed.

## Passed

* 67 Day 7 and intel tests; full suite 3231 passed, 0 failed (Day 6 command).
* Holdout: Day 7 engine root cause 79 TP, 0 FP, 10 TN, 0 FN; Day 6 engine
  42 TP, 0 FP, 10 TN, 37 FN. Synthetic data; not real-world accuracy.

## Failed

* `tests/test_agents.py::test_ava_generate_suite_smoke`, environmental, also on
  unmodified `main`.

## Not executed

* Verilator, Spike, Vivado, any FPGA or hardware: not installed here. Every HDL
  step is in a generated handoff script, not run.
* No Ibex patch was validated; there is no Ibex runner yet.
* `tests/test_llm_handler_narrow.py` (needs `httpx`, not installed).

## Needs Pavan

* Approval to push `feat/day7-debugging` and open a draft PR (after or stacked
  on #225).
* Merging #225.
* Running one Ibex patch validation in WSL (register T54).

## Files

New: `ava_graph/intel/{debug,patch,patch_validation,holdout,validation,infer,selection,demos7}.py`,
`tests/test_day7.py`, `docs/day7/` (12 reports, `demo/`, `raw/`).

Modified: `ava_graph/intel/investigate.py` (confirmation rule, `_separated`),
`ava_graph/intel/scenarios.py` (reproduction runs), `ava_graph/api.py` (4 ops,
`patch_root`), `ava_graph/forge.py` (`debug_panel`), `ava_graph/__main__.py`
(`debug`, `patch`, `serve --patch-root`), `tests/test_intel.py`,
`docs/intel/ROOT_CAUSE_ANALYSIS_IMPLEMENTATION.md`, `docs/intel/demo/`
(regenerated), `CHANGELOG.md`.

Deleted: none.

## Commands

```
python -m pytest tests/test_day7.py tests/test_intel.py -q
python -m ava_graph.intel.validation --out OUT --split both --label day7 --engine-root .
python -m ava_graph.intel.selection --out selection.json --seeds 101 102 103 104 105
python -m ava_graph.intel.demos7 --out docs/day7/demo --sample sample_graph.json
```
