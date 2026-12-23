# Verification graph schema

The graph is a typed property graph. Code: `ava_graph/schema.py` (the tables
below are generated from it with `python -m ava_graph schema --markdown`, so
this page and the code cannot disagree). Schema tests:
`tests/test_graph_schema_store.py`.

## Rules every node and edge follows

- **Stable ids.** A node's id is its kind plus the first 20 hex characters of
  the sha256 of its natural key, so the same fact ingested twice lands on the
  same node (`Commit:<hash of sha>`, `Failure:<hash of execution and index>`).
  An edge's id is a hash of its kind and its two ends, so it cannot be
  duplicated either.
- **Fixed direction.** Each edge kind goes from one node kind to one other.
  `COMMIT_MODIFIES_FILE` always goes Commit → SourceFile; the store refuses the
  reverse.
- **Strength.** `recorded` (read from a source record: a git commit, a sealed
  execution record, a bug report, a parsed RTL file), `derived` (computed
  deterministically from recorded facts: a signature, an ancestry, an
  assessment) or `inferred` (a heuristic or an annotation). An edge kind
  fixes the strongest strength it may have; `FAILURE_AFFECTS_MODULE` can only
  ever be inferred. `MODULE_DEPENDS_ON_MODULE` is recorded when the instance
  resolves to one module and inferred when several modules share the name.
  When two sources give the same edge, the edge keeps both provenances and
  the stronger strength.
- **Provenance.** Every edge carries one or more `<kind>:<identifier>` strings
  matching `^(record|git|file|annotation|report|derived|import):\S{1,400}$`,
  for example `record:<execution_id>@<record_digest>`, `git:<sha>`,
  `file:<path>@<sha256>`, `annotation:ibex-implemented-in@1`. An edge without
  one is refused.
- **Plain data.** Properties are strings, numbers, booleans, null and lists or
  maps of those, size-capped. Anything else is refused.
- **A path is as strong as its weakest edge.** Queries report the strength of
  every step they took.

## How the brief's relationships map

| Brief | Edge kind here | Strength |
|---|---|---|
| COMMIT_MODIFIES_FILE | `COMMIT_MODIFIES_FILE` | recorded (git) |
| FILE_CONTAINS_MODULE | `FILE_CONTAINS_MODULE` | recorded (parsed HDL) |
| MODULE_DEPENDS_ON_MODULE | `MODULE_DEPENDS_ON_MODULE` | recorded, or inferred when ambiguous |
| CAMPAIGN_CONTAINS_TEST | `CAMPAIGN_CONTAINS_TEST` | recorded (record) |
| EXECUTION_RUNS_TEST | `EXECUTION_RUNS_TEST` | recorded |
| EXECUTION_USES_CONFIGURATION | `EXECUTION_USES_CONFIGURATION` | recorded |
| EXECUTION_PRODUCES_EVIDENCE | `EXECUTION_PRODUCES_EVIDENCE` (outputs) and `EXECUTION_READS_EVIDENCE` (inputs, sources, configs) | recorded |
| FAILURE_OCCURS_IN_EXECUTION | `FAILURE_OCCURS_IN_EXECUTION` | recorded (bug report in a sealed record) |
| COMMIT_PRECEDES_FAILURE | `COMMIT_PRECEDES_FAILURE`: the commit the failing run ran at | recorded |
| FAILURE_AFFECTS_MODULE | `FAILURE_AFFECTS_MODULE` | inferred only (design annotation) |
| EVIDENCE_SUPPORTS_ASSESSMENT | `EVIDENCE_SUPPORTS_ASSESSMENT` | derived (Day 3 assessment) |
| BUG_ASSOCIATED_WITH_FAILURE | `BUG_ASSOCIATED_WITH_FAILURE`: Bug = Forge signature | derived |

`COMMIT_PRECEDES_FAILURE` means only "this failure was observed at this
commit". Earlier commits are reached through `COMMIT_CHILD_OF`. No edge says a
commit caused a failure; that is a question the root-cause engine answers with
its evidence shown.

## What the schema leaves out on purpose

- No edge from a failure to a source line. The comparator reports a PC and an
  instruction, not RTL, so a line-level link would be invented.
- No author e-mail addresses (git author names only).
- No probability or score on any edge.

Schema `ava-graph/1.0`. Strengths: `recorded`, `derived`, `inferred`.

## Node kinds

| Kind | Natural key | Meaning |
|---|---|---|
| `Repository` | url | A source repository, by its URL with credentials stripped. |
| `Commit` | sha | A git commit, by full SHA-1. |
| `SourceFile` | repo, path | A file path inside a repository. |
| `Module` | repo, path, name | An HDL module as defined in one file.  Two files that define the same name (a design and its mutant) are two modules. |
| `Revision` | repo, commit, dirty | The source state an execution ran against: a commit, and whether the tree was dirty (true, false or unknown). |
| `Campaign` | id | A verification campaign, from a record's campaign_id. |
| `Test` | id | A test, from a record's test.id. |
| `Configuration` | sha256 | A test configuration, by the canonical hash of its config. |
| `Seed` | value | A random seed. |
| `ToolVersion` | name, version | A tool at one version, as the record captured it. |
| `Execution` | id | One execution, from an ava-evidence/1.x record. |
| `Evidence` | sha256 | A file the record hashed.  Content-addressed: the same bytes in two runs are one evidence node. |
| `Assessment` | execution, record_digest | The Day 3 trust assessment of one sealed record. |
| `Failure` | execution, index | One mismatch an execution reported, by its position in the bug report. |
| `Exception` | execution, kind | An execution that could not run to a verdict (engine error, timeout, an exit status outside the tool's contract). |
| `Bug` | signature | A bug identity: sha256("type|field|mnemonic")[:12], the formula Forge and ava-relate-graph use, so the id matches the Jira issue's ava-sig label. |
| `KnownDefect` | id | A defect whose location is recorded, such as an injected RTL bug patch. |
| `Coverage` | execution, metric | A coverage figure one execution reported. |
| `Objective` | campaign, id | A verification objective a campaign was planned to settle, from its spec. |
| `Result` | id | One normalized result of one execution (a build, a testbench verdict, a cocotb testcase, a formal check), with its classification and strength. |
| `Conflict` | id | An unresolved disagreement between results, or between a tool and its evidence. |
| `CampaignAssessment` | campaign, digest | The campaign-level assessment (ava_graph.vcampaign.assess), by its content digest. |

## Edge kinds

| Kind | From | To | Strength | Meaning |
|---|---|---|---|---|
| `COMMIT_CHILD_OF` | Commit | Commit | recorded | The source commit lists the destination as a parent. |
| `COMMIT_IN_REPOSITORY` | Commit | Repository | recorded | The commit was read from this repository. |
| `COMMIT_MODIFIES_FILE` | Commit | SourceFile | recorded | git reports the file added, modified, deleted or renamed by the commit relative to its first parent. |
| `FILE_IN_REPOSITORY` | SourceFile | Repository | recorded | The file path belongs to this repository. |
| `FILE_CONTAINS_MODULE` | SourceFile | Module | recorded | The file's text declares the module (parsed at the revision in the provenance). |
| `MODULE_DEPENDS_ON_MODULE` | Module | Module | inferred | The source module instantiates a module with the destination's name.  Recorded when exactly one definition of that name is in scope; inferred when the name had several definitions and this is one of them. |
| `REVISION_OF_COMMIT` | Revision | Commit | recorded | The revision is this commit (plus the recorded dirty state). |
| `CAMPAIGN_CONTAINS_TEST` | Campaign | Test | recorded | An execution record with this campaign_id ran this test. |
| `EXECUTION_RUNS_TEST` | Execution | Test | recorded | The record names this test. |
| `EXECUTION_IN_CAMPAIGN` | Execution | Campaign | recorded | The record names this campaign. |
| `EXECUTION_USES_CONFIGURATION` | Execution | Configuration | recorded | The record's test.config_sha256. |
| `EXECUTION_USES_SEED` | Execution | Seed | recorded | The record's seed. |
| `EXECUTION_USES_TOOL` | Execution | ToolVersion | recorded | The record's tools[]. |
| `EXECUTION_AT_REVISION` | Execution | Revision | recorded | The record's source block. |
| `EXECUTION_READS_EVIDENCE` | Execution | Evidence | recorded | An input or source artifact of the record. |
| `EXECUTION_PRODUCES_EVIDENCE` | Execution | Evidence | recorded | An output or log artifact of the record. |
| `EVIDENCE_COPY_OF_FILE` | Evidence | SourceFile | derived | The artifact's bytes hash to the same sha256 as this file's git blob at the executing revision's commit: the run read that file as it was in git. |
| `EXECUTION_CITES_EXECUTION` | Execution | Execution | recorded | A report record's evidence_refs[] cites the destination record. |
| `EXECUTION_REPRODUCES_EXECUTION` | Execution | Execution | recorded | The record is a reproduction attempt of the destination (reproduction.of). |
| `ASSESSMENT_OF_EXECUTION` | Assessment | Execution | derived | ava_evidence.trust.assess() of the sealed record. |
| `EVIDENCE_SUPPORTS_ASSESSMENT` | Evidence | Assessment | derived | The assessment rests on this artifact (it is one the assessment listed). |
| `FAILURE_OCCURS_IN_EXECUTION` | Failure | Execution | recorded | The mismatch is listed in a bug report the execution produced, and that report's sha256 matches the record. |
| `FAILURE_REPORTED_IN_EVIDENCE` | Failure | Evidence | recorded | The bug report file the mismatch was read from. |
| `EXCEPTION_OCCURS_IN_EXECUTION` | Exception | Execution | recorded | The record's execution block shows no verdict (error, timeout, unknown exit). |
| `COMMIT_PRECEDES_FAILURE` | Commit | Failure | recorded | The failing execution ran at this commit: the head of the source state the failure was observed on.  It says when, not why. |
| `BUG_ASSOCIATED_WITH_FAILURE` | Bug | Failure | derived | The failure's signature, computed from its mismatch type, field and instruction mnemonic, is this bug's signature. |
| `FAILURE_AFFECTS_MODULE` | Failure | Module | inferred | An annotation maps the failing instruction to the module that implements it.  An annotation is a reading of the design, not a trace. |
| `KNOWN_DEFECT_IN_FILE` | KnownDefect | SourceFile | recorded | The defect's patch edits this file. |
| `KNOWN_DEFECT_TARGETS_TEST` | KnownDefect | Test | recorded | The defect table names this test as one meant to expose it. |
| `EXECUTION_REPORTS_COVERAGE` | Execution | Coverage | recorded | The execution's own output reported the coverage figure. |
| `CAMPAIGN_TARGETS_REVISION` | Campaign | Revision | recorded | A stage record of the campaign ran against this source state. |
| `CAMPAIGN_HAS_OBJECTIVE` | Campaign | Objective | recorded | The campaign's spec lists the objective. |
| `EXECUTION_DEPENDS_ON_EXECUTION` | Execution | Execution | recorded | The record's lineage names the destination as the prerequisite whose output it used. |
| `EXECUTION_HAS_RESULT` | Execution | Result | derived | The result was read from this execution's own output files (hash-checked). |
| `RESULT_ADDRESSES_OBJECTIVE` | Result | Objective | recorded | The spec says the result's stage addresses the objective. |
| `RESULT_CORRELATES_WITH_RESULT` | Result | Result | inferred | A correlation rule links the two results: derived when computed exactly (agreement on one check), inferred when heuristic (a shared failing input, a regression candidate). |
| `RESULT_CONTRADICTS_RESULT` | Result | Result | derived | The source PASSes and the destination FAILs the same check on the same design. |
| `CONFLICT_INVOLVES_RESULT` | Conflict | Result | derived | The result is one side of the conflict. |
| `CONFLICT_IN_CAMPAIGN` | Conflict | Campaign | derived | The conflict was found when the campaign was analysed. |
| `RESULT_SUPPORTS_ASSESSMENT` | Result | CampaignAssessment | derived | The campaign assessment counted this result toward an objective. |
| `CAMPAIGN_HAS_ASSESSMENT` | Campaign | CampaignAssessment | derived | The assessment of the campaign's analysed results. |
| `RESULT_AFFECTS_MODULE` | Result | Module | inferred | A failing result of a check on a design whose top module is the destination.  It locates the failure no finer than the design under test. |
| `RESULT_HAS_COUNTEREXAMPLE` | Result | Evidence | derived | A failing formal result and the counterexample trace its own execution wrote (hash-checked). |
