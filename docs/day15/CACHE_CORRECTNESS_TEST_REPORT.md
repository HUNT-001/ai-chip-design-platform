# Cache correctness test report

Unit tests in `tests/test_day15_planning.py` use real sealed `ava-evidence/1.0` records of a Python command (`ava_evidence.manifest.run_and_record`) in a temporary git repository, and the real `ava_evidence.trust` assessment. No EDA tool is involved; the records are real, the stage kinds are Day 14's.

| # | Case | Expected | Result | Test |
|---|---|---|---|---|
| 1 | exact same inputs | REUSE after VOE re-validation | REUSE, integrity INTACT | `test_exact_inputs_are_reused_after_voe_revalidation` |
| 2 | changed RTL source | different key, MISS | MISS | `test_changed_rtl_misses`, `test_identity_changes_with_every_correctness_input` |
| 3 | changed testbench | different key | different key; restoring it restores the key | `test_identity_changes_with_every_correctness_input` |
| 4 | changed tool version | different key | different key | same |
| 5 | changed random seed | different key | different key | same |
| 6 | changed build configuration (define, design parameter) | different key | different key | same |
| 7 | missing artifact | REJECT | REJECT | `test_a_missing_cached_artifact_is_rejected` |
| 8 | modified artifact | REJECT artifact_changed | REJECT artifact_changed | `test_a_modified_cached_artifact_is_rejected` |
| 9 | incomplete original evidence | never stored | `put` returns None for a stage without a verdict, a missing stage, or a missing tool version | `test_a_run_without_a_verdict_is_never_cached`, `test_a_missing_tool_version_makes_the_identity_incomplete_and_unstorable` |
| 10 | corrupted cached record or entry | REJECT | REJECT corrupt_entry (entry edited); REJECT record_invalid (record edited) | `test_a_corrupt_entry_is_rejected`, `test_a_tampered_record_is_rejected` |
| - | failing result | reused as a failure | REUSE, outcome fail | `test_a_failing_result_is_reused_as_a_failure` |

No invalid entry was accepted. Stale-cache acceptance in these tests: 0 of 6 rejection cases.

Real-tool cache behaviour (entries from real Day 14 runs, a changed-RTL lookup, a tampered simulation log, and a full re-run of each plan from the cache) is reported in `DAY_15_INCREMENTAL_VERIFICATION_RESULTS.md`.
