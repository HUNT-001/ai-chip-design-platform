# Reproduction package manifest

> Scope: packages a synthetic evaluation plus an Ibex sample with no passing runs. Demo, not validation. There is no sandbox and no project isolation. Nothing is published; release needs Pavan's approval.

## In the repository (research branch `research/day11-evaluation`)

| Path | What |
|---|---|
| `research/day11/run_all.py` | Single entry point and experiment parameters (`EXPERIMENTS`) |
| `research/day11/common.py` | Wilson intervals, bootstrap, sign test, environment and revision capture |
| `research/day11/exp_trust.py` | E1, including the `EXPECTED` table |
| `research/day11/exp_ava.py` | E2, including the `EXPECT` table |
| `research/day11/exp_graphsql.py` | E3 (wraps `ava_graph.bench.run`) |
| `research/day11/exp_rca.py`, `baselines_rca.py` | E4 and its three pre-registered baselines and two input ablations |
| `research/day11/exp_rca_posthoc.py` | E4 post-hoc baseline (`careful_trust_rtl`) |
| `research/day11/exp_selection.py` | E6 (wraps `ava_graph.campaign.benchmark`) |
| `research/day11/exp_patch.py` | E7 |
| `research/day11/exp_perf.py` | E9 (wraps `ava_graph.bench.perf9` and `perf10`) |
| `docs/day11/EVALUATION_METHODOLOGY.md` | Methodology, committed in `c7e22673` before the final runs |
| `docs/day11/raw/*.json` | Raw results, one file per experiment |
| `docs/day11/raw/manifest.json` | Commands, exit codes, times, sha256 of each result |
| `docs/day11/raw/logs/*.log` | Each experiment's console output |

## Result hashes (from `manifest.json`, run 2026-12-19 21:10:59Z to 22:11:04Z)

| File | sha256 |
|---|---|
| e1_trust.json | 4c04cfdc35d9db8c0040620db5e46f0db64e54405edbda447b96c1f7b81764ec |
| e2_ava.json | 8b821492ea136fa039d45c67d5a2e2c38268777694574b59b254b8624e0c87e4 |
| e3_graphsql.json | 968d96bdba8e96f96237a05b96c485e2885486df085ce9fae36c6d6cdde8a504 |
| e4_rca.json | 2f1e8b2e6c84234b030f1e073b35d78c1a22157cc78c4696fe2c5a8e72b64576 |
| e6_selection.json | 5d37722037310f12f66f3302b030d2242c07a136d14ae64cf0bf991030770c64 |
| e7_patch.json | ed42a8d11c70b4fb2c41c8c5095824823ffd749955e6441409b6118e68406c79 |
| e9_perf.json | 26e064dcb0478b50df2cbe1a230be96d3e4191ef0b89232e93974866e08ecf50 (after the path edit below; fc09a9c5… as written by the run) |
| e4_posthoc_baseline.json (run afterwards) | d09ea30589b4107f1ac7173562cf6ed24a9d02767916d6921d25a42b9b4996f7 |

The manifest's `dirty_paths` list was captured when the run finished. It shows `baselines_rca.py` modified: I added the post-hoc method after E4 had finished. To check that the change did not touch the pre-registered methods, I re-ran naive, careful and careful_trust on two stored histories (fresh 301 and OOD 405) with the modified file. All six prediction files were byte-identical to the ones E4 wrote.

## Kept outside the repository

| Where | What | Why |
|---|---|---|
| Project folder `ai-chip-design-platform/day11/intermediate/` (158 MB, `SHA256SUMS` with 300 entries) | E4's graphs, requests, truth and predictions for all 25 histories | Size, and absolute temporary paths inside the graphs. Regenerated exactly by the E4 command. |
| Project folder `ai-chip-design-platform/day4/` | Ibex sample graph and its records archive | Already archived on Day 4, with SHA256SUMS |

## Deliberately not included

No secrets, tokens, credentials or private data. No third-party RTL; Ibex is referenced by pinned commit. One edit was made after the run: `e9_perf.json` and `logs/E9.log` held an absolute output path in perf9's command string, which I made repository-relative. `manifest.json` records both hashes under `edits_after_run`.
