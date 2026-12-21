# Day 13 end-to-end validation

Environment: cloud container, `DAY_13_PROJECT_CONTEXT.md`. Checkout a2e11b3, clean. Run with `bash research/day13/demo13.sh <out> <work>`. Every command and exit status: `raw/demo/commands.txt`; every stdout: `raw/demo/*.json`.

## Demonstration A: FuseSoC → Verilator through AVA (executed)

| Step | Command (short) | Result |
|---|---|---|
| discover | `python -m ava_graph.eda tools` | all 7 kinds DISCOVERED; FuseSoC 2.4.7 |
| load project | `eda fusesoc-spec ... --vlnv ava:phase3:alu_tb:1.0.0` | top tb_alu, sources `phase3/rtl/alu.sv`, `phase3/sim/tb_alu.sv`, defines NVEC, INJECT_BUG; FuseSoC record 20261221T171945Z-18d83675ee3f47fb, EDAM sha256 181b94bc… |
| validate, plan, approve | `vcampaign plan`, `approve` | CP-3d6361618934 APPROVED |
| build + run | `vcampaign run` | OBJECTIVES_MET |
| normalize + VOE | `eda executions` | vl-build COMPLETED/NONE, vl-sim COMPLETED/PASS; 0 refused |
| graph | `eda ingest`, `eda trace --execution` | tools python + verilator, 1 result, 3 assessment links |
| interface | `vcampaign status` (the Forge service view) | stage states and the assessment |
| reproduce | `vcampaign reproduce ... --confirm` | **match** (Day 14: failed on the execute bit) |

## Demonstration B: cocotb on the bug-injected ALU (executed)

| Step | Result |
|---|---|
| plan, approve, run `phase3/campaigns/day13_cocotb_buggy.json` | VIOLATED (exit 1, as designed) |
| per-test results | random_vectors pass; corner_vectors fail, "Test failed with RANDOM_SEED=7" (`raw/demo/B4_results.canonical.json`) |
| executions | cc-build COMPLETED/NONE, cc-test COMPLETED/FAIL/TEST_FAILURE; 0 refused |
| failure trace | Result FAIL → Execution → Test → Revision → Commit; Module link marked inferred |
| reproduce cc-test | **match** (Day 14: not valid) |

## Demonstration C: RISC-V (not executed)

Spike, a RISC-V GCC and Ibex are not here. Setup and the planned stage kinds are in `RISCV_VERIFICATION_INTEGRATION.md`. Nothing was fabricated.

Formal (inside the real buggy-ALU test, not a separate demo): `fv-prove` COMPLETED/FAIL/PROPERTY_VIOLATION with one counterexample edge.
