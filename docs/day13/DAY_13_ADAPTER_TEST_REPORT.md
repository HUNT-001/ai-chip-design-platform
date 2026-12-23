# Day 13 adapter test report

`tests/test_day13_eda.py`: 33 tests. Environment: `DAY_13_PROJECT_CONTEXT.md`.

| Group | Tests | Kind | Result here |
|---|---|---|---|
| Lifecycle, descriptors, discovery | 3 | unit | pass |
| Option and path injection, plusargs, test module | 7 | unit (spec and config checks) | pass |
| Missing source, symlink out of repo, missing tool: recorded, never run | 3 | runner with stubbed probe | pass |
| Build failure classes (Verilator, Icarus diagnostics) | 5 | stand-in tool | pass |
| Run failure classes, edited log not read | 2 | stand-in tool | pass |
| Interrupted, resource limit, process-group timeout | 2 | real processes (POSIX) | pass |
| Fabricated and tampered results refused; cancelled stage | 2 | unit | pass |
| Reproduction keeps the execute bit; copied build directory recorded whole | 2 | stand-in tool | pass |
| FuseSoC EDAM mapping and refusals | 4 | fixture EDAM | pass |
| **Real Verilator failure classes** (7 fixtures, incl. hang with no process left) | 1 | **real Verilator 5.020** | pass |
| **Real FuseSoC → Verilator campaign**, trace, reproduction | 1 | **real FuseSoC 2.4.7 + Verilator** | pass |
| **Real buggy ALU, all tools**: PROPERTY_VIOLATION, per-test cocotb results, counterexample edge, failure trace, cocotb reproduction | 1 | **real Verilator, Icarus, cocotb, Yosys, Z3** | pass |

A portable test passing is not a tool run. The three real tests skip where the tools are missing, so **CI runs 30 of the 33** (no EDA tools on CI).

## Full suite, here (`bash run_tests.sh`)

| Branch | Passed | Failed | Skipped |
|---|---|---|---|
| Day 14 base (b8760fa) | 3,868 | 1 | 12 |
| Day 13 (b9d5788) | 3,900 | 2 → 1 after the encoding fix | 12 |

The remaining failure on both is `tests/test_ibex_rvfi_tracer.py::test_end_to_end_on_the_real_simulator` (needs Ibex). The second failure on the first Day 13 run was the repo's own rule that every text read names its encoding; fixed in b9d5788 and re-checked. Day 14's 217 campaign tests still pass after the runner changes. CI's count comes after a push.
