# EDA tool graph integration

Existing kinds reused; one edge added.

| Brief entity | Graph kind |
|---|---|
| Tool, tool version | ToolVersion |
| Build, test execution | Execution (build or simulation stage) |
| Project, configuration | Campaign, Configuration (spec stage config) |
| Testbench, test | Test (stage id, and one Result per cocotb test) |
| Assertion | not a node yet (named by source line in the result) |
| Artifact | Evidence (by SHA-256) |
| Failure | Result with classification FAIL |
| Counterexample | Evidence, linked by the new `RESULT_HAS_COUNTEREXAMPLE` (derived) |
| Coverage result | Coverage (no EDA adapter produces it yet) |
| RTL module, source revision | Module, Revision, Commit |

Day 13 also writes `lifecycle`, `error_class`, `eda_result`, `adapter`, `observed` on each Execution (derived from the normalized result).

| Brief relationship | Edge |
|---|---|
| EXECUTION_USES_TOOL | EXECUTION_USES_TOOL (recorded) |
| EXECUTION_USES_CONFIGURATION | EXECUTION_USES_CONFIGURATION (recorded) |
| BUILD_PRODUCES_ARTIFACT | EXECUTION_PRODUCES_EVIDENCE (recorded) |
| TEST_EXECUTES_IN_CAMPAIGN | EXECUTION_IN_CAMPAIGN, EXECUTION_RUNS_TEST (recorded) |
| EXECUTION_PRODUCES_RESULT | EXECUTION_HAS_RESULT (derived) |
| FAILURE_HAS_COUNTEREXAMPLE | RESULT_HAS_COUNTEREXAMPLE (derived, new) |
| ASSERTION_BELONGS_TO_MODULE | not added (no Assertion node) |
| EVIDENCE_SUPPORTS_ASSESSMENT | EVIDENCE_SUPPORTS_ASSESSMENT, RESULT_SUPPORTS_ASSESSMENT |

Traces (`python -m ava_graph.eda trace`): `--execution` gives ToolVersion → Execution → Result → Evidence → Assessment; `--result` gives Result → Execution → Test, Module (inferred) → Revision → Commit, plus the counterexample. Every hop carries its strength, so the inferred module link is visible as inferred. Raw outputs: `raw/demo/A7_trace.json`, `B6_trace_failure.json`.
