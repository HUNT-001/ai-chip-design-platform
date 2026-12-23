# Day 12 findings and Day 13 integration priorities

Day 12 (merged, PR #240) changed the trust model: false VERIFIED went from 20/180 to 0/200, and `recommend_tests` got 49x faster at 8k tests. Its Day 13 backlog (`docs/day12/DAY_13_IMPLEMENTATION_BACKLOG.md`) is about evaluation fixtures, not EDA tools, and stays open (see `DAY_14_IMPLEMENTATION_BACKLOG.md`).

What Day 12 and Day 14 imply for tool integration, in the order I worked:

| # | Priority | Why | Done here |
|---|---|---|---|
| 1 | A result can never claim more than its record | Day 12's main fix was false VERIFIED; a tool adapter is the next place a false pass could enter | `contract.check_execution`; tampered records become INCOMPLETE |
| 2 | Timeouts must end the tool, not only the wrapper | found here: a hung Verilator binary outlived its stage | process-group kill |
| 3 | Reproduce the two stages Day 14 could not | Day 14 measured vl-sim and cc-test as not reproducible | both now `match` |
| 4 | Failure classes | a compile error and a failing test both read "fail" today | 16 classes from hash-checked logs |
| 5 | FuseSoC as configuration provider | most open-source cores ship a `.core` file | done for Verilator and Icarus builds |
| 6 | Option and path injection | names reach tool command lines | checked before planning and before running |
| 7 | Spike / Ibex as campaign stages | needs Spike and Ibex | not here; laptop setup in `RISCV_VERIFICATION_INTEGRATION.md` |
| 8 | SymbiYosys stage | sby not packaged here | contract only |
