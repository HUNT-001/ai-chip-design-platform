# cocotb adapter

Kinds `cocotb_build` and `cocotb_test` (Day 14) on Verilator, through `cocotb.runner` 1.9.2.

| Feature | Status |
|---|---|
| Test discovery | by cocotb at run time from the test module; AVA does not list tests before running |
| Execution, seed, plusargs, simulator | implemented (`seed`, `plusargs` checked as identifiers/tokens) |
| Per-test results | one `result_item` per JUnit testcase (`test:random_vectors`, `test:corner_vectors`) with PASS/FAIL |
| Failure message | from the JUnit `failure` element, in `results.canonical.json`; tracebacks stay in the hash-checked stdout log |
| Duration | per stage (record); per test only in results.xml, which is not compared on reproduction |
| Coverage | not implemented |
| Build directory | Day 13: every file of `sim_build` is an output of the build and an input of the test, hash-checked when copied |
| Reproduction | Day 13: `match`; compares `results.canonical.json` (name, classname, sim_time_ns, status, message), and lists `results.xml` as non-deterministic (wall-clock times, paths); the attempt replays the original's environment allow-list |
| Checkout stays clean | Day 13: `PYTHONDONTWRITEBYTECODE=1` for the simulator, so no `__pycache__` in the repo |

Each test result links to the campaign, the execution, the record's commit, the test module (a hashed repo source), the simulator version and the record digest.

A cocotb pass is a statement about those test functions on that build. The result says `design_correctness: NOT_CLAIMED`.
