# Campaign replanning policy and stop conditions

Replanning may only add tests or retries. A mandatory test is never skipped or downgraded; settled results are never discarded on resume.

Stop conditions (`engine.STOP`), first that applies:

| Stop | Meaning | Success? |
|---|---|---|
| BLOCKED | plan blocked (budget or tools) | no |
| INVALID | a selected test's evidence is invalid in VOE | no |
| MANDATORY_OBJECTIVE_FAILED | a test of a required objective failed (or a mandatory test failed) | no |
| INTERRUPTED | scheduled tests not settled; resumable | no |
| INCOMPLETE | a mandatory test has no verdict | no |
| CONTRADICTORY | results disagree (Day 14 conflict) or an optional test failed | no |
| UNRESOLVED_OBJECTIVES | all passed, but a required exposed objective has no non-inferred passing test | no |
| TIME_BUDGET_EXHAUSTED | (recorded on rounds) expansion stopped; what ran stands | as assessed |
| OBJECTIVES_MET | every selected test reached a verdict, none failed, required exposed objectives addressed, evidence valid | yes |

`design_correctness` is always NOT_CLAIMED: passing a subset of objectives is not a proof the design is correct (same rule as Day 14).
