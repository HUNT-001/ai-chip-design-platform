# Day 7 audit of the Day 6 regression intelligence

Scope: `ava_graph/intel/` as merged on `main` in PR #223 (4bbaf028). The Day 7
brief says Day 6 was not pushed; it was pushed and merged on Dec 17, so this
audit reads the merged code. Day 6 was not rewritten. Two changes were made
because a concrete defect justified them (F1, F4), both in
`ava_graph/intel/investigate.py`, and both are covered by tests.

This branch is stacked on `fix/intel-baseline-overclaims` (PR #225, still open),
which fixes two overclaims found on Dec 17 (issue #224). Where this audit says
"#225", it means that change.

## Summary

| # | Finding | Severity | Status |
|---|---|---|---|
| F1 | A configuration hypothesis was graded **confirmed** from the run's own fault label, which is the expected answer | High | Fixed (confirmation rule) |
| F2 | The 3,209-test figure excludes `tests/test_agents.py` | Low | Reproduced; disclosed |
| F3 | 24/24 and 7/7 were measured on the fixture the rules were written against; no holdout | High | Replaced by a holdout evaluation |
| F4 | An earlier, already-ended failure episode counted as evidence against a commit | High | Fixed (`_separated`) |
| F5 | The baseline is the nearest passing ancestor, with no trust or cleanliness preference | Medium | Fixed in #225 (`baseline_gate`) |
| F6 | Day 6 test ranking equals plain dependency selection on its fixtures | Low | Measured; Day 8 item |

## Questions from the brief

**How the passing baseline is established.** `queries.investigate_regression`
takes the failing run, walks its commit's ancestors, and picks the nearest
ancestor commit at which the same test passed. Trust and the dirty flag of that
pass were not consulted (F5). PR #225 adds `baseline_gate`, which caps the
conclusion when the baseline is weak or dirty, and a `not_comparable` status in
`history._compare_test`.

**Config versus RTL.** `history.differences` compares the two runs' setups
field by field: configuration digest, seed, tool versions, input digests and the
digest of every source file read. `classify_failure` names the class
(`source_change`, `environment_change`, `configuration_change`, ...) from which
fields differ. This part is sound: it uses recorded digests, not file names.

**Can the root-cause engine read the injected-fault label?** Yes. `Q.origin`
reads `config.mutation`, which the fault injector writes into the run's
configuration. Day 6 graded that hypothesis **confirmed** (F1), so the
"confirmation" was the label read back. On the Day 4 real Ibex sample graph,
Day 6 graded the leading hypothesis of all 646 failures "configuration,
confirmed"; the Day 7 engine grades the same 646 "configuration, strongly
supported" (`raw/ibex_sample_tiers.txt`).

Day 7 rule: confirmed needs an independent check. A configuration cause is
confirmed only when a control run without the fault passed at the same setup and
the failure reproduced. A commit or environment cause is confirmed only when the
failure reproduced. Otherwise the ceiling is strongly supported, and the
rationale says which check is missing. After the change the real sample's
`ibex-mut:csr:store_address` failure reads "strongly_supported ... no control
run without the fault passed at the same setup; the failing run has not been
reproduced" (`docs/day7/demo/demo4_real_ibex_investigation.md`).

**Fixture metadata leakage.** The Day 6 fixture (`scenarios.py`) stores fault
names in the configuration, as the real injector does. That is legitimate input
for the "configuration" hypothesis, but it cannot be its own verification (F1).
The Day 7 holdout generator stores no class names, mutant expressions or truth
markers anywhere the engine reads; `validation.leakage` checks every saved graph
for them and `validation.engine_imports` checks by AST that no engine module
imports the generator or the scorer.

**How confidence and confirmed states are assigned.** `investigate._tier`
grades each hypothesis from: the provenance gate (incomplete, dirty or weak
runs give `insufficient_evidence`), the failure class, the number of
intervening commits that changed what the test read, whether the source
difference is the only difference, contradictions, and (Day 7) reproduction and
control runs. Day 6 had no independent-check requirement.

**How recommendations are ranked.** `recommend.recommend_tests` sorts by
priority (mandatory, high, optional, excluded) and then by diagnostic value.
Priority comes from rules R1 to R5 (direct dependency, known defects, earlier
failures annotated to the module, no baseline). On the Day 7 fixture this
order is identical to plain dependency selection (F6, see
`INTELLIGENT_TEST_SELECTION_EVALUATION.md`).

**Do 24/24 and 7/7 have defined denominators and independent sets?** The
denominators are defined (24 test-by-campaign rows, 7 labelled failures in
`scenarios.py`), but I wrote the rules, the scenario and the labels together, so
the set is not independent (F3). Day 7 replaces it with a generator whose
holdout seeds were run once, after the engine froze
(`ROOT_CAUSE_VALIDATION_FRAMEWORK.md`). On that holdout the Day 6 engine's
root-cause recall is 0.53, not 1.0.

## F2: the 3,209 figure

Reproduced on `main` with the Day 6 command:

```
python -m pytest tests/ AGENT_C AGENT_D AGENT_E --ignore=tests/test_agents.py \
  --ignore=tests/test_llm_handler_narrow.py -q -p no:cacheprovider
3209 passed, 11 skipped, 8 xfailed, 13 warnings in 356.72s
```

The command leaves out `tests/test_agents.py`. Run alone it gives "1 failed,
499 passed, 1 skipped"; the failure (`test_ava_generate_suite_smoke`) is
environmental and fails on unmodified `main` here too. The figure is correct for
the command it states; the report should have said what the command excludes.

## F4: separate failure episodes

`rootcause._commit_contradictions` (Day 4) and `investigate._history_contradictions`
(Day 6) treat any earlier occurrence of the same failure signature at a commit
that does not include the suspect as evidence against it. When that occurrence
belonged to an earlier episode that ended with a clean pass, it says nothing
about this failure. On the development split this rule turned 24 of 48 correct
commit conclusions into abstentions.

Fix: `investigate._separated(runs, eid, cur)` is true when a strong, clean pass
with the same configuration, seed, tools and inputs as either run lies between
them. Such contradictions are not deleted; they move to `set_aside_evidence`
with the reason "separate failure episode: a pass at the same setup lies
between it and this failure", so the report still shows them.
`rootcause.py` is unchanged. Tests: `test_separated_failure_episodes` and the
holdout results.
