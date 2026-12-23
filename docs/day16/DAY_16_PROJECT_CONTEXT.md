# Day 16 project context

- Branch `feat/day16-guarded-repair` from `main` 7ff0f9c (Days 1-15 merged; Day 15 is PR #244, issue #243 still open).
- New code: `ava_graph/repair/` (14 modules), graph kinds in `ava_graph/schema.py`, three API ops in `ava_graph/api.py`, `scripts/day16_eval.py`, `tests/test_day16_repair.py`.
- Machine: Python 3.13, Verilator 5.020, Icarus 12.0, Yosys 0.33 (yosys-smtbmc), Z3 4.8.12, cocotb 1.9.2, 4 cores. No language-model API key and no local model server.
- Fixture: the Day 15 minicore (`phase15/`: ALU, register file, FIFO, controller, reset synchroniser, top; 12 catalog tests on Verilator, Icarus, cocotb and SymbiYosys-style formal through yosys-smtbmc).
- Not available here: Ibex, Spike and the #217 RTL-bug round (they need the laptop/WSL setup).
- Repo rules followed: one issue per PR, red test first (`ba026af`), "Refs #N", no tag or release, commits by HUNT-001 with no AI attribution, protected paths never staged, VOE scripts untouched.
