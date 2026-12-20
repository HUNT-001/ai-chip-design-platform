# Evaluation dataset provenance

> Scope: the datasets below are synthetic apart from D8, an Ibex sample with no passing runs. They support a demonstration, not validation. There is no sandbox and no project isolation.

| ID | Source | Revision | How it is regenerated | Hash or check | Truth kept apart how |
|---|---|---|---|---|---|
| D1/D2/D4 | `ava_graph/intel/holdout.py` (generator), `research/day11/exp_rca.py` (OOD operators) | research branch `research/day11-evaluation`, harness commit `c7e22673` on main `0849ff11` | `python -m research.day11.exp_rca --out DIR --fresh 301-315 --ood 401-410`. The generator is seeded and the commit dates are fixed. | `leakage()` scans each graph for class names and truth markers. `engine_imports()` checks that no engine module imports the generator. Both are recorded in `raw/e4_rca.json`. | `truth/` and `graphs/` are separate files. The engine and baselines run as separate processes that get only the graph and the request ids. |
| D3 | `ava_graph/campaign/benchmark.py` | same | `python -m research.day11.exp_selection --out DIR --seeds 501-510` | `engine_imports_fixture` in `raw/e6_selection.json` | Labels are runs on the changed tree. They are kept in `truth` and never passed to a strategy. |
| D5 | `research/day11/exp_trust.py` | same | `python -m research.day11.exp_trust --out DIR --chains 10 --seed0 1101` | `EXPECTED` table in code (committed before the run) | Expectations are fixed in code. The trust model sees only the record, files and store. |
| D6 | `research/day11/exp_ava.py` | same | `python -m research.day11.exp_ava --out DIR --reps 5 --seed 701` | `EXPECT` table in code | n/a |
| D7 | `ava_graph/bench/generator.py` | same | `generator.make(n, seed)`, seeds 11 and 12 | Answers on both sides compared before timing; the run stops on any difference | n/a |
| D8 | `ava_graph/sample/ibex_campaign.py` run on 2026-12-16 in this container over the round-1 Ibex/Spike recordings in `validation/ibex/fixtures` (recorded on the laptop; see `validation/ibex/PROVENANCE.md`) | Ibex pinned in PROVENANCE.md; 6 revisions of this repository | `campaign_records.tar.gz` (30 MB) rebuilds the identical graph | `sample_graph.json.gz` sha256 `1c389cd49548705962a8627ac08c3390929329121aaa5d80a3af27240177ec74` | Fault rows name the injected trace fault; no RTL fault labels exist |

Where the files live:

- **Raw results.** `docs/day11/raw/*.json`. The run manifest `docs/day11/raw/manifest.json` holds the command, exit code and sha256 of every result.
- **Bulky intermediate files.** The graphs, truth and predictions per history are copied to the project folder `ai-chip-design-platform/day11/intermediate/` and left out of the repository. The commands above regenerate them byte for byte apart from timestamps.
- **D8.** `ai-chip-design-platform/day4/`, with its SHA256SUMS. The graph holds file paths and hashes from Ibex and this repository. It contains no Ibex RTL text.
