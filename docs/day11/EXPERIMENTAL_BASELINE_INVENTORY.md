# Experimental baseline inventory

> Scope: the evaluation runs on synthetic fixtures and an Ibex sample with no passing runs. That makes it a demo, not validation. There is no sandbox and no project isolation.

## Revision and branch

| Item | Value |
|---|---|
| Release candidate under test | `main` at `0849ff11` (merge of PR #234, Day 10), 918 commits |
| Evaluation branch | `research/day11-evaluation` (local only, not pushed), in a separate worktree |
| Harness commit, made before the final runs | `c7e22673` |
| Other local branches | All 15 are ancestors of `origin/main`; none holds unmerged work |
| Uncommitted work in the release candidate worktree | none (`git status` clean at `557bd39c`, which is the PR head merged as `0849ff11`) |

## Environment

| Item | Value |
|---|---|
| Machine | Cloud container, Linux x86_64, 4 CPUs, 15 GB RAM |
| Python | 3.13.18 (CPython) |
| SQLite | 3.45.1 |
| git | 2.43.0 |
| pytest | 9.1.1 installed; `requirements.txt` pins 8.3.4 |
| httpx, pytest-asyncio | Not installed. `test_agents.py` and `test_llm_handler_narrow.py` don't run here (CI runs them). |
| EDA tools | **None**: no Verilator, Spike, Icarus, Yosys or Vivado. Every "simulation" in Day 11 is the Python stand-in simulator in `ava_graph/intel/holdout.py`. |

## Configuration and seeds

All parameters are fixed in `research/day11/run_all.py` (`EXPERIMENTS`): E1 chains 1101–1110; E2 seed 701 × 5 reps; E4 seeds 301–315 (fresh) and 401–410 (OOD); E6 seeds 501–510; E7 seeds 601–606; E3 generator seeds 11 and 12, parameter seed 1111, sizes 1k/5k/20k/50k, 15 rounds; E9 sizes 500–32k, 21 reps.

## Available datasets and tools

See `DAY_11_DATASET_CATALOG.md`. Short version: synthetic tinysoc fixtures, the Day 4 graph generator, and the Day 4 Ibex sample graph (real Ibex/Spike traces with injected trace faults; 0 passes).

## Test commands

- Full suite: `make release-check` (Day 10 script `scripts/release_check.sh`) or `python -m pytest -q`.
- Day 11 suite: `python -m research.day11.run_all --out docs/day11/raw --parallel 4 --sample <sample_graph.json.gz>`.

## Existing benchmark results reused, not trusted blindly

| Earlier result | Where | Day 11 treatment |
|---|---|---|
| Day 4 graph vs SQL | `docs/graph/bench/raw` | Re-run with new generator seeds and a larger size (E3) |
| Day 7 root cause on holdout 101–105 | `docs/day7` | Re-run on 25 new histories, with baselines and an OOD split (E4) |
| Day 8 selection on seeds 201–203 | `docs/day8` | Re-run on 10 new seeds with paired statistics (E6) |
| Day 9 perf | `docs/day9/raw/perf9_after_memo.json` | Re-measured (E9) |
| Day 10 workflow perf | `docs/day10/raw/perf10.json` | Re-measured (E9) |
| Day 3 trust tests | `tests/test_trust_model.py` | Extended to 18 attack types × 10 chains (E1) |

## Known limitations carried in

Untrusted RTL runs with no sandbox. There is no project isolation, and approval identity is unverified (Day 10 F1 to F14). `make push` runs `git add -A` and pushes to main (F9). There is no passing Ibex baseline, and the #217 RTL-bug round has not run.
