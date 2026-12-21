# Verilator adapter

Kinds `verilator_build` and `verilator_run` (Day 14), with Day 13's discovery, validation, failure classes, process-group timeout and reproduction fixes.

| Feature | Status | Evidence |
|---|---|---|
| Discovery and version (`verilator --version`, first line) | implemented, tested | `test_discover_reports_missing_tool`; recorded `Verilator 5.020 2024-01-01 rev (Debian 5.020-1)` |
| Configuration validation (identifiers, paths, sources exist) | implemented, tested | `test_spec_refuses_option_and_path_injection`, `test_missing_source_is_recorded_and_never_run` |
| Sources, defines, top module | implemented | `-D` only; **include directories are not supported** (not passed on, refused from FuseSoC) |
| Build, simulation, timeout, exit code, stdout/stderr | implemented, tested | real fixtures below |
| Build diagnostics as classes | implemented, tested | COMPILE_ERROR, ELABORATION_ERROR |
| Coverage, waveforms | **not implemented** | `supports.coverage = false`, `waveform = false` |
| Test-level results | no: the testbench reports one SIM_RESULT line | |
| Reproduction | implemented, tested | vl-sim now `match` (execute bit kept) |

## Fixtures (`tests/fixtures/day13/rtl`), real Verilator 5.020

| Fixture | Lifecycle / result / class |
|---|---|
| `tb_ok.sv` build + run | COMPLETED / NONE / NONE, then COMPLETED / PASS / NONE |
| `tb_fail.sv` | COMPLETED / FAIL / TEST_FAILURE |
| `tb_syntax.sv` | FAILED / NONE / COMPILE_ERROR |
| `tb_elab.sv` | FAILED / NONE / ELABORATION_ERROR |
| `tb_fatal.sv` | FAILED / NONE / SIMULATION_FAILURE |
| `tb_hang.sv`, 5 s timeout | TIMED_OUT / NONE / TIMEOUT, and no simulator process left |
| missing source | FAILED / NONE / MISSING_SOURCE, never run |
| missing tool (stubbed probe) | FAILED / NONE / TOOL_NOT_FOUND, never run |
| SIGTERM, file-size limit (stand-ins) | INCOMPLETE: INTERRUPTED, RESOURCE_LIMIT |

`test_real_verilator_failure_classes` runs the real rows; the stand-in rows run everywhere. CI has no Verilator, so CI runs only the stand-ins.

Reproduce: `bash run_tests.sh tests/test_day13_eda.py -k verilator`.
