# Day 15 implementation backlog

Same rules: one issue per PR, red test first, "Refs #N", my go-ahead for each PR.

## From gaps Day 14 measured

| # | Item | Evidence | Red test first |
|---|---|---|---|
| 1 | `ava_evidence.repro` keeps the execute bit of copied inputs | vl-sim reproduction fails with `Permission denied: './Vtb'` (`DAY_14_BENCHMARKS.md`) | reproducing a record whose input is an executable runs it |
| 2 | cocotb test stages record the whole build directory (a manifest of it) so they can be reproduced | cc-test reproduction is not valid: only `sim_build/alu` is hashed | a cc-test reproduction is `match` |
| 3 | Cancel a running stage (kill its process group) and keep what it wrote | cancel now waits for running stages to end or time out | a cancel during a 60 s stage ends it within 5 s, record kept |
| 4 | Attach cross-simulator runs as independent checks only when the testbench differs | Verilator and Icarus share `tb_alu.sv`, so today they only correlate | a check with the same testbench stays NOT_INDEPENDENT |
| 5 | Optional reproduction stage per campaign, so reproducibility is a measured dimension | the dimension is NOT_VERIFIED/READY today | a campaign with reproduce=true reports SUCCEEDED for matched stages |

## Integrations not done

| # | Item | Depends on |
|---|---|---|
| 6 | SymbiYosys stage (the .sby flow, not only yosys-smtbmc) | sby on the runner |
| 7 | Spike / Ibex campaign: Verilator Ibex build + Spike commit-log comparison as a campaign | my laptop (WSL); Day 13 items 7-9 |
| 8 | A second design with a real RTL bug (#217 round) through campaigns | 7 |
| 9 | Forge panel for `vcampaign_status` | after Codegeist (22 Dec) |
| 10 | Campaign tables in the SQL baseline, if a graph-vs-SQL comparison of these queries is wanted | - |

## Still open from Day 13's list

Holdout generator with dependency edges, deterministic E6 budgets, the overfitting-patch case, recording the checkout path at VOE intake, deterministic E2 order, removing `make push`.
