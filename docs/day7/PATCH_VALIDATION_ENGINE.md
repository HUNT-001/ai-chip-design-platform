# Patch validation engine

Code: `ava_graph/intel/patch_validation.py`. Examples: `demo/demo3_*`.

## Entry point

```python
validate(pdir, repo, graph, runner, ingest, elaborate=default_elaborate, handoff=None)
```

* `runner(tree, test, execution_id, setup) -> (sealed record, run dir)` runs one
  test against a worktree. The fixture provides `holdout.make_runner`; for Ibex
  a runner around `validation/ibex/run_ibex.sh` is a Day 8 item.
* `ingest(runs, tree) -> graph` turns the new records into a separate graph, so
  the comparison uses the same provenance rules as everything else.
* With no runner the engine writes `handoff_validate.sh` and reports
  `PATCH_NOT_TESTED`. The CLI `ava patch validate` always takes this path; no
  API op validates.

## Steps

0. **Trust and approval.** `patch.load` re-checks the diff digest and the audit
   chain; a mismatch gives `PATCH_REJECTED`. The state must be
   `APPROVED_FOR_VALIDATION` (an engineer's decision), otherwise the call is
   refused. Stored `safety_problems` give `PATCH_REJECTED`.
1. **Applicability.** `git worktree add` on `ava-validate/<id>` at the source
   revision, `git apply --check`, `git apply`, commit as `ava-patch-engine`. A
   second worktree at the unpatched revision is the control.
2. **Syntax and elaboration** of the modified files: Verilator `--lint-only` or
   Icarus if installed; the fixture uses its own front end. If no tool exists the
   step is recorded `executed: false` and the best possible status is
   `PARTIALLY_VALIDATED`.
3. **Targeted tests**: the failing test(s), patched and control, with the failing
   run's seed, tools and configuration.
4. **Recommended tests** for the modified files (`recommend_tests`).
5. **Broader tests**: every other test in the graph.
6. **Comparison** per test, control versus patched, with `compare_executions` on
   the ingested records.
7. **New failures**: tests that pass on the control and fail when patched.
8. **Provenance** of every run: trust, dirty flag, commit; runs that did not run.

Worktrees and `ava-validate/*` branches are removed in a `finally` block; the
records are kept in the patch directory under `runs/`.

## Statuses

| Status | When |
|---|---|
| `PATCH_REJECTED` | tampered record or log, unsafe diff, does not apply, or fails elaboration |
| `PATCH_NOT_TESTED` | no runner here; handoff written; state stays APPROVED_FOR_VALIDATION |
| `TESTS_FAILED` | a targeted test still fails, or any test newly fails |
| `PARTIALLY_VALIDATED` | some run did not run, a run is weak or dirty, or elaboration could not run |
| `REQUIRES_HARDWARE_VALIDATION` | everything passed but the patch touches constraint, board or bitstream files |
| `VALIDATED_IN_AVAILABLE_ENVIRONMENT` | targeted tests now pass, nothing new fails, every run is strong and clean |

A patch is not called successful because the original failure went away: the
status also needs no new failure across the recommended and broader tests, and
clean provenance for every run. `VALIDATED_IN_AVAILABLE_ENVIRONMENT` means "in
this environment, with this simulator"; it says nothing about hardware.

## Demo results (real runs on the synthetic tinysoc fixture)

| Case | Status | Detail |
|---|---|---|
| revert of the suspect hunk in `rtl/alu_and.sv` | VALIDATED_IN_AVAILABLE_ENVIRONMENT | t-and fail to pass; 8 other tests pass on both sides; 18 runs, all strong and clean |
| same fix plus a change to `rtl/decode.sv` | TESTS_FAILED | new failures: t-add, t-addi, t-mul, t-sll, t-sub |
| diff written against text not in the revision | PATCH_REJECTED | `git apply --check` fails |
| diff edited after approval | PATCH_REJECTED | digest mismatch |
| validation before approval | refused | "validation needs engineer approval first (state is PROPOSED)" |
| no runner | PATCH_NOT_TESTED | `demo3_handoff_validate.sh` written, not executed |

Isolation check for the good patch: every ref identical before and after; only
`main` remains; no extra worktree (`demo2_isolation_check.json`).

## The handoff script

Creates a patched worktree and a control worktree at the source revision,
applies the patch with `git apply --check` first, lints the modified HDL with
Verilator, and (for Ibex files) runs `validation/ibex/build_ibex.sh`,
`build_programs.sh` and `run_ibex.sh` in both. It contains no push, merge or
force command. It was generated, not run: Verilator, Spike and Vivado are not
available in this environment.

## Not done

* No Ibex runner: an Ibex patch can only reach `PATCH_NOT_TESTED` here.
* Runners have a per-run timeout (60 s in the fixture) but no memory or CPU cap.
* Tests run serially.
