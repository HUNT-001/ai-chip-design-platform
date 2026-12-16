# Verification graph (Day 4)

`ava_graph` turns sealed AVA execution records, this repository's git history
and the RTL into one graph, and answers questions that cross them: which RTL
a failure could involve, what changed since the test last passed, what a set
of failures shares, and what the evidence does and does not support as a
root cause. It is pure Python standard library and adds no dependency.

## Documents

| Document | What it covers |
|---|---|
| [DAY_4_READINESS_REPORT.md](DAY_4_READINESS_REPORT.md) | what existed before Day 4, decisions, risks |
| [VERIFICATION_GRAPH_SCHEMA.md](VERIFICATION_GRAPH_SCHEMA.md) | node and edge kinds, ids, strengths, provenance |
| [GRAPH_INGESTION_IMPLEMENTATION.md](GRAPH_INGESTION_IMPLEMENTATION.md) | how records, git and RTL get in, and the real-run numbers |
| [MULTI_HOP_QUERY_DESIGN.md](MULTI_HOP_QUERY_DESIGN.md) | the queries, confirmed vs inferred, authority |
| [ROOT_CAUSE_ENGINE.md](ROOT_CAUSE_ENGINE.md) | the 12-part report, ranking, verdict |
| [GRAPH_VS_SQL_BENCHMARK.md](GRAPH_VS_SQL_BENCHMARK.md) | measured comparison with SQLite, and its limits |
| [FORGE_GRAPH_INTEGRATION.md](FORGE_GRAPH_INTEGRATION.md) | the Forge contract, the adapter, the missing piece |
| [GRAPH_INTELLIGENCE_API.md](GRAPH_INTELLIGENCE_API.md) | operations, roles, limits, errors, audit log |
| [GRAPH_SECURITY_AUDIT.md](GRAPH_SECURITY_AUDIT.md) | threats, controls, tests, known gaps |
| [DAY_4_TEST_REPORT.md](DAY_4_TEST_REPORT.md) | what was run, with counts |
| [DAY_4_EXECUTION_REPORT.md](DAY_4_EXECUTION_REPORT.md) | every file, what ran where, what is synthetic |
| [REPRODUCING.md](REPRODUCING.md) | commands for your laptop |

## Architecture

```mermaid
flowchart LR
  subgraph Sources
    R[AVA execution records<br/>sealed, Day 3]
    G[git history]
    H[RTL: this repo + Ibex]
    A[design annotation<br/>instruction to module]
    D[known defect table]
  end
  subgraph Ingest
    V[ava_evidence.validate<br/>+ trust.assess]
    IR[ingest.records]
    IG[ingest.git]
    IH[ingest.rtl]
    ID[ingest.design]
  end
  R --> V --> IR
  G --> IG
  H --> IH
  A --> ID
  D --> ID
  IR & IG & IH & ID --> S[(GraphStore<br/>snapshot + journal)]
  S --> Q[queries<br/>Q0 to Q5]
  Q --> RC[rootcause<br/>12-part report]
  S --> AU[audit]
  Q & RC --> API[GraphService<br/>roles, limits, audit log]
  API --> CLI[python -m ava_graph]
  API --> W[WSGI on 127.0.0.1]
  Q & RC --> F[forge adapter] -.same signature.-> J[AVA Triage for Jira]
```

```mermaid
flowchart LR
  F[Failure] -->|occurs in| X[Execution]
  B[Bug signature] -->|associated with| F
  X -->|runs| T[Test]
  X -->|at| Rv[Revision] -->|of| C[Commit]
  C -->|child of| C2[Commit]
  C -->|modifies| SF[SourceFile]
  SF -->|contains| M[Module]
  M -->|depends on| M2[Module]
  X -->|reads / produces| E[Evidence]
  E -->|copy of| SF
  As[Assessment] -->|of| X
  E -->|supports| As
  F -.inferred.-> M
```

Solid edges are recorded or derived from a record or git. The dotted edge is
inferred from the design annotation and is always reported as such.

## In one paragraph

Every fact has provenance and a strength. Only records that pass Day 3
validation enter, and an execution's trust is its Day 3 assessment's. Every
answer reports the weakest trust it rests on and keeps confirmed facts apart
from inferred ones. On the real Ibex campaign the regression query finds the
commit that actually changed the comparator, and the root-cause report still
refuses to call it established, because the baseline runs are incomplete.
