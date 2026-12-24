# Day 16 repair evaluation

Engine: `ava-guarded-repair/1.0 (deterministic: region restore + single-edit search; no language model)`. I checked for model access on this machine (no API keys, no local inference server) and found none, so no candidate here came from a language model. `repair.available_engines()` reports this, and every candidate records the engine string.

Source: `raw/metrics.json` (`repair`), `raw/baseline_comparison.json`, candidate records in each case directory (`candidate.json`, `patch.diff`, `validation.json`, `assessment.json`, `audit.jsonl`).

## Engine-generated candidates

| Measure | Result |
|---|---|
| Candidate entries generated | 29, across 11 scenarios (groups in one scenario that blame the same region share one candidate, so it is validated once) |
| Groups refused with INSUFFICIENT_EVIDENCE_FOR_REPAIR | S08 x2, S11 x3, S12 x3 |
| Groups refused as NO_RTL_REPAIR (testbench / not reproduced) | S09, S17, S19 second group |
| Candidates that compiled (Verilator lint, Yosys synth) | every validated candidate |
| Fully validated (control run + Day 15 plan + comparison) | 11 |
| PATCH_VALIDATED_FOR_REVIEW | 9 (S01-S07, S16, S19) |
| PATCH_REJECTED | 1 (S12: AND still broken) |
| PATCH_VALIDATION_INCOMPLETE | 1 (S18: formal could not run) |
| Validated for review, but the evaluation-only full regression found a failure | 0 |
| Original failure reproduced on the control worktree before judging | yes, in every validation |

Every candidate for review changed 1 or 2 lines in one file. None removed an assertion or touched a test or testbench file (`static_check` rejects those paths).

## Engineer diffs (the guard, not the generator)

| Scenario | Diff | Outcome |
|---|---|---|
| S13 | SLL width "fixed" to 3 bits | PATCH_REJECTED: original tests still fail |
| S14 | fixes SLTU, breaks SUB | PATCH_REJECTED: newly failing tests |
| S15 | correct fix plus an edit in another file | REJECTED_BY_STATIC_CHECK |

## Comparison with the Day 7 repair rule

Day 7 `intel/patch.propose` reverts every hunk of the suspect commit in the files the failing tests read. On the same scenarios:

| Scenario | Day 7 rule, changed lines | also reverts the decoy | Day 16 candidate, changed lines |
|---|---|---|---|
| S02, S03, S04 | 4 | yes | 2, decoy untouched |
| S01, S05, S07, S16 | 2 | no | 2 |
| S06 | 1 | no | 1 |
| S08 | 8 (two files) | no | none (abstained) |

So Day 16 matches Day 7 where the commit holds only the fault, and is narrower where the commit also holds an unrelated change. Day 7 has no answer for S19 (no introducing commit).

## Not measured

- Human acceptance rate: no reviewer data.
- Repair reproducibility across machines: every candidate is deterministic from its request (the request hash is recorded), but I reran only on this machine.
