# VOE trust model improvements

> Scope: synthetic records from a short Python stand-in tool. VOE's intake delegates trust to `ava_evidence`, so that is what changed. No voe* script was run.

## Changes

| # | Problem (E1) | Change | Where |
|---|---|---|---|
| 1 | A fabricated human attestation reached VERIFIED | A human attestation never confirms; it shows as `NOT_INDEPENDENT`. A human check that disagrees still disputes. | `ava_evidence/trust.py` |
| 2 | The same program under another tool name reached VERIFIED | A tool check counts only if its run's program differs: the recorded command, or the bytes of an input the command names. No recorded command means it can't confirm. | `trust.program_fingerprint` |
| 3 | A commit missing from the repository stayed SUPPORTED | With a full git checkout as the `repo` base, a commit that isn't in it makes the record INCOMPLETE. Shallow clones, non-git copies and no repository leave it unchecked. | `ava_evidence/validate.py` |

The six dimensions stay separate (outcome, completeness, integrity, reproducibility, independent verification, overall), and every decision still names the rule that made it. Missing or invalid evidence still can't produce VERIFIED.

## Adversarial re-run (E1, 10 chains, seeds 1101–1110)

| | Day 11 harness on main | Day 11 harness on the branch | Day 12 harness on the branch |
|---|---|---|---|
| False VERIFIED | 20/180 | 0/180 | 0/200 |
| False acceptance | 40/180 | 20/180 | 10/200 |
| Detection | 140/180 | 160/180 | 190/200 |
| False rejection, VERIFIED controls | 0/10 | 10/10 | 0/10 |
| False rejection, SUPPORTED controls | 0/10 | 0/10 | 0/10 |

The middle column's 10/10 false rejections are expected: the Day 11 control was itself a same-program check, so a correct fix rejects it. The Day 12 harness replaces it with a check by a second program and passes the repository to `assess`; both corrections were fixed before the run. Raw: `docs/day12/raw/e1_trust_day12.json`.

## What remains

- `forged_outcome_resealed` (a failing run rewritten to pass and resealed) is still SUPPORTED. A seal is a checksum, not a signature. Only a re-run catches it, and it can't reach VERIFIED without one.
- Independence is still declared: someone who writes both records can declare different programs. Closing that needs signed records or a trusted runner.
- `commit_random_no_repo` stays SUPPORTED by design: with no repository there is nothing to check against.
