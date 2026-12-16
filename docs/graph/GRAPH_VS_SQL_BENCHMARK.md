# Graph vs SQL benchmark

Code: `ava_graph/bench/` (`generator.py` synthetic data, `relational.py` the
SQLite schema and queries, `graphq.py` the same questions on the graph,
`run.py` the harness, `report.py` the tables below).
Raw results: `docs/graph/bench/raw/`. Test: `tests/test_graph_bench.py`.

## What is being compared

The same facts, held two ways, answering the same six questions:

- **graph**: the in-memory `GraphStore` (Python dicts with adjacency indexes)
- **SQL**: SQLite in memory, 13 tables, 13 indexes chosen for these questions

| | Question |
|---|---|
| b1 | failures with one bug signature |
| b2 | one failure to its revision, changed files and modules |
| b3 | what a set of failures shares, with common containing modules (recursive) |
| b4 | files, modules, dependents and tests a commit touched (recursive) |
| b5 | nearest earlier baseline run and the commits between (two ancestry walks) |
| b6 | an execution's evidence and the other runs sharing it |

## How it is kept fair

- Both sides answer from the same facts: the SQL rows are produced from the
  graph by `relational.rows`, so neither side has data the other lacks.
- Before any timing, both sides answer every parameter set, and the run
  stops if any answer differs. `tests/test_graph_bench.py` also checks this
  exhaustively, for every failure, signature and commit, on a 300-execution
  synthetic graph.
- Parameters are picked with a fixed seed (7). Each question gets 10
  parameter sets, 15 rounds, so 150 timings per side per question.
- Both sides warm up first. The side that goes first alternates every round.
- Medians are reported with p10 and p90, because the spread is wide for
  queries whose answer size varies with the parameter.
- SQL gets indexes for every join these questions use. Queries run through
  Python's `sqlite3`, the way the platform would call it.

## Results

These numbers were measured in the cloud container this work ran in, not on
your laptop. The datasets marked SYNTHETIC are generated (every node carries
`synthetic: true`, repository `synthetic://ava-graph-bench`); real-sample is the
graph built from the Ibex campaign records and this repository's history.
Everything below is generated from the raw file by
`python -m ava_graph.bench.report <raw file>`.

Raw file: `bench_cloud-container_2026-12-16T165421Z.json`  
Machine: Linux-6.18.44-fc-v2641-x86_64-with-glibc2.39, 4 CPUs, CPython 3.13.18, SQLite 3.45.1  
Run: 2026-12-16T16:54:21Z to 2026-12-16T16:57:27Z, 15 rounds x 10 parameter sets per question per side

#### Datasets

| Dataset | Kind | Nodes | Edges | Answers identical |
|---|---|---:|---:|---|
| real-sample | real (Ibex campaign) | 14,289 | 43,372 | yes, all 60 parameter sets |
| synthetic-1000 | SYNTHETIC | 4,775 | 15,658 | yes, all 60 parameter sets |
| synthetic-5000 | SYNTHETIC | 23,965 | 78,983 | yes, all 60 parameter sets |
| synthetic-20000 | SYNTHETIC | 95,470 | 314,704 | yes, all 60 parameter sets |

#### Median latency per question (microseconds, lower is faster)

| Question | real-sample graph | real-sample SQL | synthetic-1000 graph | synthetic-1000 SQL | synthetic-5000 graph | synthetic-5000 SQL | synthetic-20000 graph | synthetic-20000 SQL |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| b1_lookup | 17.0 | 15.7 | 8.4 | 13.1 | 14.2 | 16.2 | 11.5 | 16.2 |
| b2_failure_to_rtl | 7.0 | 7.0 | 7.0 | 10.5 | 6.9 | 10.1 | 6.4 | 9.1 |
| b3_correlate | 76.5 | 153.5 | 101.5 | 215.7 | 111.8 | 276.6 | 181.4 | 430.3 |
| b4_commit_impact | 21.3 | 61.6 | 60.0 | 352.0 | 218.6 | 326.5 | 202.3 | 652.0 |
| b5_regression | 1,374 | 4,235 | 188.5 | 1,100 | 978.5 | 8,296 | 9,308 | 36,191 |
| b6_evidence_trace | 796.7 | 987.9 | 17.5 | 36.4 | 22.9 | 37.3 | 40.4 | 61.4 |

#### Spread (p10 / p90, microseconds)

| Question | real-sample graph | real-sample SQL | synthetic-1000 graph | synthetic-1000 SQL | synthetic-5000 graph | synthetic-5000 SQL | synthetic-20000 graph | synthetic-20000 SQL |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| b1_lookup | 4.8 / 76.5 | 4.7 / 69.6 | 6.2 / 12.7 | 10.1 / 17.1 | 8.5 / 44.8 | 12.7 / 27.4 | 9.3 / 49.1 | 13.7 / 25.4 |
| b2_failure_to_rtl | 5.5 / 9.8 | 6.2 / 9.3 | 5.5 / 10.1 | 8.7 / 13.9 | 5.4 / 15.7 | 7.9 / 17.5 | 5.0 / 9.3 | 7.6 / 13.4 |
| b3_correlate | 64.4 / 116.6 | 116.6 / 211.5 | 81.6 / 124.7 | 158.5 / 303.0 | 86.3 / 170.1 | 192.9 / 362.5 | 105.3 / 297.0 | 309.3 / 697.1 |
| b4_commit_impact | 8.0 / 446.8 | 49.9 / 444.4 | 15.9 / 152.7 | 290.7 / 416.6 | 58.6 / 2,186 | 158.5 / 2,054 | 37.0 / 981.2 | 398.2 / 1,274 |
| b5_regression | 991.5 / 2,320 | 3,879 / 4,804 | 126.5 / 314.4 | 558.4 / 2,607 | 795.3 / 1,632 | 6,233 / 16,331 | 6,077 / 15,568 | 22,739 / 61,419 |
| b6_evidence_trace | 696.2 / 1,177 | 943.9 / 1,155 | 14.4 / 34.9 | 30.3 / 49.9 | 13.3 / 69.3 | 27.6 / 96.1 | 18.3 / 101.1 | 42.4 / 100.4 |

#### Ingestion, storage and memory

| Dataset | Graph load (validated) | SQL insert + index | Snapshot JSON | SQLite file | Graph Python heap | SQLite pages |
|---|---:|---:|---:|---:|---:|---:|
| real-sample | 0.59 s | 0.06 s | 15.6 MB | 7.7 MB | 18.8 MB | 7.7 MB |
| synthetic-1000 | 0.14 s | 0.02 s | 5.5 MB | 2.2 MB | 7.1 MB | 2.2 MB |
| synthetic-5000 | 1.43 s | 0.09 s | 27.8 MB | 10.3 MB | 37.8 MB | 10.3 MB |
| synthetic-20000 | 7.35 s | 0.42 s | 110.9 MB | 40.7 MB | 150.4 MB | 40.7 MB |

#### Query code size

| Question | Graph lines | SQL lines | SQL statements | Recursive CTEs |
|---|---:|---:|---:|---:|
| b1_lookup | 6 | 4 | 1 | 0 |
| b2_failure_to_rtl | 12 | 15 | 3 | 0 |
| b3_correlate | 10 | 15 | 4 | 1 |
| b4_commit_impact | 21 | 26 | 7 | 1 |
| b5_regression | 32 | 25 | 3 | 3 |
| b6_evidence_trace | 13 | 12 | 3 | 0 |

#### Regression parameters

- real-sample: 96 of 646 failures have a baseline; b5 parameters are drawn from those
- synthetic-1000: 487 of 584 failures have a baseline; b5 parameters are drawn from those
- synthetic-5000: 2573 of 3071 failures have a baseline; b5 parameters are drawn from those
- synthetic-20000: 10490 of 12083 failures have a baseline; b5 parameters are drawn from those

## What the numbers say

- Single-hop lookups (b1, b2) are the same speed on both sides, within the
  spread. There is no case for a graph on those.
- Multi-hop questions (b3, b4, b5) are faster on the graph, and the gap grows
  with the walk: b5 regression, which walks commit ancestry twice, takes about a
  third to an eighth of the SQL time across the datasets. In SQL it needs three
  recursive CTEs.
- b6 on the real sample is slow on both sides because every real run reads the
  same few comparator files, so the answer is large (about 20 KB per call).
  That is a property of the data, not of either store.
- The graph costs more to load and to keep: on the 20,000-execution synthetic
  set, 7.4 s to load a validated snapshot against 0.4 s for SQL inserts, and
  about 150 MB of Python heap against 41 MB of SQLite pages. The snapshot
  file is about 2.7 times the SQLite file.
- Query code is about the same size. The graph code is plain loops; the SQL
  is shorter for simple questions and needs recursive CTEs for ancestry and
  containment.

So the graph earns its place for the multi-hop questions this engine is
for, and costs memory and load time. A store that needs to scale past a few
hundred thousand executions should be measured again before choosing.

## Limits of this comparison

- **Not your laptop.** Absolute numbers will differ on an i9-13900-class
  machine. Ratios are more likely to hold, but that is untested.
- **Python against C.** The graph is pure Python; SQLite's engine is C. That
  favours SQL on scans and the graph on pointer chasing.
- **Different memory instruments.** The graph figure is Python heap by
  `tracemalloc`; the SQL figure is database pages. Neither counts the other's
  overheads, so compare them only roughly.
- **Ingest does different work.** Loading the graph validates every node and
  edge (kinds, strengths, provenance); the SQL insert does not validate.
- **b5 is simpler than Q2.** The benchmark's regression picks the latest
  non-failing ancestor run by commit time (`committed_utc`), where the engine's
  Q2 picks the nearest by commit hops and compares sources. Both sides of the
  benchmark use the same rule, so the comparison is fair, but it times a
  simpler question than the engine answers.
- **b5 parameters** come only from failures that have a baseline (96 of 646
  in the real sample), so the slow path is timed, not the early exit.
- **Synthetic shape.** The generator's commit history, fan-out and failure
  rates are chosen, not measured. Real campaigns larger than the sample may
  look different.
- **One run.** No repeat runs on other days or machines.

## Reproducing

From the repository root, Python 3.10 or later, no extra packages:

```
python -m ava_graph.bench.run --out docs/graph/bench/raw --sample sample_graph.json
python -m ava_graph.bench.report docs/graph/bench/raw/<new file>.json
```

`sample_graph.json` is the real snapshot (saved with the Day 4 artifacts; see
REPRODUCING.md). Leave out `--sample` to run synthetic data only. On this
container the full run took about 3 minutes; expect similar or less on your
laptop. `--sizes 1000` gives a quick run in under 30 seconds.
