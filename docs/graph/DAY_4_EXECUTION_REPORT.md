# Day 4 execution report

## Where the work ran

All of it ran in a Linux cloud container (4 CPUs, Python 3.13.18, SQLite
3.45.1, Node 22.23.5), in a git worktree of this repository on a local branch
`feat/verification-graph` from `main` at 0f4fab9. Nothing ran on your laptop.
Nothing was pushed. No simulator or FPGA was run: the Ibex data is the
round-1 recording already in `validation/ibex/fixtures`, replayed through the
comparator.

External checkouts, read only:

- lowRISC/ibex at 041098fe (the commit pinned in `validation/ibex/PROVENANCE.md`),
  for its RTL
- HUNT-001/ava-triage-forge at 26ff117, to run its `triage.js` for the
  contract golden file. Not changed

## Existing files

No existing file in the repository was modified, moved or deleted. Every
file below is new. AVA (`ava_evidence`) and AGENT_D are imported and called,
not changed, so their behaviour and tests are as before.

## Files created (86)

Package `ava_graph/` (24 files, about 4,500 lines, standard library only):

| File | Purpose |
|---|---|
| `__init__.py`, `ingest/__init__.py`, `bench/__init__.py`, `sample/__init__.py` | package markers (empty) |
| `schema.py` | node and edge kinds, ids, strengths, provenance rules |
| `store.py` | in-memory graph, snapshot and journal |
| `signature.py` | Forge's bug signature, in Python |
| `ingest/records.py` | sealed AVA records through Day 3 validation and assessment |
| `ingest/git.py` | commits, parents, changed files; linking source copies to git by hash |
| `ingest/rtl.py` | modules and instances from Verilog and SystemVerilog |
| `ingest/design.py` | Ibex instruction-to-module annotation (inferred) and the known-defect table |
| `pipeline.py` | build and update |
| `queries.py` | Q0 to Q5 and evidence trace |
| `rootcause.py` | the 12-part report |
| `forge.py` | Forge contract adapter |
| `api.py` | service, roles, limits, audit log, WSGI |
| `audit.py` | consistency and safety audit |
| `__main__.py` | `python -m ava_graph` commands |
| `sample/ibex_campaign.py` | builds the real sample campaign |
| `bench/generator.py` | SYNTHETIC graphs, labelled as such |
| `bench/relational.py`, `bench/graphq.py` | the six benchmark questions in SQL and on the graph |
| `bench/run.py`, `bench/report.py` | benchmark harness and table generator |

Tests (9 files): `tests/graph_helpers.py` and `tests/test_graph_{schema_store,
ingest, queries, forge_contract, bench, api, audit, cli}.py`.

Test fixtures (29 files) in `tests/fixtures/forge_contract/`: `README.md`,
`golden.json`, `make_golden.mjs`, and 26 reports (4 copied unchanged from
Forge, 18 from the sample campaign, 4 malformed ones written by hand).

Documents (13 files) in `docs/graph/`: `README.md`,
`DAY_4_READINESS_REPORT.md`, `VERIFICATION_GRAPH_SCHEMA.md`,
`GRAPH_INGESTION_IMPLEMENTATION.md`, `MULTI_HOP_QUERY_DESIGN.md`,
`ROOT_CAUSE_ENGINE.md`, `GRAPH_VS_SQL_BENCHMARK.md`,
`FORGE_GRAPH_INTEGRATION.md`, `GRAPH_INTELLIGENCE_API.md`,
`GRAPH_SECURITY_AUDIT.md`, `DAY_4_TEST_REPORT.md`, this file and
`REPRODUCING.md`.

Data (11 files):

- `docs/graph/bench/raw/bench_cloud-container_2026-12-16T165421Z.json`: every
  benchmark timing, raw
- `docs/graph/sample/`: `campaign.json` (what ran), `build_report.json`,
  `stats.json`, `audit.json`, five query outputs, and `make_sample_outputs.py`
  that regenerates them

Saved outside the repository, in the Day 4 project files
(`ai-chip-design-platform/day4/`), because they are large: the real sample
graph (`sample_graph.json.gz`, 3.2 MB, 15.6 MB unzipped) and the whole
campaign with its traces (`campaign_records.tar.gz`, 30 MB, 556 MB unpacked),
with a `SHA256SUMS` file. The traces are kept because ingest re-hashes every
artifact a record names.

## What is real and what is synthetic

| Data | Real or synthetic |
|---|---|
| Sample campaign, 480 executions at 6 revisions | real runs of this repository's comparator on real Ibex/Spike traces, each with one injected trace fault. The faults are synthetic by design; no failure is an RTL bug |
| Sample graph | real: built from those records, this repository's git history, its RTL and Ibex's |
| Benchmark `real-sample` | real graph |
| Benchmark `synthetic-*` | SYNTHETIC, every node marked `synthetic: true` |
| Test scenarios in `tests/graph_helpers.py` | small git repositories and AVA records made by the tests, run for real through `ava_evidence` |
| Forge golden file | real output of Forge's own code |

## What ran (all here)

| What | Result |
|---|---|
| Graph tests | 133 passed, 1 skipped (live Forge test, which passes when Node and the Forge checkout are given; it did) |
| Full repository suite | see DAY_4_TEST_REPORT.md |
| Sample campaign | 480 executions, about 2 minutes |
| Graph build | 14,289 nodes, 43,372 edges, about 4 s; rebuilt from the CLI, identical to the saved graph |
| Audit of the sample | 0 errors, 3 warnings (large nodes) |
| Benchmark | 4 datasets, 150 timings per side for each of 6 questions, answers identical |

## Not done, and why

- **Laptop runs.** Benchmark numbers are from the container, not your
  laptop. REPRODUCING.md has the commands.
- **RTL bug data.** `validation/ibex/run_rtl_bugs.sh` (#217) has still not
  run on a simulator, so the graph has no failure caused by a real RTL change
  yet. When it runs, its records go in with `python -m ava_graph update`.
- **Forge change.** The missing contract (no record digest or commit in the
  webtrigger) is described in FORGE_GRAPH_INTEGRATION.md. Changing Forge is
  your call and a separate repository.
- **A web framework.** The API is standard-library WSGI on purpose; FastAPI
  is listed as not yet implemented in `requirements.txt`, and I did not add
  it.
