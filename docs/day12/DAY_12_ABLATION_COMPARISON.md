# Day 12 ablation comparison

> Scope: synthetic fixtures; real timings on one 4-CPU machine.

## Trust fixes, one attack each (E1, 10 chains)

Each fix is a separate rule, and each Day 11 attack hits exactly one of them, so the per-attack rows are the ablation: remove a fix and only its row reverts.

| Fix | Attack it closes | Without the fix (main) | With the fix (branch) |
|---|---|---|---|
| 1 Human attestation can't confirm | `human_attestation_fabricated` | VERIFIED 10/10 | SUPPORTED 10/10 |
| 2 Independent check must be a different program | `independent_is_same_program` | VERIFIED 10/10 | SUPPORTED 10/10 |
| 2 (control) | Check by a genuinely different program | VERIFIED (Day 12 harness) | VERIFIED 10/10 |
| 3 Commit must be in the given repository | `commit_random_resealed` | SUPPORTED 10/10 | INCOMPLETE 10/10 |
| 3 (limit) | Same attack, no repository given | SUPPORTED | SUPPORTED 10/10 (unchecked) |

Day 11's whole-model ablation still holds on the branch: a consumer that trusts the record's own outcome field accepts 100/110 bad records; the trust model accepts 10/110 on the Day 12 harness (`forged_outcome_resealed`, the documented limit), down from 20/110.

## History cache on and off

"Off" is main; "on" is the branch. Same graphs, same requests, same answers (`raw/answers_*.json` are identical). Times are in `DAY_12_BEFORE_AFTER_BENCHMARKS.md`.

## Root cause and regression (E4)

Day 11's ablations re-run on the branch give identical counts: removing trust labels still produces 25 wrong root causes; removing reproductions still empties the confirmed tier (45 → 0) without changing F1. The Day 12 changes don't alter what these ablations show.
