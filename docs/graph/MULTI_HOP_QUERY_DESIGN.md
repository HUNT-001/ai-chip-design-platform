# Multi-hop query design

Code: `ava_graph/queries.py`. Tests: `tests/test_graph_queries.py`. Every
query is a plain function over the graph, deterministic (sorted traversal, no
randomness, no clock), and returns JSON-ready data in three parts:

- **confirmed**: reached only through recorded or derived edges
- **inferred**: anything that needed at least one inferred edge, with the edge
- **missing**: what the graph cannot answer, and why

plus `authority`, the weakest Day 3 trust among the executions the answer
rests on (see "Trust is carried, not raised" below), and a `note` that states
what the answer does not prove. Each step of a path is reported as
`{edge, from, to, strength, provenance}`.

## The queries

| | Function | Question | Main hops |
|---|---|---|---|
| Q0 | `failures_for` | failures with this signature, or of this test | Bug → Failure → Execution |
| Q1 | `trace_failure_to_rtl` | which RTL could this failure involve? | Failure → Execution → Revision → Commit → SourceFile → Module; Failure → Module (inferred) |
| Q2 | `investigate_regression` | what changed between the last good run and this failure? | Failure → Execution → Test ← Execution(baseline); Commit ancestry; Commit → SourceFile ← Evidence ← Execution |
| Q3 | `correlate_failures` | what do these failures share? | Failure ← Bug; Failure → Module → (instantiated by)* Module; Execution → Commit |
| Q4 | `rootcause.report` | which explanations does the evidence support or contradict? | all of the above, see ROOT_CAUSE_ENGINE.md |
| Q5 | `module_impact`, `commit_impact` | what depends on this module; what did this commit touch? | Module ← (instantiated by)* Module; Commit → SourceFile → Module ← Failure; Commit → SourceFile ← Evidence ← Execution → Test |
| | `evidence_trace` | what does this execution's assessment rest on, and who shares its evidence? | Execution → Evidence → Assessment; Evidence ← other Executions |

### Q1 failure to RTL

Confirmed: the execution, its revision (and whether the tree was dirty), the
files and modules the head commit changed, the source files the run read
(each tied to git by hash), the bug report it came from, the assessment and
the bug signature with how often it was seen. If the configuration records
an injected fault, `confirmed.origin` says so in plain words.

Inferred: the modules a design annotation links the failure's instruction
to. In the sample, `mul`, `div` and similar go to the Ibex multiplier and
divider, ALU instructions to `ibex_alu`, loads and stores to the load-store
unit. These are where such an instruction executes, not where a bug is.

The note says the head commit's files co-occur with the failure and are not
evidence that they caused it.

### Q2 regression

1. Find the failing execution's test, then the nearest earlier execution of
   the same test whose outcome is in `baseline_outcomes` (default `pass`) at a
   commit that is a strict ancestor of the failing commit. Nearest means
   fewest first-parent and merge hops, by breadth-first search over
   `COMMIT_CHILD_OF`.
2. Compare the two executions: configuration, input hashes, tool versions, and
   the hashes of the source files each one read.
3. Walk the commits between them (in the failing commit's history but not the
   baseline's). A commit is a candidate if it meets:
   - **C1** it changes a source file the test read and whose content differs
     between the two runs (derived)
   - **C2** it changes a source file the failing run read (derived)
   - **C3** it changes RTL of a module the failure is annotated to (inferred)
4. Rank by best criterion, then by distance from the failure. No score.

If configuration, inputs and tools are identical, the answer says the recorded
difference between the runs is the source revision. If they differ, it lists
the differences as environment changes, which are hypotheses in their own
right.

No baseline is an answer (`status: no_baseline`) with the executions it looked
at and why each was not usable.

### Q3 correlation

Groups the given failures by shared bug signature (derived: same symptom), by
shared commit (recorded: same time) and by shared annotated module (inferred:
same place), then lists the smallest modules that contain every failure's
annotated module, and the source files every run read. The note says none of
these groupings shows that one failure causes another.

### Q5 impact

`module_impact` walks up the instantiation graph (modules that instantiate
this one, to `depth`), lists known planted defects in the module, failures
annotated to it or its children, and the tests behind them. Because the
module name `ibex_alu` exists in 16 files, a name that matches several
modules is refused with the list of `repo:path` choices; `repo` and `path`
narrow it.

`commit_impact` lists the files and modules a commit changed, the modules that
instantiate them, failures annotated to those modules, and the tests whose
runs read a file the commit changed.

## Limits and safety

- Every query takes a `Budget` (`max_nodes` 20,000, `max_depth` 8,
  `max_results` 200 by default). Passing `max_nodes` raises `QueryLimit`;
  passing `max_results` truncates a list and says so in `truncated`. There is
  no free-form query language, so there is nothing to inject.
- Unknown subjects raise `QueryError`; the service turns them into
  `not_found`.

## Trust is carried, not raised

An answer's `authority` is the weakest trust of the executions it rests on,
ordered VERIFIED > SUPPORTED = FAILED > INCOMPLETE > UNVERIFIED >
CONTRADICTORY > INVALID. FAILED ranks with SUPPORTED because a failure seen in
an intact record is as well backed as a pass seen in one. A regression answer
built on an INCOMPLETE baseline is INCOMPLETE, however clear the commit
evidence looks. A graph answer never has more authority than its weakest
source record.

## Checked against real history

On the sample campaign (`docs/graph/sample/`):

- For `ibex-mut:muldiv:x0_nonzero_not_first`, failing at da660a4f, with baseline
  `pass, incomplete`: baseline at a67861e0, 7 commits between, configuration,
  inputs and tools identical, one source changed
  (`AGENT_D/compare_commitlogs.py`). The top candidate is da660a4f, the #196
  merge that made a non-first x0 write a finding. That is what happened.
- For `ibex-mut:arith_branch:extra_write`, failing at a67861e0: the top candidate is
  a67861e0 (#159). With baseline `pass` only: `no_baseline`, because no test
  in this campaign ever passes.
- Both answers carry INCOMPLETE authority, because the baseline runs are
  incomplete (the Ibex text trace has no CSR, privilege or trap fields).
