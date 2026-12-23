# Day 14 execution report

> Branch `feat/day14-campaign-orchestration`, local, on top of `feat/day12-evidence-driven` (`146ee13`, PR #240). Nothing was pushed, merged, tagged or released. No `voe*` script was run and no protected path was touched.

**Readiness decision: NOT READY at the start.** There was no Day 13 (no branch, commit, PR or file), so I built the adapters and the evidence path first and added only the orchestration that real runs back (`DAY_14_DAY_13_READINESS_AUDIT.md`).

## Answers

1. **What Day 13 delivered.** Nothing; it did not happen. Before Day 14 the repo had a Verilator SimChannel and an sby FormalChannel (`phase3/evidence_channels.py`) tested only in mock mode, Spike runners tested on fixtures, imported sby results from my machine, and no cocotb, FuseSoC or Edalize adapter.
2. **Tools genuinely executed on Day 14.** Verilator 5.020, Icarus Verilog 12.0, cocotb 1.9.2 (on Verilator), Yosys 0.33 with yosys-smtbmc, Z3 4.8.12. Versions are in every record (`raw/campaigns/*/records/*.json`).
3. **Complete campaigns.** The clean ALU campaign (`CP-799bdf994acb`: COMPLETED, OBJECTIVES_MET) and the `INJECT_BUG=1` campaign (`CP-9f190a617d12`: COMPLETED, VIOLATED), each 7 stages across 4 tools, plus 6 timing runs and 2 demo runs of the same specs (`raw/bench14.json`, `raw/queries/demo.json`).
4. **AVA coordinating real executions.** The Day 8/9 AVA campaign scheduler ran every real stage (`ava_graph/campaign/scheduler.py`, unchanged); the stage runner calls real tools (`ava_graph/vcampaign/stages.py`). The AVA RISC-V flow (`ava_patched.py`, Spike, Ibex) was not run.
5. **VOE validating real evidence.** Yes: every real record went through `voe/evidence_intake.EvidenceIntake` (validated, stored, re-hashed, assessed); results in each `analysis.json` under `voe`. Re-hashing caught a changed file in `test_s07_*`.
6. **Traceability.** Yes: `assessment_support` returns `traceable: true` for both campaigns, each counted result linked to its execution, record digest, trust, commit, evidence files and the build it ran (`raw/queries/*.assessment_support.json`).
7. **Contradictions between tools.** Yes, as open conflict records: on the real bug-injected ALU, SIM_PASS_FORMAL_CEX (Verilator, Icarus and cocotb random pass; the proof finds `a = deadbeef`) and TESTBENCH_DISAGREEMENT (cocotb random vs corner).
8. **Incomplete and inconclusive results.** As their own classes (TIMEOUT, NOT_RUN, CANCELLED, INCOMPLETE, INVALID, UNPROVEN, INCONCLUSIVE, SKIPPED, ERROR), objective statuses (PARTIAL, UNADDRESSED, INSUFFICIENT_STRENGTH, UNRESOLVED) and final states (PARTIALLY_COMPLETED, TIMED_OUT, INCOMPLETE).
9. **Graph queries that work.** Tools per revision, objectives met / not met, recurring failing modules and signatures, disagreements, weak evidence, regression candidates, assessment support and trace (`graphx.py`; `DAY_14_VERIFICATION_GRAPH_INTELLIGENCE.md`).
10. **What a user can do through Forge.** Through the service Forge would call: validate and plan a campaign, approve or cancel it, see stage states, results, evidence, conflicts and the assessment, ask the graph questions, and get the reproduce command. Launching is a CLI step, by the Day 8 rule. The Forge app itself was not changed.
11. **Failure-injection tests.** All 16 pass (15 scenarios plus the dirty-tree case), with 7 more for specs, the API, correlation rules, tampering and real tools (`DAY_14_FAILURE_INJECTION_REPORT.md`).
12. **Orchestration overhead.** About 2.4 s on a 17 s campaign (14%): 1.3 s scheduler and records, 1.0 s analysis; planning 0.3 s, graph ingest 0.5 s; 3 workers 1.54 times faster than 1 (`DAY_14_BENCHMARKS.md`).
13. **Implemented vs designed.** Implemented and run: everything in the status table marked done. Designed only: nothing; what isn't done is listed as not done (SymbiYosys stage, Spike/Ibex campaigns, FuseSoC/Edalize, Forge panel, running-stage cancel).
14. **Earlier work reused.** The Day 8/9 scheduler, `ava_evidence` records, trust and reproduction, VOE intake, the Day 4 graph store and ingest, the Day 5/8 API service, the Phase 3 ALU, testbench and formal harness. No parallel framework was added.
15. **What remains incomplete.** Reproduction of the Verilator run and cocotb test stages (two real gaps found by the benchmark), cancel of a running stage, VERIFIED-level per-execution evidence in campaigns, Spike/Ibex, SymbiYosys, Forge UI (`DAY_15_IMPLEMENTATION_BACKLOG.md`).
16. **Regressions.** None: base 3,845 passed, branch 3,868 passed (the 23 new tests), same 13 skipped and 8 xfailed, on CI's command here (`DAY_14_EVALUATION_AND_LIMITATIONS.md`).
17. **Main risks.** New tools that exit 0 on failure, a spec listing the wrong design sources, and the dependency on PR #240.
18. **Day 15 priorities.** Fix the two reproduction gaps, cancel a running stage, then the Ibex/Spike campaign on my laptop.

## Status

| Area | Status | Evidence | Remaining blocker |
|---|---|---|---|
| Day 13 readiness | NOT READY (no Day 13); foundation built | `DAY_14_DAY_13_READINESS_AUDIT.md` | - |
| Campaign model | Done | `vcampaign/spec.py`, `test_spec_validation_*`, `test_plan_*` | - |
| Orchestration | Done on the Day 8 scheduler | `vcampaign/stages.py`, `orchestrate.py`, s03, s05, s12, s13, s15 | cancel of a running stage |
| Real tool execution | Done, 4 tools, 2 campaigns | `raw/campaigns/*`, `test_real_tools_clean_and_buggy_alu` | Spike, SymbiYosys, Ibex |
| Result normalization | Done, 5/5 match raw on both | `vcampaign/normalize.py`, `raw/bench14.json` | - |
| Cross-tool correlation | Done (deterministic + inferred with limits) | `vcampaign/correlate.py`, s08, s10, s11 | - |
| VOE campaign assessment | Done, no VERIFIED state | `vcampaign/assess.py`, every fixture test | VERIFIED-level per-execution evidence |
| Graph integration | Done | `schema.py`, `vcampaign/graphx.py`, `raw/queries/*` | SQL comparison not done |
| Forge integration | Service side done | `api.py` vcampaign ops, `test_api_*` | Forge panel (after 22 Dec) |
| Testing and reproducibility | 23 tests; repro matches 3 of 5 stage kinds | `DAY_14_BENCHMARKS.md` | repro execute bit; cocotb build dir |
