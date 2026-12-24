# Baseline-versus-patch comparison

Both sides run in the same validation, against the same test set, with the same seeds, tools and configuration. The baseline side is the failing revision (the control), not an earlier passing revision, so the comparison isolates the patch.

| Change | Control | Candidate |
|---|---|---|
| fixed | fail | pass |
| newly_failing | pass | fail |
| still_failing | fail | fail |
| no_verdict | no verdict on either side | |
| unchanged_pass | pass | pass |

Decision (`validate.decide`), first match wins:

1. an original failing test is not `fixed`, or any test is `newly_failing`, or another test still fails: PATCH_REJECTED
2. the original failure did not reproduce on the control: PATCH_VALIDATION_INCONCLUSIVE
3. a test without verdict, or lint/synthesis could not run: PATCH_VALIDATION_INCOMPLETE
4. results disagree (plan stop CONTRADICTORY): PATCH_VALIDATION_INCONCLUSIVE
5. a formal test of the changed module exists and did not run, or the plan did not reach OBJECTIVES_MET: PATCH_REQUIRES_ADDITIONAL_TESTING
6. otherwise PATCH_VALIDATED_FOR_REVIEW

Coverage differences are not compared: the minicore testbenches report no coverage bins (Day 15 backlog item 6). Runtimes of both sides are recorded per campaign.
