# Cross-execution failure correlation

Code: `ava_graph/repair/correlate.py`. Tests: `test_correlation_relations_and_groups_keep_every_record`, `test_shared_module_alone_is_only_potentially_related`, `test_regression_status`, `test_regression_present_reappeared_and_no_baseline`, `test_weak_baseline_never_confirms_a_regression`.

## Pairwise relations

| Relation | Rule | Strength |
|---|---|---|
| EXACT_DUPLICATE | same stage, RTL digest, configuration, seed, tools, signatures and subcategory | derived |
| STRONGLY_CORRELATED | same RTL bytes and a shared failing input (operation and operands), a counterexample operation the simulation also saw fail on a shared declared module, or the same tool-reported file:line | inferred (operands, operation) / derived (location) |
| POTENTIALLY_RELATED | same category and a shared declared module or objective, but no shared input | inferred |
| UNRELATED | different categories, or nothing declared in common | derived |
| INSUFFICIENT_EVIDENCE | either side UNKNOWN or INCONCLUSIVE | derived |

A shared module name is never enough for a group: it gives POTENTIALLY_RELATED, which does not join groups. Groups are connected sets under EXACT_DUPLICATE and STRONGLY_CORRELATED. Each group lists member failure ids; the triage records are not merged, edited or dropped.

## Regression status

From earlier verdicts of the same stage (`history`, oldest first):

| Status | Meaning |
|---|---|
| PRESENT_IN_BASELINE | it already failed at the baseline |
| REAPPEARED | failed earlier, passed after, fails again |
| CONFIRMED_REGRESSION | baseline passed on strong evidence (VOE SUPPORTED/VERIFIED), only the RTL bytes differ, and the failure was observed twice at the failing setup |
| REGRESSION_CANDIDATE | the baseline passed but the failure was seen once, or something besides the RTL differs, or the baseline pass is weak: a temporal correlation |
| TOOLCHAIN_ASSOCIATED | same RTL, different tool versions |
| SEED_DEPENDENT | same RTL, tools and configuration passed with another seed |
| INTERMITTENT | the identical setup passed before |
| NO_BASELINE | no earlier verdict |

A single observation never becomes CONFIRMED_REGRESSION. In the Day 16 loop the second observation comes from the RERUN_IDENTICAL experiment, which root cause records as `reproduced`.
