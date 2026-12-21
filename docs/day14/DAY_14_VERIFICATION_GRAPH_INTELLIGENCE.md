# Day 14 verification graph

I extended the existing schema (`ava_graph/schema.py`, "Day 14"); `docs/graph/VERIFICATION_GRAPH_SCHEMA.md` is regenerated from it. Stage records go in through the same `ingest_record` as every other execution, then `ava_graph/vcampaign/graphx.py:ingest_campaign` adds:

Nodes: `Objective`, `Result`, `Conflict`, `CampaignAssessment`.

| Asked for | Edge here |
|---|---|
| CAMPAIGN_CONTAINS_EXECUTION | existing `EXECUTION_IN_CAMPAIGN` |
| CAMPAIGN_TARGETS_DESIGN_REVISION | `CAMPAIGN_TARGETS_REVISION` |
| EXECUTION_USES_TOOL, EXECUTION_RUNS_TEST | existing |
| EXECUTION_VALIDATES_PROPERTY | a `Result` of kind `formal` (item `assertions`, failed assertions in its properties) |
| EXECUTION_PRODUCES_ARTIFACT | existing `EXECUTION_PRODUCES_EVIDENCE` |
| EXECUTION_HAS_RESULT | `EXECUTION_HAS_RESULT` |
| RESULT_CORRELATES_WITH_RESULT | `RESULT_CORRELATES_WITH_RESULT` (derived or inferred, no score) |
| RESULT_CONTRADICTS_RESULT | `RESULT_CONTRADICTS_RESULT` |
| RESULT_SUPPORTS_ASSESSMENT | `RESULT_SUPPORTS_ASSESSMENT` |
| RESULT_AFFECTS_MODULE | `RESULT_AFFECTS_MODULE` (inferred: no finer than the design's top) |
| CAMPAIGN_HAS_ASSESSMENT | `CAMPAIGN_HAS_ASSESSMENT` |
| EVIDENCE_VALIDATES_EXECUTION | existing `ASSESSMENT_OF_EXECUTION` + `EVIDENCE_SUPPORTS_ASSESSMENT` |
| (new) | `CAMPAIGN_HAS_OBJECTIVE`, `RESULT_ADDRESSES_OBJECTIVE`, `CONFLICT_INVOLVES_RESULT`, `CONFLICT_IN_CAMPAIGN`, `EXECUTION_DEPENDS_ON_EXECUTION` |

## Queries (`graphx.py`, API `vcampaign_query`, CLI `query`)

| # | Question | Function | Checked on the real campaigns |
|---|---|---|---|
| 1 | Which tools reached a verdict on this revision? | `tools_for_revision(commit)` | cocotb-config, iverilog, verilator, yosys, z3 (`raw/queries/tools_for_revision.json`) |
| 2, 3 | Objectives met / not met | `objectives(campaign)` | clean: 2 met; buggy: 2 violated |
| 4, 5 | Recurring failing modules, signatures across stages | `recurring_failures()` | `alu` (2 results); signature in `cc-test` and `fv-prove` |
| 6 | Disagreements | `disagreements(campaign)` | buggy: `SIM_PASS_FORMAL_CEX`, `TESTBENCH_DISAGREEMENT` |
| 7 | Weak or incomplete evidence | `weak_evidence(campaign)` | buggy: the two FAILED executions; clean: none |
| 8 | Which change may have introduced a regression | `regression_candidates()` | clean -> buggy pairs, inferred, with what differs |
| 9, 10 | What supports the assessment, traced to records, files and revision | `assessment_support(campaign)` | `traceable: true` for both |

Query outputs from the two real campaigns are in `raw/queries/`. Expected answers are asserted in `tests/test_day14_vcampaign.py` (fixture and real runs). I did not compare these against SQL: the Day 4 SQL baseline has no campaign tables, and adding one only to compare would be a second implementation, not a check. Graph connectivity is not correctness: `assessment_support` only says the chain to records and files exists; the per-execution trust says whether those files still match.
