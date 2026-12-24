# Unified coverage ingestion architecture

Code: `ava_graph/readiness/coverage.py`; stage support in `ava_graph/vcampaign/stages.py` and `drivers/vl_cov_main.cpp`.

1. **Collect.** A catalog stage opts in with `args.coverage: true`. The Verilator build then runs
   `verilator --cc --exe --build --timing --coverage --prefix Vtb ... drivers/vl_cov_main.cpp -o Vtb`.
   Verilator 5.020's generated `--main` never writes the coverage database (checked: `Vtb_mc_alu__main.cpp` has no write call, and the first real run produced no `coverage.dat`), so the build links a main with the same run loop that writes `coverage.dat` at exit. The run stage records `coverage.dat` as an optional output, so it is sealed with its sha256 in the Day 14 record.
2. **Read.** `read_execution` re-hashes `coverage.dat` against the record, then `parse_coverage_dat` reads every point.
3. **Normalize.** Absolute paths become repository paths; parameterised module names (`mc_fifo__W1c`) become the module they specialise (the variant is kept); points merge across instances (module coverage is the union over instances).
4. **Group.** One observation per (module, coverage type, sha256 of the module's file as the run's build read it, Verilator version). Runs merge only inside one group.
5. **Freshness.** An observation is fresh only when its file's sha256 equals the checkout's.

Day 18 found the legacy Verilator parser in `AGENT_F/coverage_pipeline.py` cannot read a real Verilator 5.020 `coverage.dat` (`ParseError: File contains data lines but no points could be parsed`). It was left unchanged; the readiness parser is the one tested on real output (Day 19 backlog item).
