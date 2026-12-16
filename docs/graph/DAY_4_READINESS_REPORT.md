# Day 4 readiness report

Written before any Day 4 code, from the repository at `main` 0f4fab9 (the Day 3
merge, PR #219) and the two related repositories I keep separately.

## What exists

| Area | State at 0f4fab9 | Used by Day 4 |
|---|---|---|
| Day 3 evidence engine (`ava_evidence/`) | merged in #219: sealed execution records, `validate`, `trust.assess`, store, bundles | yes: every execution enters the graph through `validate` and `trust.assess` |
| VOE intake (`voe/evidence_intake.py`) | merged in #219; records cite other records through `evidence_refs` | yes: `evidence_refs` become `EXECUTION_CITES_EXECUTION` edges |
| Comparator (`AGENT_D/compare_commitlogs.py`) | writes `bug_report.json` with typed mismatches | yes: mismatches become `Failure` nodes |
| `AGENT_H/knowledge_graph.py` | a SQLite bug-deduplication store (schema 2.1.0) used by `ava_patched.py` | no: left untouched; the graph is a new package beside it |
| Day 2 deliverables | never produced (the Day 3 docs already say so) | no |
| Issue #161 | fixed in PR #220 (open, CI green, not merged at the time of writing) | no dependency |
| Web API in this repo | none; `requirements.txt` lists FastAPI as "not yet implemented" | the Day 4 service is stdlib WSGI, so nothing new is installed |
| Forge app (HUNT-001/ava-triage-forge) | separate repository, commit 26ff117; one inbound webtrigger `ava-ingest` | read only, for the contract test |
| ava-relate-graph (HUNT-001) | separate hackathon project on the Relate graph service, commit efd5a99 | no: it needs the Relate service; ideas only |
| RTL | Ibex is fetched separately (`validation/ibex`), plus HDL under `voe_ibex/`, `AGENT_B/examples/` and others | yes: parsed for modules and instances |
| Real failing runs | none on RTL: no simulator has run here, and `run_rtl_bugs.sh` (#217) is still unrun | the sample is a real comparator campaign on fault-injected traces, labelled as such |

## Decisions taken before starting

1. **A new package, `ava_graph/`, with no new dependencies.** The repo has no
   graph database, and the brief asks for no unrequested installs. An in-memory
   property graph with JSON snapshots and an append-only journal is enough at
   the sizes measured (up to 75k nodes), and the benchmark compares it with
   SQLite, which ships with Python.
2. **Records are the only way in for executions.** The graph never trusts a
   run that `ava_evidence.validate` calls INVALID; it quarantines it. An
   execution's trust is the Day 3 assessment, copied, never recomputed.
3. **Strength on every edge.** recorded / derived / inferred, with provenance,
   so a query can always say how strong each step of an answer is.
4. **The sample data is real but is not an RTL bug.** It is the AGENT_D
   comparator run at six revisions of this repository on Ibex/Spike traces with
   injected faults. Every failure in it is labelled an injected trace fault.
5. **Forge is not changed.** Its contract is tested by running its own code.

## Risks found up front

- No test in the real campaign ever passes (the Ibex text trace lacks CSR,
  privilege and trap fields, so the base comparison is honestly *incomplete*).
  A regression question therefore needs `incomplete` accepted as a baseline,
  and its answer then carries INCOMPLETE authority. The engine says so.
- 16 HDL files define a module called `ibex_alu` (copies under `voe_ibex/`
  and formal setups). Module lookups must take a repository and path, and an
  ambiguous name must be an error that lists the choices.
- The Forge webtrigger takes a bare `bug_report.json` with no record, digest
  or commit. Such a report cannot become an execution in the graph. This is a
  missing contract, documented in FORGE_GRAPH_INTEGRATION.md.
