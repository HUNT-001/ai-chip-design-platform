# Verification planning security and safeguards

| # | Safeguard | Where | Test |
|---|---|---|---|
| 1 | Optimisation cannot bypass mandatory policy | `select.select` (mandatory first; Day 8 select keeps them) | `test_budget_never_drops_a_mandatory_test_it_blocks_the_plan` |
| 2 | Budgets cannot weaken requirements | BLOCKED plan; `engine.approve` refuses it | `test_unapproved_or_blocked_plans_do_not_run` |
| 3 | Cache identity holds every correctness input | `cache.identity` | `test_identity_changes_with_every_correctness_input` |
| 4 | Corrupt or incomplete evidence is not reused | `Cache.lookup` + `ava_evidence.trust` | cache tests (tampered, missing, corrupt, no verdict) |
| 5 | Risk scores do not override policy | scores only rank optional tests | selection tests |
| 6 | Inferred links stay distinguishable | `basis` on every relation; graph strength inferred | `test_every_relation_names_its_basis...`, graph test |
| 7 | Replanning keeps evidence | add-only expansion; settled results kept on resume | `test_expansion_can_only_add`, interruption test |
| 8 | Failed or inconclusive never becomes PASS | outcome mapping; E2 retries never count | `test_no_verdict_is_retried_once...` |
| 9 | Tool failures are not design failures | no_verdict / INCOMPLETE, separate from fail | same |
| 10 | Missing tools are not passes | X4 / BLOCKED; Day 14 records unavailable stages as not run | `test_a_mandatory_test_whose_tool_is_missing...` |
| 11 | Raw evidence traceable and immutable | sealed records, cache entries carry digests, each round is a Day 14 campaign directory | cache tests |
| 12 | Every modification audited | hash-chained `audit.jsonl` per plan | `test_the_audit_log_chain_verifies` |
| 13 | VOE trust constraints intact | no VOE code changed; Day 14 intake unchanged; reuse re-runs trust | full suite |

Other controls: no API operation runs a plan; approval needs a named engineer; the evaluation runs RTL only from this repository's fixture, in a scratch directory, through the Day 14 runner's allow-listed environment and resource limits. VOE scripts were not run or changed.
