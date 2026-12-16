# Trust model — `ava_evidence/trust.py`

The question it answers is narrow: **what does the evidence for this one execution
support?** It never says the design is correct, that coverage closed, that the test
was a good test, or who produced the record. Every assessment carries those four
items in `not_claimed`.

## Six separate answers, no percentages

| Dimension | Values | Comes from |
|---|---|---|
| `execution_outcome` | PASSED, FAILED, INCOMPLETE, ERROR, UNKNOWN | the observed exit status only |
| `evidence_completeness` | COMPLETE, PARTIAL, MISSING | validation state |
| `evidence_integrity` | INTACT, PARTIAL, BROKEN, UNCHECKED | re-hashing files against the record |
| `reproducibility` | NOT_VERIFIED, READY, ATTEMPTED, SUCCEEDED, FAILED | packages and attempt records |
| `independent_verification` | NONE, AI_ONLY, NOT_INDEPENDENT, CONFIRMED, DISPUTED | checks that cite other records |
| `overall` | VERIFIED, SUPPORTED, FAILED, INCOMPLETE, UNVERIFIED, CONTRADICTORY, INVALID | first rule below that applies |

Every assessment names the rule that decided it and lists the findings behind it.

## Rules, in order

| Rule | Overall | When |
|---|---|---|
| R1 | INVALID | validation INVALID, or an artifact or the record changed |
| R2 | CONTRADICTORY | the record disagrees with itself, an independent check disagrees, or a valid re-run disagrees |
| R3 | FAILED | the observed outcome is a failure |
| R4 | UNVERIFIED | no observed exit status behind the result (labels, declared results) |
| R5 | INCOMPLETE | the run was incomplete or errored, or required evidence is missing |
| R7 | VERIFIED | observed pass **and** COMPLETE **and** INTACT **and** reproduction SUCCEEDED **and** independent check CONFIRMED |
| R6 | SUPPORTED | observed pass with complete evidence, short of R7 |

R7 is checked before R6 so that SUPPORTED is the default for a good run. A passing
simulation with complete, intact evidence is SUPPORTED, not VERIFIED.

## What counts as independent

- `kind: ai` → AI_ONLY. An AI-written report is never independent evidence.
- `independent: false`, or the checker is the producer → NOT_INDEPENDENT.
- `kind: tool` counts only if it cites a stored record that is a different execution
  of the same `test.id`, uses non-Python tools disjoint from the original's (a second
  Verilator run is not independent of the first), validates COMPLETE and has an
  observed exit. Agreement → CONFIRMED; disagreement → DISPUTED.
- `kind: human` needs a checker, evidence and a result, and is recorded as an
  unauthenticated attestation.
- DISPUTED outranks CONFIRMED.

## What counts as a reproduction

An attempt is its own record with `reproduction.of` and `of_digest` naming the exact
original. It only counts if it is a different execution, validates COMPLETE, and has
the same activity, test id, config hash, seed and commit, a clean tree, the same input
hashes and the same tool versions. Otherwise it is ATTEMPTED (does not count). A valid
attempt with a different outcome or output hash is FAILED, which makes the original
CONTRADICTORY (R2). Outputs listed in `test.config.nondeterministic_outputs` are not
compared. A record that names files that are missing locally is NOT_VERIFIED, not READY.

## Transitions

`transition(current, target, assessment)` lets a stored state move only to the
assessed state or something weaker. From VERIFIED: SUPPORTED, INCOMPLETE, UNVERIFIED.
From SUPPORTED: INCOMPLETE, UNVERIFIED. From anything else: only itself or
UNVERIFIED. Anything above the evidence raises `TrustViolation`. A downgrade is
always allowed.

## Adversarial tests (all in `tests/test_trust_model.py` and friends)

Each one tries to reach a false VERIFIED or SUPPORTED:

| Attempt | Result |
|---|---|
| A user label "VERIFIED" with no execution | UNVERIFIED (R4) |
| Exit status declared rather than observed, plus an independent check | UNVERIFIED |
| Editing an output after the run | INVALID (R1) |
| Editing the record without resealing | INVALID (`invalid:record_digest`) |
| Relabelling exit 1 as pass and resealing | CONTRADICTORY (outcome vs exit) |
| AI report as the independent check | AI_ONLY; stays SUPPORTED |
| Producer checking its own run | NOT_INDEPENDENT |
| Check citing a missing or incomplete record | does not count |
| Reproduction citing a wrong digest, or with a different seed | ATTEMPTED, does not count |
| Setting the stored state above the assessment | `TrustViolation` |
| Confidence band "VERIFIED" from AVA's report | carries no weight |

## Known limit (tested, not hidden)

Someone who can rewrite a record and every file it names can reseal a consistent
forgery: exit 1 changed to exit 0 with matching outcome. Hashes cannot catch that,
because a hash shows integrity against a reference, not authorship.
`test_resealed_forgery_is_a_documented_limit` shows the forgery assessed SUPPORTED,
then shows an independent re-run observing the real exit and turning it CONTRADICTORY.
That is why VERIFIED requires a reproduction and an independent check.
