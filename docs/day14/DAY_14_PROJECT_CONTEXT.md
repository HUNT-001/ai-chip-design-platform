# Day 14 project context

- Repository: `HUNT-001/ai-chip-design-platform`. `main` at `669d633` (Days 1-11 and #238). Day 12 in draft PR #240 on `feat/day12-evidence-driven` (`146ee13`).
- Day 14 branch: `feat/day14-campaign-orchestration`, local only, on top of `146ee13`.
- Machine: cloud container, Ubuntu 24.04, 4 CPUs, 15.7 GB, Python 3.13.18. Tools installed from Ubuntu's archive (Verilator 5.020, Icarus 12.0, Yosys 0.33, Z3 4.8.12) and PyPI (cocotb 1.9.2, as pinned in `requirements.txt`).
- Standing rules followed: no protected path staged (`python`, `Atlassian.md`, `docs/audit/`, `voe_stoch3/power_h.py`, `corpus/*`); no `voe*` script run (VOE intake is used as a library, unchanged); red tests committed before code; no push, PR, tag or release; commits authored as HUNT-001.
- Not available here: Spike, SymbiYosys, the Ibex build, my laptop's WSL. Round 3 (Ibex RVFI) and the #217 round are still pending there.
