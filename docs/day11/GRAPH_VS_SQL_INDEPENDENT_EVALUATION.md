# Graph vs SQL independent evaluation (E3)

> Scope: synthetic generated graphs plus the Ibex sample graph (real Ibex/Spike traces with injected trace faults, 0 passing runs). This is a demo, not validation. There is no sandbox and no project isolation. Categories: synthetic controlled fixture; genuine project executions (Ibex sample).

**Command.** `python -m research.day11.exp_graphsql --out docs/day11/raw --sizes 1000 5000 20000 50000 --gen-seeds 11 12 --param-seed 1111 --reps 15 --sample sample_graph.json.gz`. Raw output is in `raw/e3_graphsql.json`. The run took 27 minutes, alone on the machine.

**What is compared.** The platform's in-process Python adjacency store (`GraphStore`) against a normalised SQLite schema with every join column indexed. Both sides hold the same facts, loaded from the same snapshot, and give identical answers to all six questions on every parameter set (checked before timing). Sides alternate order, over 15 rounds × 10 parameter sets. **This is not a graph database server**, and the result says nothing about Neo4j or a Postgres server.

## Query latency, median µs (SQL ÷ graph in brackets)

| Question (brief's query) | Ibex sample | 1k execs | 5k | 20k | 50k |
|---|---|---|---|---|---|
| b1 signature lookup | 8.6 / 10.6 (1.2) | 8.6 / 13.0 (1.5) | 9.0 / 13.4 (1.5) | 8.7 / 12.5 (1.4) | 11.6 / 16.8 (1.5) |
| b2 failure → test → module | 7.1 / 7.3 (**1.0**) | 5.9 / 9.4 (1.6) | 5.6 / 8.5 (1.5) | 6.9 / 10.8 (1.6) | 6.3 / 10.3 (1.7) |
| b3 multi-hop correlation | 68 / 132 (2.0) | 74 / 113 (1.5) | 105 / 248 (2.4) | 111 / 365 (3.3) | 134 / 762 (5.7) |
| b4 commit → files → modules → tests | 15 / 61 (3.9) | 88 / 358 (4.1) | 238 / 372 (1.6) | 465 / 1,126 (2.4) | 305 / 1,857 (6.1) |
| b5 regression baseline search | 1,520 / 3,867 (2.5) | 179 / 1,331 (7.4) | 1,476 / 12,899 (8.7) | 7,515 / 46,654 (6.2) | 16,252 / 124,531 (7.7) |
| b6 evidence → assessment trace | 1,215 / 975 (**0.8**) | 24 / 42 (1.7) | 34 / 48 (1.4) | 38 / 65 (1.7) | 30 / 60 (2.0) |

Each cell shows graph / SQL for generator seed 11. Seed 12 gives ratios within ±1.5 of these, and the full p10/p90 spreads are in the raw file.

## Everything else

| Measure, at 50k executions (239k nodes, 788k edges) | Graph store | SQLite |
|---|---|---|
| Load | 16.4 s (snapshot, validated) | 1.0 s (insert and index) |
| Storage | 278 MB JSON snapshot | 102 MB file |
| Memory | 369 MB Python heap | 102 MB database pages (different instrument) |
| Query code (6 questions) | 94 lines | 97 lines, 5 recursive CTEs |

## Findings

- **The in-process graph is faster per query: 1.3× to 9× on the synthetic graphs.** The gap grows with size for the multi-hop questions (b3 1.5× → 5.7×, b4 4× → 6×), and stays flat for one-hop lookups (b1 and b2, about 1.5×).
- **On the real Ibex sample, the evidence trace is faster in SQL (0.8×) and the one-hop question ties.** The sample has wide evidence fan-out (579 evidence nodes shared by 480 executions), which favours set-based joins.
- **SQL is far cheaper to hold and load:** 2.7× smaller on disk, about 3.6× less memory, and 16× faster to load.
- **Both sides slow badly on b5 at scale:** 16 ms against 125 ms at 50k. That is a query-design issue on both sides, not a storage choice.
- **There is no capability difference.** Every question was answered identically by roughly the same amount of code.

## What this means for the architecture

The graph store earns its place as a fast in-memory query layer, not as a capability. The defensible design is hybrid: SQLite (or any relational store) as the durable store, with an in-memory adjacency cache built from it for multi-hop questions. Day 9B already recommended keeping the graph as the internal schema rather than the headline, and this result supports that.

## Limits

- Python dict lookups against SQLite queries are not equal-effort engines. SQLite parses each statement per call here, without caching prepared statements, which inflates small-query times.
- There is no concurrent-writer test.
- The generator's graph shape is the author's guess at a verification history.
