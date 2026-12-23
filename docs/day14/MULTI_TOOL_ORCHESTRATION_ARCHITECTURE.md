# Multi-tool orchestration

The scheduler (`ava_graph/campaign/scheduler.py`) does the orchestration; `ava_graph/vcampaign/stages.py:make_runner` is the runner it calls per stage.

| Stage kind | Command | Exit semantics | Raw output kept |
|---|---|---|---|
| `verilator_build` | `verilator --binary --timing ... -o Vtb` | POSIX | `obj/Vtb`, logs |
| `verilator_run` | `drivers/sim_drive.py sim.log ./Vtb +verilator+seed+N` | AVA (0/1/3) | `sim.log` |
| `icarus_build` | `iverilog -g2012 -s tb_alu ... -o tb.vvp` | POSIX | `tb.vvp` |
| `icarus_run` | `drivers/sim_drive.py sim.log vvp -n tb.vvp` | AVA | `sim.log` |
| `cocotb_build` | `drivers/cocotb_drive.py build verilator alu ...` | AVA | `sim_build/alu` |
| `cocotb_test` | `drivers/cocotb_drive.py test ...` | AVA | `results.xml`, stdout |
| `formal` | `drivers/formal_drive.py prove 2 z3 alu_fv ...` (yosys, yosys-smtbmc base case, then `-i`) | AVA | `formal_result.json`, `bmc.log`, `induction.log`, `cex.vcd` |

Why drivers: every one of these tools exits 0 whatever its verdict. `tb_alu.sv` prints `SIM_RESULT FAIL` and calls `$finish` (exit 0); cocotb 1.9's runner returns normally when a test fails (I saw this: a failing `corner_vectors` with process exit 0). A driver turns the tool's own report into the exit status, and the normalizer then re-reads the raw file and marks any disagreement INVALID, so neither the driver nor the exit status is trusted alone.

Each execution gets `<campaign>/work/<execution_id>/`. A stage that runs a build copies the build's output only after re-hashing it against the build's record; its own record then lists the copy as an input, so the graph links run to build through the same content-addressed Evidence node and through `EXECUTION_DEPENDS_ON_EXECUTION`.

A tool that is not on PATH is never faked: the stage gets a record with no exit status and `error: tool unavailable: <tool>`, which normalizes to NOT_RUN.
