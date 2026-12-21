# Day 13 integration benchmarks

`python research/day13/bench13.py --out docs/day13/raw --repeats 5`, from the clean checkout b9d5788, Phase 3 ALU testbench (NVEC 20000), Verilator 5.020, 4 CPUs. The three modes were interleaved in each repeat. Medians of 5. Raw: `raw/bench13.json`.

**Caveat:** one CPU was busy throughout with a simulator left running by the base-branch check described below. It affects all three modes alike, but absolute times are not clean.

| Phase | direct | through AVA | AVA + VOE |
|---|---|---|---|
| Verilator build (wall) | 5.752 s | 5.915 s | 6.152 s |
| of which the tool itself (record) | | 5.793 s | |
| simulation (wall) | 0.006 s | 0.159 s | 0.178 s |
| of which the tool (driver + binary) | | 0.035 s | |
| normalize + classify + VOE re-hash (2 records, 11 artifacts) | | | 0.124 s |
| graph ingestion of the records | | | 0.125 s |
| **total** | **5.759 s** | | **6.580 s (+14.3%)** |

- **Runner overhead per stage: about 0.12 s** (git identity, hashing inputs, sources, outputs and logs, sealing). It is a fixed cost, so it dominates short stages: the 6 ms simulation becomes 159 ms, of which 29 ms is the Python driver that maps SIM_RESULT to an exit status.
- **The build-time spread (5.1 to 6.7 s direct) is larger than the overhead**, so the per-build difference between modes is within noise; the fixed 0.12 s per stage is the measured cost.
- **Evidence collection** (normalize + VOE + graph): 0.25 s for two executions; peak Python heap 1.25 MiB.
- **Memory:** benchmark process 21.7 MiB max RSS; children (Verilator's compiler) 252.5 MiB.
- **Failure handling:** a missing source is refused in 0.055 s (the git identity call dominates) and a missing tool in 0.0002 s; neither runs anything.
- Every normalized result passed `check_execution` (`checks_all_empty: true`).

This is close to Day 14's ~14% on the full ALU campaign. No performance improvement is claimed.

## The orphaned simulator (why Day 13 changed timeouts)

Running the `tb_hang.sv` fixture through the **Day 14 base code** with a 5 s timeout: the stage was recorded as a timeout, and `./Vtb +verilator+seed+1` was still running afterwards (its work directory under `/tmp/hangchk`). The runner killed only the Python driver; the simulator was its child. The same fixture on the Day 13 branch leaves no process (`test_real_verilator_failure_classes`). That leftover process was not stopped, so it ran during the benchmark.
