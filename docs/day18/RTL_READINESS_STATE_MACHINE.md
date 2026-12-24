# RTL readiness state machine

Decided by `policy.readiness` from the gate outcomes only, in this order:

| State | Condition |
|---|---|
| NOT_ASSESSED | no usable execution evidence |
| NOT_READY | any gate FAIL |
| BLOCKED | no FAIL; any gate BLOCKED |
| INCOMPLETE | no FAIL or BLOCKED; any INCOMPLETE or UNKNOWN |
| CONDITIONALLY_READY | all PASS, NOT_APPLICABLE or WAIVED, with at least one WAIVED |
| READY_FOR_ENGINEERING_REVIEW | all PASS or NOT_APPLICABLE |

READY_FOR_ENGINEERING_REVIEW means that under this policy version the recorded evidence for this revision satisfies every configured gate, so an engineer can review the design. It is not tapeout approval, signoff, timing closure, physical verification, complete formal verification or a proof of correctness; every assessment and dossier says so in `not_claimed`.

Each assessment is computed afresh; history is the sequence of stored assessments.
