# Requirement to evidence mapping

For each requirement the assessment (`assess.json` → `requirements[<id>]`) lists: mapping state, objectives with their states, missing and untested objectives, modules, the verifying tests per objective, unverified objectives, waivers in force. The API op `readiness_trace` returns the same view with test states, execution ids, properties and coverage observations per objective.

States, as `trace.py` computes them:

| Level | States |
|---|---|
| Stage evidence | PASS, FAIL, NO_VERDICT, EVIDENCE_INCOMPLETE, EVIDENCE_INVALID, BLOCKED, STALE (incl. STALE_CONFIG), NOT_EXECUTED |
| Test | PASS only if every stage is PASS; otherwise the worst stage state |
| Objective | VERIFIED, PARTIALLY_VERIFIED, INSUFFICIENT_STRENGTH, FAILED, CONTRADICTORY, INCOMPLETE, STALE, BLOCKED, NOT_EXECUTED, UNTESTED |
| Requirement | VERIFIED_WITH_EVIDENCE, INCOMPLETELY_VERIFIED, FAILED, BLOCKED, WAIVED, UNMAPPED, UNKNOWN (+ mapping MAPPED / PARTIALLY_MAPPED / UNMAPPED) |

Evidence counts only if: the execution's record is in a campaign whose analysis matches its audit-log digest; the record matches its own digest; every repository file it read still has the recorded sha256 in the checkout; the record's configuration equals the catalog stage's configuration; and its VOE overall is SUPPORTED, VERIFIED or FAILED.

Example chain from the files: REQ-FIFO-01 → mc.fifo.order, mc.fifo.protocol → t_fifo_sim (Verilator), t_fifo_formal (yosys-smtbmc, bmc depth 12). The executions behind it in the real runs are listed in DAY_18_END_TO_END_VALIDATION.md.
