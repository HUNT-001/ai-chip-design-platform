# Verification objective completeness

Per objective (`assess._objective`), in order:

| Status | Meaning |
|---|---|
| VIOLATED | a stage that addresses it has a FAIL whose record is not INVALID |
| UNRESOLVED | its results are in an open conflict and it has no FAIL of its own |
| UNADDRESSED | no stage reached a usable verdict |
| PARTIAL | some stages reached a verdict, others did not (not run, timed out, error, invalid) |
| INSUFFICIENT_STRENGTH | everything passed, but `needs: exhaustive` and no exhaustive PASS exists |
| MET | every stage passed at the strength asked for, no conflict |

"Addressed" (used for the final vstate) means every stage that addresses the objective reached PASS or FAIL with usable evidence.

Examples from the tests: a BMC pass against an exhaustive objective is INSUFFICIENT_STRENGTH (`test_s09_*`); a timed-out proof leaves it UNADDRESSED and the campaign TIMED_OUT (`test_s03_*`); a failed build leaves the simulation objective PARTIAL (`test_s13_*`).
