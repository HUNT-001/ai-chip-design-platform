# Day 13 readiness audit

**Decision: NOT READY at the start of Day 14, because there was no Day 13.** No branch, commit, PR, issue or file names Day 13 (`git ls-remote`, `git log --all --grep`, open PRs #240 and #238 only). The Day 13 backlog that does exist (`docs/day12/DAY_13_IMPLEMENTATION_BACKLOG.md`) is about holdout fixtures, deterministic budgets and VOE intake, not EDA integrations, so the "Day 13 EDA adapters" the Day 14 brief assumes were never built. I followed the NOT READY path: build the adapter and evidence foundation first, then only as much orchestration as real runs back.

Base branch: `feat/day12-evidence-driven` (PR #240, CI green at 3,845 Linux / 3,802 Windows), because campaign analysis calls `ava_evidence.trust.assess`, which Day 12 changed. Day 14 touches none of Day 12's files.

## What existed before Day 14 (checked in the source, and run here where possible)

| Integration | Designed | Implemented | Unit tested | Real execution | E2E validated |
|---|---|---|---|---|---|
| Verilator | yes (`phase3/evidence_channels.py` SimChannel, `AGENT_B/backends/run_rtl.py`) | yes | mock mode only in this repo's tests | not on CI; I ran `tb_alu` with Verilator 5.020 here: `SIM_RESULT PASS n=20000` | no |
| cocotb | listed in `requirements.txt`; example under `AGENT_B/examples` | no adapter | no | no | no |
| Spike / RISC-V | yes (`AGENT_C/run_iss.py`, `validation/ibex/run_spike.sh`) | yes | parser tests on fixtures | not here (Spike not installed; Ibex needs my laptop) | no |
| FuseSoC / Edalize | no | no | no | no | no |
| SymbiYosys | yes (`phase3/formal/alu.sby`, FormalChannel) | yes | mock only | `phase3/formal/alu_good`, `alu_buggy` are imported results from my machine (`/mnt/e/...` in the log); sby is not packaged here | no |
| AVA | yes (`ava_patched.py`, records via `ava_evidence/ava_adapter.py`) | yes | yes (fixtures) | not here | fixture only |
| VOE intake | yes (`voe/evidence_intake.py`) | yes | yes | on fixture records | fixture only |
| Verification graph | yes | yes | yes | on fixture records | fixture only |
| Forge | separate repo | adapter here (`ava_graph/forge.py`) | contract tests | no | no |

A test file existing was not counted as execution. The one thing in the repo that had real tool output (the sby results) was produced elsewhere and can't be re-checked from the files alone.

## After Day 14

| Integration | Designed | Implemented | Unit tested | Real execution | E2E validated |
|---|---|---|---|---|---|
| Verilator (build + run) | yes | `stages.py` | fixture tests | yes, 5.020 | yes, both ALU campaigns |
| Icarus (build + run) | yes | yes | fixture tests | yes, 12.0 | yes |
| cocotb (build + test) | yes | yes | fixture tests | yes, 1.9.2 on Verilator | yes |
| Formal (yosys-smtbmc, BMC and k-induction) | yes | yes | fixture tests | yes, Yosys 0.33 + Z3 4.8.12 | yes |
| SymbiYosys | - | not used (not packaged here); the same proof runs through yosys-smtbmc | - | - | - |
| Spike, FuseSoC/Edalize | - | not done | - | - | - |
| VOE | unchanged | intake per stage record | yes | on real records | yes |
| Graph | extended | yes | yes | on real records | yes |
| Forge | service side | 4 API ops | yes | API on real campaign dirs | Forge repo not changed |

Evidence: `docs/day14/raw/bench14.json`, `docs/day14/raw/campaigns/*`, `tests/test_day14_vcampaign.py::test_real_tools_clean_and_buggy_alu`.
