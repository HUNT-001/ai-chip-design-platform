# Evidence-driven root-cause engine

Code: `ava_graph/repair/rootcause.py`. Tests: `test_hunks_and_root_cause_rank_the_changed_region_over_the_testbench`, `test_confirmed_needs_an_intervention_and_a_reproduction`, `test_infrastructure_groups_get_no_rtl_diagnosis`.

## Why this extends Day 6/7 instead of calling it

Day 6/7 `intel.investigate` grades hypotheses about one run recorded in the Day 4 bug-report format. Day 14 campaigns write no bug report, so the graph has no `Failure` node for `debug_failure` to start from (audit gap G1). Rather than build a second evidence store, the engine reads Day 16 triage records and keeps the Day 6/7 rules:

- tier names from `intel.investigate.TIERS` (confirmed, strongly_supported, weak, insufficient_evidence);
- the Day 7 confirmation rule: `confirmed` needs an independent check. Here that means an intervention (restoring one region made every failing test of the group pass) plus a reproduction (the unchanged rerun failed again);
- a weak baseline cannot support a regression claim (Day 7 F5).

Day 6/7 code is unchanged and still serves Day 4-format graphs.

## One analysis per correlated group

`analyse(group, failures, localizations, ctx)`:

1. If every failure is INFRASTRUCTURE: `NOT_APPLICABLE`, no hypotheses.
2. RTL_REGION / HEADER_DEFINE hypotheses from each failure's localization candidates; RTL_MODULE for each declared module without a region.
3. Competing explanations always generated: TESTBENCH_OR_REFERENCE, CONFIGURATION, TOOLCHAIN, NONDETERMINISM.
4. Supporting evidence: localization rules (tool location, operation decode, changed since baseline, unreset register, changed header define), several independent engines failing, a confirmed regression, verification-only changes, configuration or tool differences, varying outcomes.
5. Contradicting evidence: an exhaustive proof of the same objective on the same RTL (strong), a passing declared test on the same RTL (weak: it may not reach the region), a region unchanged since the baseline while the failure is new (medium), independent references all failing (strong, against the testbench), no verification change since the baseline (medium, against the testbench and the configuration).
6. Score and tier (`ROOT_CAUSE_HYPOTHESIS_MODEL.md`), group status (`ROOT_CAUSE_CONFIDENCE_AND_LIMITATIONS.md`).

`apply_experiment(report, result)` folds an executed experiment back in and re-tiers.

## Statuses

CONFIRMED, STRONGLY_SUPPORTED, WEAK, UNRESOLVED (top tier insufficient_evidence), MULTIPLE_PLAUSIBLE (top is weak or unresolved and another hypothesis is within 2 points), NOT_APPLICABLE.
