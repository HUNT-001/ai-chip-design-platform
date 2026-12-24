# Traceability completeness policy

1. A requirement is MAPPED only when every objective it names exists in the catalog and has at least one verifying test. One missing objective makes it PARTIALLY_MAPPED; none makes it UNMAPPED. A PARTIALLY_MAPPED requirement cannot be VERIFIED_WITH_EVIDENCE.
2. VERIFIED_WITH_EVIDENCE needs every objective VERIFIED: at least one verifying test with a fresh, VOE-valid PASS whose strength meets the objective's `needs` (`exhaustive` needs an unbounded proof), and every policy-mandatory verifying test passing.
3. An association is never evidence: a mapped test without a fresh result leaves the objective NOT_EXECUTED.
4. A fresh FAIL makes the objective FAILED; a fresh PASS and a fresh FAIL from tests in different independence groups make it CONTRADICTORY.
5. Waivers move a requirement to WAIVED (shown apart), never to VERIFIED.
6. Gate G01 (traceability) applies rules 1 to the policy's scope (mandatory requirements in `phase18/policy.json`); non-mandatory gaps stay listed as open gaps.

In this repository REQ-TOP-02 (throughput) names `mc.top.throughput`, which the catalog does not have, so it is UNMAPPED and an open REQUIREMENT_UNMAPPED gap in every assessment. It is deliberately not mandatory in policy 1.0.0.
