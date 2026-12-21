# Day 12 readiness report

> Scope: synthetic fixtures only. No Verilator, Spike, Vivado or FPGA run happened on Day 12; those need my laptop (WSL).

| Item | State on 21 Dec 2026 |
|---|---|
| Release candidate | `main` at `6dbbf5b` (Day 11 merge, PR #236). Day 12 works on `feat/day12-evidence-driven`; main is untouched. |
| Open draft PR | #238 (docs fix) is waiting on me. Day 12 doesn't touch it. |
| Day 11 raw results | All seven files match the sha256 values in `docs/day11/raw/manifest.json`. |
| Day 11 reproduction | E1 re-run on main gives the same summary as the raw file. |
| Local test suite on main | 3,812 passed, 12 skipped, 8 xfailed, 1 failed, 1 collection error. The failure (`test_ava_generate_suite_smoke`) and the error (`test_llm_handler_narrow.py`) come from packages this machine lacks (pytest-asyncio, httpx); CI installs them. CI's last count: 3,828 passed on Linux, 3,785 on Windows. |
| Inputs not available here | `sample_graph.json.gz` (Ibex sample, used by E3 and E9). Earlier Day 1 and Day 9B files in the shared project folder are not present in this environment. |
| Frozen paths | Comparators, converters, schema, `validation/ibex/`, `ava_shared/`, the runner and scripts stay unchanged. |
| Protected paths | `python`, `Atlassian.md`, `docs/audit/`, `voe_stoch3/power_h.py`, `corpus/*` are not staged. No voe* script is run. |
| Earlier conversations | "AI chip design platform development" (Day 11 review): its Day 12 advice was the three trust fixes, each red-test-first. That is what Day 12 starts with. |

Ready to start, with the Ibex-dependent experiments (E3, Ibex part of E9) out of reach.
