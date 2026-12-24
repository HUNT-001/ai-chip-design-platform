# Day 16 results, re-read for what the baseline did

Day 16 reported 9 patches validated for review (S01-S07, S16, S19). Day 16 did not record which strategy produced each one; the code path settles it. `repair.generate` tries `RESTORE_REGION` first whenever a passing baseline changed the diagnosed region, and tries the single-edit catalogue only when no restore candidate exists.

| Scenarios | Passing baseline | Validated candidate | What it was |
|---|---|---|---|
| S01-S07, S16 (8) | yes | `RESTORE_REGION` | the baseline's own text for the region |
| S19 (1) | no | `SINGLE_EDIT` | one catalogue edit (`$signed` removed), the same class as the injected fault |

Region-revert experiments did the same job on the diagnosis side: Day 16 ran 60 region restores, and the Day 7 rule for CONFIRMED is an intervention plus a reproduction, where the intervention was nearly always restoring the region and seeing the tests pass.

So the Day 16 figure "9 for review" splits into 8 cases where the answer came from the baseline and 1 where the catalogue held the injected fault class. Neither is evidence that the engine can write a fix it was not handed. From Day 17 on every candidate carries `basis` (`baseline_restore`, `catalogue_edit`, `engineer`), and the evaluation reports the three apart.

Day 16's other figures still stand as what they measured: triage categories, abstentions (S08, S11, S12, S17), engineer-diff rejection (S13-S15) and the S18 incomplete-evidence case do not depend on restore.
