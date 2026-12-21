# Day 13 execution report

Branch `feat/day13-eda-integration`, on top of `feat/day14-campaign-orchestration`, local only. All commits by HUNT-001, no AI attribution. Nothing pushed, merged, tagged or released. Protected paths untouched; VOE scripts not run.

## Commits

| Commit | What |
|---|---|
| 8c40464 | red tests (33) and fixtures, FuseSoC core file |
| 00ad040 | `ava_graph/eda`: contract, failure classes, config checks, FuseSoC provider, graph traces, executions, CLI; benchmark harness |
| e2b7cb5 | runner: argument checks before running, process-group timeout, output straight to logs, reproduction keeps the execute bit and the isolation, cocotb build directory and canonical results |
| b9d5788 | encoding of two test reads |
| a2e11b3 | demonstration script and the two demo campaign specs |
| (last) | these reports and raw outputs |

## Final review

1. **Genuinely integrated:** Verilator, Icarus, cocotb (on Verilator) and Yosys + yosys-smtbmc + Z3 (Day 14 adapters, hardened here), and FuseSoC/Edalize as configuration provider (new).
2. **Actually executed here:** all five, in tests and demos (versions in `DAY_13_PROJECT_CONTEXT.md`).
3. **Design only:** SymbiYosys stage, Spike/commit-log stages, RISC-V arch tests, UVM result intake, Verilator coverage, include directories.
4. **Can AVA orchestrate reliably?** On these runs yes: approval gate, per-stage records, refusals recorded, timeouts that now kill the simulator, both demos reproduced. Not shown: large designs, cancelling a running stage.
5. **Can VOE validate external evidence?** Yes, every execution is re-hashed by `ava_evidence.validate`, and `check_execution` refused every forged or tampered result in the tests. Limit: records are hashed, not signed.
6. **Graph traces to RTL and revision?** Yes: Tool → Execution → Result → Evidence → Assessment, and Result → Execution → Test → Revision → Commit; the module link is inferred (design level) and says so.
7. **Security limits left:** no sandbox, no network or file-system restriction, no limit on total disk use, Windows has no rlimits or process groups, tools that call `setsid` escape the group (`EXTERNAL_TOOL_THREAT_MODEL.md`).
8. **Measured overhead:** about 0.12 s per stage; 14.3% on build + run of the ALU testbench including VOE and graph (`DAY_13_INTEGRATION_BENCHMARKS.md`).
9. **Reused from earlier sessions:** the Day 14 adapters, scheduler and records (from its branch, not its chat), Day 12's trust model, my laptop's Spike/Ibex probe results from the "AI chip design platform development" chat. No conversation was delegated to; I can't do that from here.
10. **Incomplete:** Demonstration C (RISC-V), SymbiYosys, coverage, include directories, cancelling running stages, CI's test count (after a push).
11. **Next:** `DAY_14_IMPLEMENTATION_BACKLOG.md`; first the Spike stage kinds on my laptop.

## Tests

`tests/test_day13_eda.py` 33 passed here (30 run on CI). Full suite here: 3,900 passed, 1 failed (Ibex build needed, same as the base), 12 skipped, after the encoding fix. Details: `DAY_13_ADAPTER_TEST_REPORT.md`.

## Reproduce

```
pip install pytest pytest-asyncio pyyaml cocotb==1.9.2 fusesoc==2.4.7
sudo apt install verilator iverilog yosys z3          # versions in DAY_13_PROJECT_CONTEXT.md
bash run_tests.sh tests/test_day13_eda.py
bash research/day13/demo13.sh /tmp/demo13
python research/day13/bench13.py --out /tmp/bench13 --repeats 5
```
