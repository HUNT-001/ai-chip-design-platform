# Unified failure triage architecture

Code: `ava_graph/repair/triage.py`, `ava_graph/repair/evidence.py`. Tests: `tests/test_day16_repair.py::test_triage_*`.

Triage runs before any RTL diagnosis. It answers one question per non-passing result: what kind of failure is this, and how sure are we.

## Inputs (nothing is re-run)

| Input | From |
|---|---|
| normalized results, VOE intake, conflicts | Day 14 `analysis.json` (`vcampaign.orchestrate.load_analysis`) |
| sealed records | Day 14 `records/` |
| error class and lifecycle per execution | Day 13 `eda.executions.campaign_executions` |
| tests, modules, objectives and their categories | Day 15 knowledge model (`planning.knowledge.build`) and the catalog |
| optional baseline | a passing campaign and `planning.revdiff.diff(baseline, failing)` |

Logs are read only through `evidence.log_text`, which returns a file's text only when its bytes match the sha256 in the record. An edited log cannot change a triage.

## Rules, in order

| Rule | Condition | Category |
|---|---|---|
| T1 | record digest mismatch, or VOE marks the evidence invalid | INCONCLUSIVE |
| T2 | NOT_RUN because an earlier stage of the same test failed | a consequence, listed apart, not a failure |
| T3 | Day 13 error class is a tool or environment class (TOOL_NOT_FOUND, COMPILE_ERROR, TIMEOUT, RESOURCE_LIMIT, OUTPUT_MISSING, ...) | INFRASTRUCTURE |
| T4 | Day 14 recorded a NONDETERMINISTIC conflict on the check | INCONCLUSIVE |
| T5 | RTL bytes equal the passing baseline's and only verification files the test reads changed | VERIFICATION |
| T6 | same RTL bytes as the baseline, different run configuration | VERIFICATION / INCONSISTENT_CONFIGURATION |
| T7 | an exhaustive proof of an objective this check verifies passed on the same RTL bytes | INCONCLUSIVE |
| T8 | the testbench reported a failing check or the prover a counterexample | DESIGN, subcategory from the catalog's objective categories |
| T9 | none of the above | UNKNOWN |

A compile error whose location is a design source stays INFRASTRUCTURE/COMPILATION_FAILURE, with an uncertainty note that the RTL text may be malformed. Functional root cause does not apply to it.

X or Z bits in the DUT's output make a DESIGN failure RESET_INITIALIZATION (T8), because the value was never initialised or driven.

## Output

One `ava-failure-triage/1.0` record per failure (`FAILURE_SIGNATURE_SCHEMA.md`), plus `consequences` and per-category counts. Records are written to `triage.json` in the case directory and never edited afterwards.
