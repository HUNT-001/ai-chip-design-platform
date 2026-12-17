# Day 6 execution report

Branch `feat/regression-intelligence`, from `main` at `bd2f0428`. Local only.

## What was built

A deterministic engineering-intelligence layer on the Day 4 evidence graph,
in a new package `ava_graph/intel/`. It reads the graph; it adds no node or
edge kinds and runs no test.

| Capability | Module | Report |
|---|---|---|
| Compare two executions, two campaigns, two revisions; find regression events; classify each change | `history.py` | REGRESSION_INTELLIGENCE_DESIGN.md |
| Root-cause hypotheses with supporting and contradicting evidence, relationships walked, missing evidence, next step, and a tier | `investigate.py` | ROOT_CAUSE_ANALYSIS_IMPLEMENTATION.md |
| Failure clustering at five fixed levels, scored pairwise | `clusters.py` | FAILURE_CLUSTERING_DESIGN.md |
| RTL change impact, direct versus inferred, each with its dependency path and rule | `impact.py` | RTL_IMPACT_ANALYSIS.md |
| Test recommendations: mandatory / high / optional, history, diagnostic value, repeats; never executed | `recommend.py` | INTELLIGENT_TEST_RECOMMENDATIONS.md |
| Explanations keyed by Forge's run id and signature; every item labelled recorded / derived / inferred / hypothesis | `explain.py` | ENGINEERING_EXPLANATION_SPEC.md |
| Labelled synthetic scenario | `scenarios.py` | DAY_6_VALIDATION_REPORT.md |
| Scoring and latency | `evaluate.py` | DAY_6_VALIDATION_REPORT.md |
| Demo generator | `demos.py` | `demo/README.md` |

A commit is never named as a cause because it came before a failure. It is
named only when the recorded difference between a baseline and the failing run
is the source bytes, and that commit changed those files; a later pass on the
same bytes, or the same failure where the commit is absent, counts against it.

## Files

Created:
- `ava_graph/intel/`: `__init__.py`, `history.py`, `investigate.py`,
  `clusters.py`, `impact.py`, `recommend.py`, `explain.py`, `scenarios.py`,
  `evaluate.py`, `demos.py` (about 2,060 lines)
- `tests/test_intel.py` (45 tests)
- `docs/intel/`: the ten reports, `demo/` (13 outputs, the commit map and a
  README), `raw/` (evaluation results and test logs)

Modified (169 lines added, 7 removed, nothing deleted):
- `ava_graph/api.py`: ten reader operations (`compare_campaigns`,
  `compare_revisions`, `compare_executions`, `regression_events`,
  `cluster_failures`, `investigate_failure`, `change_impact`,
  `recommend_tests`, `explain_execution`, `explain_signature`), each with a
  fixed argument schema, pagination and the same limits and audit as Day 4
- `ava_graph/__main__.py`: `explain` and `scenario` commands; the generic
  `query` command exposes every new operation
- `ava_graph/rootcause.py`: a pass at a *later* commit counts against a
  commit only if it read the same source bytes (a fix otherwise looks like
  evidence of innocence). A pass at the same commit still counts, as before.
- `ava_graph/ingest/design.py`: `annotate_failures` takes the repository,
  design table and provenance as keyword arguments, so a non-Ibex design can be
  annotated; the defaults keep the Ibex behaviour
- `CHANGELOG.md`: one Unreleased entry

AVA and the evidence record format are unchanged. Forge's contract is
unchanged and re-tested live.

## The three demos

All three run on both the synthetic scenario and the real Ibex sample.
Regenerate with `python -m ava_graph.intel.demos --out docs/intel/demo --sample sample_graph.json` (about 4 s).

### 1. Detect a regression between two executions

Synthetic: `t-add` passed in `fx-n1-t-add-1` at commit c1 and failed in
`fx-n2-t-add-1` at c2. The only recorded difference is the bytes of
`rtl/alu.sv`, so the change is classified `source_change`. Across campaigns
n1 to n2, `regression_events` finds six events and classifies each
differently: two `source_change` (alu), one `environment_or_configuration`
(`t-csr`, simulator 1.0 to 2.0 at a docs-only commit, which is never named),
one `insufficient_provenance` (`t-lsu`, dirty tree), one `intermittent`
(`t-mul`) and one `contradictory_evidence` (`t-shift`).

Real: the sample has no passing run, so there is no real regression event.
Comparing revisions `92a3775` and `a67861e` instead finds three tests whose
behaviour changed: the three `store_dropped_declared` trace mutants gain a
second signature. The recorded difference is the comparator source
`AGENT_D/compare_commitlogs.py`, changed by #159 in `a67861e`. That is a
change in how the comparator reports a dropped store, not a design change.

### 2. Trace a failure to RTL and evidence

Synthetic: for `t-add` at c2 the investigation confirms commit c2: the
baseline is the pass at c1, the only recorded difference is the bytes of
`rtl/alu.sv`, c2 changed that file (criterion C1) and the failure is annotated
to the ALU (C3), and nothing contradicts it. The pass at c4 read the fixed
bytes, so it is shown as a later fix, not as evidence against c2. The ALU
module hypothesis on its own stays weak because it rests on the instruction
annotation. For `t-csr` at n3 it confirms the environment change
and names no commit. Each explanation lists what failed, what changed, what
could be related, the hypotheses with evidence for and against, and the next
tests, with the kind of each statement.

Real: for a `store_dropped_declared` failure at `a67861e`, the leading
hypothesis is the injected trace fault recorded in the configuration
(confirmed); `ibex_load_store_unit`, reached through the design annotation, is
weak. The conclusion carries `is_verified_fact: false`.

### 3. Analyze an RTL change and recommend tests

Synthetic: for commit c2, the four tests that recorded reading
`rtl/alu.sv` (`t-add`, `t-addi`, `t-sub`, `t-top`) are mandatory by rule R1.
`t-csr`, `t-lsu`, `t-mul` and `t-shift` are excluded, each with the reason
(no recorded read of a changed or instantiating file, no known defect, no
failure annotated to a changed module; `t-csr` is also failing already for a
reason the change does not touch). For a change to `rtl/mul.sv`, the
intermittent `t-mul` is mandatory with 5 repeats, because one run of a flaky
test settles nothing.

Real: a change to `rtl/ibex_load_store_unit.sv` gives one mandatory test
(`ibex-rtl:loadstore`, by two recorded known defects in that file; it has
never been run), 22 high (trace mutants whose failures are annotated to the
module), 8 optional (no path, but no usable baseline) and 54 excluded.
Nothing is executed; the output says so.

## Commands

```
python -m pytest tests/test_intel.py -q                     # 45 tests, about 3 s
python -m ava_graph scenario --out scenario.json            # build the labelled synthetic graph
python -m ava_graph query --graph scenario.json regression_events --args '{}'
python -m ava_graph explain --graph scenario.json --execution fx-n2-t-add-1
python -m ava_graph query --graph sample_graph.json change_impact --args '{"files": ["rtl/ibex_load_store_unit.sv"]}'
python -m ava_graph query --graph sample_graph.json recommend_tests --args '{"files": ["rtl/ibex_load_store_unit.sv"]}'
python -m ava_graph.intel.evaluate --out results.json --sample sample_graph.json --sizes 1000 5000 20000
python -m ava_graph.intel.demos --out docs/intel/demo --sample sample_graph.json
```

On your laptop (Windows): the same commands work from the repo root with
`python` on PATH. Windows PowerShell 5.1 strips the inner quotes of a JSON
argument, so either escape them (`--args '{\"files\": [\"rtl/ibex_load_store_unit.sv\"]}'`)
or put the JSON in a file and pass `--args @args.json`, which works in every
shell. Expected times on an
i9 13th gen: the tests take a few seconds, the evaluation under a minute.

## Implemented, tested, blocked, left for Day 7

| | |
|---|---|
| Implemented and tested here | all six capabilities, the API and CLI, 45 new tests, the full suite, the live Forge contract |
| Implemented, not validated on real data | regression detection and root-cause tiers on real regressions (no passing real runs exist); clustering accuracy on real failures (no real labels) |
| Blocked | direct RTL impact on Ibex (runs do not record the RTL they compile); any simulator run (no Verilator or Spike here) |
| Not started, by decision | the Forge panel (after the Codegeist submission) |
| Day 7 | DAY_7_IMPLEMENTATION_BACKLOG.md |
