# Day 13 project context

**Day 13 ran after Day 14.** On 21 Dec 2026 Day 14 found no Day 13 (no branch, commit, PR or file) and built the first tool adapters itself (`docs/day14/DAY_14_DAY_13_READINESS_AUDIT.md`). So this Day 13 does not start the EDA layer. It audits what Day 14 built against the Day 13 brief and fills the gaps.

## Where the work sits

| Branch | State | Contents |
|---|---|---|
| `main` (79db9e1) | merged | Days 1 to 12; PR #240 (Day 12, Refs #239) merged 21 Dec |
| `feat/day14-campaign-orchestration` (b8760fa) | local, not pushed; bundle in the project files | campaign model, stage adapters for Verilator, Icarus, cocotb and yosys-smtbmc, normalization, correlation, campaign assessment, graph |
| `feat/day13-eda-integration` | local, not pushed | this work, on top of the Day 14 branch |

**Base branch: the Day 14 branch.** The Day 13 brief asks for adapters, provenance and VOE checks around real tools. Day 14 already has them (`ava_graph/vcampaign/stages.py`, `ava_evidence.manifest.run_and_record`). Building Day 13 on `main` would mean a second adapter layer that conflicts with Day 14's in `stages.py`, `spec.py` and the graph schema. Stacking avoids that. Merge order: Day 14's PR first, then Day 13's.

## What I could and could not recover

- **Other chats:** they can be searched and read, not messaged or delegated to. I read the Day 14 and Day 12 thread notes in the project files and the "AI chip design platform development" chat's Ibex probe (Spike 1.1.1-dev, Verilator 5.020, rv32im multilib on my laptop; no fusesoc there; Ibex trace lacks trap and CSR data). Nothing was delegated. See `CROSS_CHAT_TASK_REGISTER.md`.
- **Source of truth:** the repository at the commits above, and the tools run in this session.

## Execution environment for every real run in this report

Cloud container, Ubuntu 24.04, 4 CPUs, 15 GiB RAM, Python 3.12.3 venv. Installed here for this work: Verilator 5.020, Icarus Verilog 12.0, Yosys 0.33 with yosys-smtbmc, Z3 4.8.12 (apt); cocotb 1.9.2, FuseSoC 2.4.7, Edalize 0.6.8 (pip). Spike, Sail, SymbiYosys, a RISC-V GCC and Ibex are not here (building Spike from source was blocked in this session).
