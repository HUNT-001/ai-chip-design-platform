# Technical debt register and architecture review

## Architecture today (updated diagram)
```mermaid
flowchart LR
  subgraph untrusted
    RTL[RTL, testbenches, scripts]
    CL[API clients]
  end
  subgraph platform["Modular monolith (one Python codebase)"]
    AVA[AVA pipeline\nava_patched.py + AGENT_*]
    EV[Evidence kernel\nava_evidence: manifest, validate, trust]
    G[Graph store\nava_graph.store + ingest]
    IN[Intel\nhistory, root cause, clusters, recommend, debug, patch]
    CA[Campaigns\nrisk, planner, optimize, scheduler, adaptive]
    OPS[Ops\nreliability, reconcile, backup, health]
    API[Graph API\nroles, budgets, request ids]
  end
  F[Forge app\nseparate repo]
  RTL -->|runner subprocess, isolation option| EV
  AVA --> EV
  CA -->|records| EV
  EV -->|sealed records| G
  G --> IN --> CA
  OPS --- G
  OPS --- CA
  CL --> API --> IN
  API --> CA
  API -->|forge payloads| F
```
Package dependencies are one-way: `ava_evidence` imports nothing from `ava_graph`; `campaign` imports `intel`; `intel` never imports `campaign`. No circular imports at package level.

**Recommendation: stay a modular monolith.** Nothing measured needs service separation: the slowest op is 1.8 s at 8000 executions after the memo, and the limits found (global lock, in-memory graph) are fixed inside the process. The one boundary that should become a separate process is the **execution worker** (security, not scale).

## Register
Complexity is an **estimate** for one person.

| # | Issue | Severity | Component | Consequence | Recommended fix | Depends on | Complexity (estimate) |
|---|---|---|---|---|---|---|---|
| D1 | Untrusted RTL runs as the host user with network and file access | High | runners | a malicious testbench can read or send host data | container/VM worker per run (threat model boundary) | container runtime on the laptop | 2–3 days |
| D2 | AVA adapter runs without `isolation`; child inherits the full environment | High | `ava_evidence/ava_adapter.py` | tokens in the environment reach every tool | pass `isolation` with an env allow-list validated on the laptop | laptop run with Verilator/Spike | 2 h + laptop check |
| D3 | No default timeout on `run_and_record` | Medium | evidence kernel | a hung tool blocks its worker | default timeout per activity | D2 | 1 h |
| D4 | One global lock per API request | Medium | `api.py` | readers wait behind a slow plan | reader/writer lock or snapshot reads | none | 0.5 day |
| D5 | History queries scan every execution | Medium | `intel/history.py` | risk/plan grow faster than linearly | per-test history index maintained at ingest | none | 1 day |
| D6 | No project isolation inside a service | Medium | `api.py`, graph | one token sees every project in that graph | one service per project (document) or a project key | product decision | 0.5–2 days |
| D7 | Dependencies pinned without hashes; no CVE scan | Medium | packaging | supply-chain tampering goes unnoticed | `pip-compile --generate-hashes`, `pip-audit` in CI | none | 2 h |
| D8 | Digests and chains are not signed | Medium | evidence, audit | a writer with file access can rewrite history | anchor chain heads outside the directory or sign them | key management | 1 day |
| D9 | `MemoryError` exits 1 and reads as a fail | Medium | exit semantics | resource exhaustion reported as a design bug | tool-specific exit semantics; detect limit hits | D2 | 0.5 day |
| D10 | Two orchestration paths (AVA pipeline vs campaign scheduler) | Medium | orchestration | duplicated lifecycle logic | make the AVA pipeline a campaign runner | D1 | 2 days |
| D11 | Audit-log append and state read are linear in log length | Low | `intel/patch.py` log | slow only for very long logs | cache the head, or append without a full read | none | 2 h |
| D12 | Backups leave out run directories (artifacts) | Low | `ops.backup` | restored records ingest with lower trust | include run dirs, with a size cap | storage budget | 2 h |
| D13 | `wsgiref` server: single-threaded, no TLS | Low (local only) | `serve` | a slow client holds the service | keep local; put a real server in front if networked | D4 | 0.5 day |
| D14 | `ava_patched.py` is 4,810 lines with 73 `_try_import` uses | Low | AVA | hard to test the verdict path; import 0.11 s measured | split by agent once D10 lands | D10 | 2 days |
| D15 | Teamwork Graph integration designed, not built | Low | Forge | none until Forge needs it | after M7 | Forge | open |
| D16 | No retention policy for records and run directories | Low | storage | unbounded growth | keep records, archive artifacts after N days | D12 | 2 h |
