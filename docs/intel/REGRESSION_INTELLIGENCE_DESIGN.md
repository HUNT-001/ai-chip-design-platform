# Regression intelligence

`ava_graph/intel/history.py` compares executions over time and says, for every
test, what happened and why, using only what the sealed records and git hold.
It reads the Day 4 graph; it adds no node or edge kinds.

## What it compares

For each execution it collects one set of facts (`history.facts`):

| Fact | Source in the graph |
|---|---|
| outcome, exit status, trust, trust rule, not observed | Execution and Assessment props (recorded, Day 3 trust) |
| test, campaign | `EXECUTION_RUNS_TEST`, `EXECUTION_IN_CAMPAIGN` |
| commit, dirty | `EXECUTION_AT_REVISION` -> Revision -> `REVISION_OF_COMMIT` |
| configuration (sha), seed | `EXECUTION_USES_CONFIGURATION`, `EXECUTION_USES_SEED` |
| tool versions | `EXECUTION_USES_TOOL` |
| inputs, sources: path -> sha256 | `EXECUTION_READS_EVIDENCE` (role input / source) |
| failure signatures | `FAILURE_OCCURS_IN_EXECUTION` (Forge's signature formula) |
| reproductions | `EXECUTION_REPRODUCES_EXECUTION` |

A *setup* is the digest of commit, dirty flag, configuration, seed, tools,
inputs and source bytes. Two executions with the same setup ran the same
recorded thing.

## Statuses

`compare_campaigns(base, new)` and `compare_revisions(base_commit, new_commit)`
give each test one status:

| Status | Rule |
|---|---|
| `stable_pass` | passed in both; caveat if a passing record is weak or dirty |
| `still_failing` | failed in both with the same signatures (`repeated_signatures`) |
| `behaviour_changed` | failed in both, signatures differ; lists gone/new/kept and the recorded differences |
| `new_failure` | passed before, fails now; classified (below) |
| `fixed` | failed before, passes now; caveat if the earlier failure's record or the passing record is weak or dirty |
| `intermittent` | the test passed and failed at one identical setup, anywhere in its history |
| `added` / `removed` | ran on one side only |
| `not_comparable` | one side has no verdict (incomplete); the recorded differences are listed |

`compare_executions(a, b)` applies the same rules to two runs of one test.
`regression_events()` walks every test's own history and classifies every
pass-to-fail step. `repeated_failures()` lists signatures seen in two or more
campaigns; `failures_by_revision()` groups failures by the commit they ran at.

## Genuine regression or something else

`classify_failure(baseline, failing)` gives one class, checked in this order:

1. `contradictory_evidence`: the failing record's trust is CONTRADICTORY, or a
   reproduction has another outcome. Nothing else is concluded.
2. `insufficient_provenance`: either run has no commit, a dirty or unknown
   tree, or trust outside VERIFIED / SUPPORTED / FAILED.
3. `intermittent`: the test also passed at the failing run's exact setup.
4. `source_change`: the source bytes read differ and nothing else recorded does.
   This is the only class called a regression.
5. `environment_or_configuration`: configuration, seed, tools or inputs differ
   and the source bytes read are identical.
6. `confounded`: both differ; the change is not pinned on either.
7. `unexplained`: nothing recorded differs (except perhaps a commit whose
   changes the run did not read).

A commit is never named as a cause because it came before a failure. For a
`source_change`, the commits listed are those between the baseline and the
failing commit that modified a file the test read (Day 4 criterion C1/C2),
taken from `investigate_regression`. A commit that changed only files the run
did not read (the fixture's README-only commit `c3`) is never listed.

## What this does not do

* It does not see influences the record does not capture. The fixture models
  one: a file the simulator reads but the record does not declare. The engine
  sees it only as intermittency at an identical setup, which is the honest
  answer.
* `intermittent` needs two runs at one setup. A test run once per setup cannot
  be called flaky; its pass-to-fail step is classified by the other rules.
* Ordering is by `started_at`, then execution id. Runs with no timestamp sort
  first.

## Relation to the signature-level analytics elsewhere

A separate Cypher project computes clusters, regressions (a signature only in
the latest run), fixes and intermittency at the level of signatures and run
dates. This module works at the level of tests and recorded setups, uses the
same signature formula, and separates fix-then-return from intermittency
(which a run-date gap cannot). The two are complementary, not duplicates.

## API

Reader operations: `compare_campaigns`, `compare_revisions`,
`compare_executions`, `regression_events`. See
`docs/graph/GRAPH_INTELLIGENCE_API.md` for the transport, roles and limits.
