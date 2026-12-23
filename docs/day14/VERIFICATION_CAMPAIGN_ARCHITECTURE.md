# Verification campaign architecture

A verification campaign is one controlled objective checked against one design by one or more tool stages. Code: `ava_graph/vcampaign/`. I built it on what was already there instead of adding a second framework.

```
spec (phase3/campaigns/*.json)
  -> spec.validate            CREATED -> VALIDATED          (INVALID stops here)
  -> planner.plan             PLANNED  (an ava-campaign-plan/1.0 the Day 8 scheduler runs unchanged)
  -> scheduler.approve        a named engineer, as on Day 8
  -> scheduler.run            QUEUED -> RUNNING              (DAG, blocking, limits, cancel, retry, resume)
       stages.make_runner     one tool stage -> run_and_record -> sealed ava-evidence/1.0 record
  -> orchestrate.analyze      ANALYZING
       normalize              record + hash-checked raw output -> results
       assess.voe_intake      voe/evidence_intake.EvidenceIntake per record (unchanged)
       correlate              conflicts, notes, correlations
       assess.assess          campaign assessment
  -> final vstate             COMPLETED | PARTIALLY_COMPLETED | FAILED | CANCELLED | TIMED_OUT | INCOMPLETE | INVALID
  -> orchestrate.ingest       graph (schema "Day 14" kinds) -> graphx queries, API ops
```

## What is reused, not rebuilt

| Need | Existing piece |
|---|---|
| Execution record, hashes, timeout, allow-listed env, rlimits | `ava_evidence.manifest.run_and_record` |
| Per-execution trust | `ava_evidence.trust.assess` via `voe/evidence_intake.py` |
| DAG, resources, retries, cancel, run lock, recover/resume, hash-chained audit | `ava_graph.campaign.scheduler` (Day 8/9) |
| Reproduction | `ava_evidence.repro` |
| Graph ingest of records | `ava_graph.ingest.records.ingest_record` |
| Service roles, limits, audit | `ava_graph.api.GraphService` |

New code is the stage kinds, drivers, normalizer, correlation rules, campaign assessment, the graph kinds and queries, and four API operations.

## Real tools

Verilator 5.020, Icarus Verilog 12.0, cocotb 1.9.2 (on Verilator), Yosys 0.33 with yosys-smtbmc and Z3 4.8.12. The design is the Phase 3 ALU (`phase3/rtl/alu.sv`), whose `INJECT_BUG` parameter plants an ADD off-by-one at `a == 0xDEADBEEF`.
