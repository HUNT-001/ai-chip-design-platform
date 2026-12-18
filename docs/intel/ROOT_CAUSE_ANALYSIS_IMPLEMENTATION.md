# Root-cause analysis

`ava_graph/intel/investigate.py` extends the Day 4 root-cause report
(`ava_graph/rootcause.py`, documented in `docs/graph/ROOT_CAUSE_ENGINE.md`).
The Day 4 report stays the source of hypotheses; Day 6 adds ids, evidence
tiers, the relationships each hypothesis was reached through, history-based
contradictions, missing evidence and a next investigation per hypothesis.

## Paths followed

```
Failure -FAILURE_OCCURS_IN_EXECUTION-> Execution -EXECUTION_RUNS_TEST-> Test
Execution -EXECUTION_AT_REVISION-> Revision -REVISION_OF_COMMIT-> Commit
Execution -EXECUTION_READS_EVIDENCE-> Evidence -EVIDENCE_COPY_OF_FILE-> SourceFile <-COMMIT_MODIFIES_FILE- Commit
Failure -FAILURE_AFFECTS_MODULE-> Module <-FILE_CONTAINS_MODULE- SourceFile      (inferred: design annotation)
Execution -EXECUTION_USES_CONFIGURATION / _TOOL / _SEED-> ...
Bug -BUG_ASSOCIATED_WITH_FAILURE-> Failure (same signature elsewhere)
```

plus the test's own history (`history.executions_of`), the clusters that hold
the failure (`clusters.related_failures`) and fail-to-pass steps for the same
signature (fixes, marked earlier or later than this failure).

## Hypothesis record

| Field | Meaning |
|---|---|
| `id` | `H1`, `H2`, ... in report order |
| `kind` | `configuration` (injected fault), `commit`, `environment`, `module`, `intermittency` |
| `suspected_cause` | one sentence |
| `supporting_evidence` | Day 4 criteria and facts |
| `contradicting_evidence` | Day 4 contradictions plus the history checks below |
| `relationships_traversed` | the edges, node by node, that reach the hypothesis |
| `commits`, `modules` | what it names |
| `tier`, `tier_rationale` | see below |
| `missing_evidence` | what would be needed to settle it |
| `recommended_investigation` | the next run that would settle it (not executed) |

## Contradictions added from history

* Commit: the same signature fails this test at a commit that does not include
  the suspected commit (any setup).
* Environment: the same signature already failed this test with the baseline's
  configuration, seed, tools and inputs, so the environment change is not
  needed to explain it.
* Both: the test also passed at the failing run's exact setup (intermittency).

One Day 4 rule was narrowed, and only for runs at a *later* commit: such a
run that includes the commit and passed contradicts the commit only if it read
the same source bytes as the failure. A pass after a later fix read different
bytes and says nothing against the commit that introduced the fault. A pass at
the failure's own commit still contradicts it whatever bytes it read, exactly
as in Day 4 (`test_a_contradicting_run_stops_the_commit_being_established`
still passes unchanged). (`rootcause._commit_contradictions`.)

## Tiers

`confirmed`, `strongly_supported`, `weak`, `insufficient_evidence`. The exact
rules are in the module docstring; in short:

* `insufficient_evidence` for every hypothesis when the failing record is not
  strong (contradictory, dirty, no commit, weak trust).
* `confirmed` when the comparison isolates one class of recorded difference
  (only sources, and this is the only commit that changed what the test read;
  or only the environment), nothing contradicts it, **and the failure was
  reproduced**. A fault recorded in the run's own configuration is confirmed
  only when, in addition, a control run without the fault passed at the same
  setup (Day 7; the label alone is the expected answer, not a check). Without
  those checks the ceiling is `strongly_supported`.
* `strongly_supported` when recorded or derived, uncontradicted and without a
  rival, but not isolated (for example the comparison is `confounded`).
* `weak` for inferred links, contradicted or tied hypotheses, and for
  intermittency, which names no cause. Contradictions from an earlier failure
  episode, one separated from this failure by a clean pass at the same setup,
  are listed under `set_aside_evidence` and do not count (Day 7). A commit or environment hypothesis is
  also capped at `weak` when the passing baseline is not strong and clean
  (weak trust, dirty tree or no commit); the report's `baseline_gate` says why.

The conclusion names a hypothesis only when one is alone at `confirmed` or
`strongly_supported`. It always carries `is_verified_fact: false`: a tier
grades evidence in the graph; it is not a probability and not a proof of
mechanism.

## Results

On the labelled fixture all seven labelled failures get the labelled tier,
kind and commit (`DAY_6_VALIDATION_REPORT.md`). On the real Day 4 Ibex sample,
the injected fault recorded in each run's configuration comes out
`strongly_supported` (it was `confirmed` on Day 6; see
`docs/day7/DAY_7_DAY_6_AUDIT.md` F1) and the instruction-to-module annotation
comes out `weak`; that
sample has no passing baseline, so no commit hypothesis is formed there.

## Use

```
python -m ava_graph query --graph g.json investigate_failure --args '{"execution_id": "<run>", "index": 0}'
```
