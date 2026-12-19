# Query benchmark dataset specification (E3)

> Scope: synthetic graphs plus one Ibex sample with no passing runs. This is a demo, not validation. There is no sandbox and no project isolation.

## Logical dataset (shared by both sides)

One `GraphStore` snapshot (`ava-graph/1.0` schema) is converted by `ava_graph.bench.relational.rows` into these tables: commits, commit_parent, files, commit_file, modules, module_dep, tests, executions, evidence, exec_evidence, evidence_file, failures, failure_module. Every primary key, foreign key and lookup column is indexed. The SQL side reads nothing the graph doesn't hold.

## Datasets

| Name | Source | Nodes / edges | Category |
|---|---|---|---|
| ibex-sample | Day 4 sample graph, sha256 `1c389cd4…77ec74` | 14,289 / 43,372 | Genuine project executions: Ibex/Spike traces with injected trace faults, 0 passing runs |
| synthetic-N-gS | `ava_graph.bench.generator.make(N, seed=S)`, N ∈ {1000, 5000, 20000, 50000}, S ∈ {11, 12} | 4.8k/15.7k up to 239k/788k | Synthetic controlled fixture |

`generator.sizes_for(N)` fixes the counts of commits, files, modules, tests and failures per execution count. The exact counts are stored with each dataset in `raw/e3_graphsql.json`.

## Questions (identical semantics on both sides)

| Id | Question | Brief's queries it covers |
|---|---|---|
| b1 | executions with failures of a given signature | (extra) signature lookup |
| b2 | one failure → its execution, test, revision, files read, modules | execution → test → module; failure → affected modules |
| b3 | up to 20 failures → shared upstream modules within depth 3 | historical regression correlation; multi-hop investigation |
| b4 | commit → changed files → modules → dependants (depth 3) → tests that read them | commit → files → dependent tests; RTL impact |
| b5 | failure → nearest earlier passing run of the same test and the commits between | root-cause evidence retrieval |
| b6 | execution → evidence read and produced → files → assessment | evidence → assessment traceability |

## Parameters and protocol

Parameter seed 1111 picks 10 parameter sets per question. For b5, sets are taken from failures that have a baseline where possible. For each set, the answers on both sides are compared as canonical JSON, and the run stops on any difference. Timing: a warm-up, then 15 rounds × 10 sets per side, with the side order alternating each round. The output reports median, p10, p90 and min/max in µs. Ingest is the median of 3. Storage is the snapshot JSON bytes against the SQLite file bytes. Memory is the tracemalloc peak for the graph against page_size × page_count for SQLite (different instruments, stated in the output).
