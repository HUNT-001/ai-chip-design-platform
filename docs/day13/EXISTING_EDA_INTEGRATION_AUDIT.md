# Existing EDA integration audit (main + the Day 14 branch)

Checked in the source and, where the tools are here, by running them. A test file existing was not counted as execution.

| Integration | Where | Implemented | Unit tested | Ran here | Gap the Day 13 brief names |
|---|---|---|---|---|---|
| Tool discovery and versions | `vcampaign/tools.py` | yes | yes | yes | no descriptor schema; no lifecycle |
| Verilator build + run | `vcampaign/stages.py` | yes | stand-ins | yes, 5.020 | no failure classes (compile vs elaboration vs simulation); a timeout killed the driver but **left the simulator running**; reproduction lost the binary's execute bit |
| Icarus build + run | same | yes | stand-ins | yes, 12.0 | no failure classes |
| cocotb build + test | same + `drivers/cocotb_drive.py` | yes | stand-ins | yes, 1.9.2 | build directory recorded as one file, so the test stage could not be reproduced; results.xml carries wall-clock times; a run wrote `__pycache__` into the checkout, making it dirty |
| Formal (yosys-smtbmc) | `drivers/formal_drive.py` | yes (BMC, k-induction) | stand-ins | yes, Yosys 0.33 + Z3 | counterexample not linked in the graph |
| SymbiYosys | `phase3/formal/alu.sby` | file only | no | no (not packaged here) | imported results only |
| FuseSoC / Edalize | none | no | no | no | everything |
| Spike / RISC-V | `AGENT_C/run_iss.py`, `AGENT_D/compare_commitlogs.py`, `validation/ibex/` | yes | parser and comparator tests on fixtures | no (no Spike here) | not a campaign stage |
| Records, hashes, isolation | `ava_evidence/manifest.py` | yes | yes | yes | output held in memory (unbounded); no process-group kill |
| VOE validation | `ava_evidence/validate.py`, `voe/evidence_intake.py` | yes | yes | on real records | no execution-level result to validate against |
| Graph | `ava_graph/schema.py`, `vcampaign/graphx.py` | yes (ToolVersion, Execution, Result, Evidence, Assessment, Revision) | yes | on real records | no lifecycle on Execution; no trace query; no counterexample edge |
| Argument checks | `vcampaign/spec.py` | partial | yes | n/a | a top module named `-o/tmp/x` passed; define and plusarg keys unchecked; missing sources crashed at hashing instead of being recorded |
| UVM / SVA | `docs`, BridgeProof (separate repo) | no | no | no | out of scope here (see research) |

Base suite on the Day 14 branch, here: **3,868 passed, 1 failed, 12 skipped**. The failure is `tests/test_ibex_rvfi_tracer.py::test_end_to_end_on_the_real_simulator`, which runs because Verilator is present and then needs `validation/ibex/build_ibex.sh`, which needs Ibex. It is environmental and fails the same way on the Day 13 branch.
