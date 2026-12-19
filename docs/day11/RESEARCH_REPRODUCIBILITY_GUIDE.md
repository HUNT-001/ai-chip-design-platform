# Research reproducibility guide

> Scope: the reproducible Day 11 suite is synthetic plus one Ibex sample graph with no passing runs. It is a demo, not validation. There is no sandbox and no project isolation.

## One command for the supported suite

From the repository root, on the research branch (`research/day11-evaluation`, harness commit `c7e22673` on top of main `0849ff11`):

```bash
python -m research.day11.run_all --out docs/day11/raw --parallel 4 \
    --sample /path/to/sample_graph.json.gz      # optional, D8; sha256 1c389cd4…77ec74
python -m research.day11.exp_rca_posthoc --raw docs/day11/raw   # the post-hoc baseline
```

Requirements: Python 3.10 or later and git. No other package is needed beyond what the repository already imports. On a 4-CPU machine the suite took about 75 minutes: the correctness experiments run in parallel, and E3 and E9 run alone because they measure time. `--quick` runs everything with tiny parameters in about 2 minutes, to check that the harness works. Quick results are not results.

`docs/day11/raw/manifest.json` records the revision, environment, exact command, exit code and wall time of each experiment, and the sha256 of each result file.

## Experiments one at a time

| ID | Command | Output |
|---|---|---|
| E1 trust | `python -m research.day11.exp_trust --out DIR --chains 10 --seed0 1101` | `e1_trust.json` |
| E2 AVA lifecycle | `python -m research.day11.exp_ava --out DIR --reps 5 --seed 701` | `e2_ava.json` |
| E3 graph vs SQL | `python -m research.day11.exp_graphsql --out DIR --sizes 1000 5000 20000 50000 --gen-seeds 11 12 --param-seed 1111 --reps 15 [--sample …]` | `e3_graphsql.json` |
| E4 regression and root cause | `python -m research.day11.exp_rca --out DIR --fresh 301-315 --ood 401-410` | `e4_rca.json`, plus `fresh/` and `ood/` with graphs, requests, truth and predictions |
| E4 post-hoc baseline | `python -m research.day11.exp_rca_posthoc --raw DIR` | `e4_posthoc_baseline.json` |
| E6 selection | `python -m research.day11.exp_selection --out DIR --seeds 501-510` | `e6_selection.json` |
| E7 debugging and patches | `python -m research.day11.exp_patch --out DIR --seeds 601-606` | `e7_patch.json` |
| E9 performance | `python -m research.day11.exp_perf --out DIR [--sample …]` | `e9_perf.json` |

## What reproduces exactly and what doesn't

- **Exact:** every label, decision, state and count. The generators are seeded and commit dates are fixed. Running E1, E2, E4, E6 or E7 again gives identical counts.
- **Not exact:** execution ids, timestamps and every latency figure. Timings depend on the machine and on load. Compare ratios and orders of magnitude, not microseconds.

## How ground truth is generated

- **E4 and E7.** `ava_graph.intel.holdout.build(seed)` commits real files to a throwaway git repository and runs real processes, a stand-in simulator that evaluates each module's `assign` expression against a reference model. It returns the truth (event class, mutated file, from/to expression, expected cause) separately. E4's OOD split replaces the mutation operators from the harness only.
- **E6.** After each change, every test is run on the changed tree. Those runs are the labels.
- **E1 and E2.** The construction is the truth. Expected states are written in code before the run.

## Laptop experiments (need Verilator and Spike in WSL; not run by Day 11)

These are the experiments that would turn the synthetic results into real-data results. They are listed in order. None of them touches the frozen round-3 setup until Pavan files and starts round 3.

1. **Round 3, first passing Ibex baseline.** Follow `round3-preregistration.md` exactly. It pins Ibex to `041098fe2380124dea536a0985cb85469fb206c4` and Spike to sha256 `e2c2f472…`. Commands: `bash validation/ibex/build_ibex.sh`, `bash validation/ibex/rvfi/build_rvfi.sh`, `bash validation/ibex/build_programs.sh`, `bash validation/ibex/run_spike_rvfi.sh`, then the round's own runs.
2. **#217 RTL-bug round** (pre-registered, after round 3): `bash validation/ibex/run_rtl_bugs.sh`. It builds Ibex once per bug in `validation/ibex/rtl_bugs/` (7 patches) plus a control, at about one full Verilator build each. `JOBS` defaults to the core count, capped at one job per 2 GB of free RAM.
3. **E4 and E7 on Ibex.** Record those runs with `ava_evidence`, ingest them into a graph, and run `ava_graph/intel/infer.py` and `research/day11/baselines_rca.py` on it, with the bug identity kept in a separate truth file. This needs a small adapter that builds the requests and truth from the #217 runs. That adapter is Day 12 work.

Laptop time can't be estimated honestly until one Ibex Verilator build has been timed on the laptop. Day 12's first step is to time one build and scale from there.

## Not included

There are no secrets, tokens or private data in the raw results. Absolute temporary paths appear only in the bulky intermediate files, which are kept out of the repository (see `REPRODUCTION_PACKAGE_MANIFEST.md`).
