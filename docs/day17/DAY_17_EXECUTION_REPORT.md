# Day 17 execution report

Branch `feat/day17-heldout-repair`, local, on `main` at `03f5304` (Days 1-16, PR #246 merged). All commits by HUNT-001. Nothing pushed; no issue or PR opened.

## Answer

Day 16's repair results came from the passing baseline. Once the engine is scored on faults it was not built around, and without the baseline, it fixes nothing:

| Set | history (Day 16 as it was) | norestore | blind | lifted (probe) |
|---|---|---|---|---|
| 12 held-out mutants | 4 fixed, all baseline restores | 0 | 0 | 0 fixed, 0 wrong patches through |
| 33 public bugs (5 real) | 12 fixed, all baseline restores | 0 | 0 | 2 fixed, **2 wrong patches through** |

The engine abstains rather than guessing in every real mode, which is the right behaviour for the evidence it has. What it does not yet have is any way to write a fix it was not handed. Details: `DAY_17_HELDOUT_RESULTS.md`, `DAY_17_PUBLIC_BUG_RESULTS.md`, `DAY_17_THREATS_TO_VALIDITY.md`.

## What changed in the code

| Commit | Change |
|---|---|
| `630ad7c` | red tests: restore label and switch, held-out operators, CSV testbench, equivalence |
| `058631d` | candidates record `basis`; `generate(allow_restore=)`, `run_experiments(allow_revert=)`, `repair_group(allow_restore=)` |
| `e2b4152` | `repair/mutate.py` (11 held-out operators, `catalogue_reaches`), `repair/csvtb.py`, `repair/equiv.py` |
| `b9d8ae3`, `d508a46` | red test, then lint rejects only errors a patch adds (found on a public pilot case) |
| `d640c45` | `scripts/day17_heldout.py`, `scripts/day17_public.py`; public case list frozen (33 of 48) |
| `8dd221b`, `297e55a` | held-out set frozen; refrozen before any engine run after a filter bug dropped the FIFO mutants |
| `3546199` | public harness adds a final newline to benchmark sources in its scratch copy (the engine raised on 11 cases) |
| `abf66be` | gate-lifted probe, identical-text scoring, `scripts/day17_ibex_reach.py` |

Engine behaviour with default arguments is unchanged except the lint gate.

## Tests

| Run | Passed | Skipped | xfailed | Failed |
|---|---|---|---|---|
| main `03f5304`, CI command, this machine | 3,992 | 13 | 8 | 0 |
| branch, CI command, this machine | 4,004 | 13 | 8 | 0 |

The 12 new tests are in `tests/test_day17_heldout.py`; 9 need no EDA tools and 3 skip without yosys or iverilog (CI has neither, so CI should run 9 of them). After the last commit, `tests/test_cli_encoding_invariant.py` and the Day 17 tests were rerun: 173 passed. CI's count comes after a push.

## Tools

Verilator 5.020, Icarus 12.0, Yosys 0.33 (with yosys-smtbmc), Z3 4.8.12, cocotb 1.9.2, Python 3.13 on the cloud machine. RTL-Repair benchmarks at `846e584`, Ibex at `041098fe`, both read from checkouts outside the repository.

## Cost

Held-out: 878 s (history), 400 s (norestore), 382 s (blind), 483 s (lifted), plus the freeze walk. Public: 616 s, 110 s, 79 s, 215 s. One 4-core machine, two processes at a time.

## Repo rules kept

Only Day 17 files and the four engine files named above are committed; nothing under `python`, `Atlassian.md`, `docs/audit/`, `voe_stoch3/power_h.py` or `corpus/`. VOE scripts untouched. Red tests first. No tag, no release, no attribution lines.

## Left for you

- Your yes to push the branch, open one issue and a draft PR ("Refs #N").
- The #217 Ibex detection round on the laptop (`DAY_17_LAPTOP_RUNBOOK.md`).
