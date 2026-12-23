# Day 14 failure injection

All in `tests/test_day14_vcampaign.py`, on fixture tool commands through the real runner, scheduler, VOE intake and analysis. All 16 pass on the branch.

| # | Scenario | Test | Expected and observed |
|---|---|---|---|
| 1 | All tools pass | `test_s01_*` | COMPLETED, OBJECTIVES_MET, provenance INTACT, every record SUPPORTED (not VERIFIED), assessment traced to records, revision and builds |
| 2 | One test fails | `test_s02_*` | VIOLATED; TESTBENCH_DISAGREEMENT and FORMAL_PASS_SIM_FAIL recorded |
| 3 | A tool times out | `test_s03_*` | TIMEOUT (not FAIL); TIMED_OUT; exhaustive objective UNADDRESSED |
| 4 | A tool is unavailable | `test_s04_*` | NOT_RUN with `tool unavailable: yosys`; plan lists it; PARTIALLY_COMPLETED; INCOMPLETE |
| 5 | Cancelled | `test_s05_*` | CANCELLED; pending stages CANCELLED; the stage that ran is kept |
| 6 | Missing provenance | `test_s06_*`, `test_s06b_*` | no git: PARTIAL, not OBJECTIVES_MET; dirty tree: records SUPPORTED but campaign INCOMPLETE (A4) |
| 7 | Artifact hash mismatch | `test_s07_*` | re-analysis: integrity BROKEN, result INCOMPLETE, campaign INVALID |
| 8 | Contradictory tools | `test_s08_*` | SIM_PASS_FORMAL_CEX kept open; simulation objective UNRESOLVED, exhaustive VIOLATED; counterexample `a = deadbeef` read from the VCD |
| 9 | Incomplete objectives | `test_s09_*` | BMC pass: INSUFFICIENT_STRENGTH; UNPROVEN induction: INCOMPLETE |
| 10 | Same test, two revisions | `test_s10_*` | REGRESSION_CANDIDATE, inferred, unconfirmed, says the design differs |
| 11 | Shared cause across tests | `test_s11_*` | SHARED_FAILURE_INPUT across cocotb and formal, inferred, states its limit |
| 12 | Concurrency conflict | `test_s12_*` | second run of a running campaign refused (run lock); existing work directory refused |
| 13 | Dependency fails | `test_s13_*` | downstream NOT_RUN; NO_VERIFICATION_REACHED; objective PARTIAL |
| 14 | Exit 0, bad output | `test_s14_*` | missing `results.xml` and a FAIL line under exit 0 both INVALID; two EVIDENCE_DISAGREES; CONFLICTED |
| 15 | Interrupted, resumed | `test_s15_*` | first run FAILED after 2 stages; re-approved run reuses the 2 verdict records; COMPLETED, OBJECTIVES_MET |

Also: tampered `analysis.json` or `vspec.json` refused (`test_tampered_*`); invalid specs (cycle, unsafe path, missing seed, duplicate id, orphan objective) refused before anything is stored.

None failed. The one rule I changed during this work came from a test I wrote while measuring: a campaign on a dirty tree reached OBJECTIVES_MET. Red test `d39dd5f`, fix `878a309`.
