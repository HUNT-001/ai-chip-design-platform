# Day 13 readiness report

**Decision: READY, on top of the Day 14 branch.** Day 14 left a working adapter and evidence path with real runs, so Day 13 extends it instead of starting one.

| Check | Result |
|---|---|
| Day 12 on main | yes, PR #240 merged (79db9e1) |
| Day 14 branch restorable | yes, from the bundle; head b8760fa; all commits by HUNT-001 |
| Base suite on that branch, here | 3,868 passed, 1 failed (Ibex build needed, environmental), 12 skipped |
| Day 14 real-tool test | passes here with Verilator 5.020, Icarus 12.0, cocotb 1.9.2, Yosys 0.33, Z3 4.8.12 |
| Working tree | clean before Day 13; protected paths (`python`, `Atlassian.md`, `docs/audit/`, `voe_stoch3/power_h.py`, `corpus/*`) untouched |
| Tools missing here | Spike, Sail, SymbiYosys, RISC-V GCC, Ibex, commercial simulators |

Blockers carried, not fixed: Round 3 (Ibex RVFI) and the #217 RTL-bug round need my laptop.
