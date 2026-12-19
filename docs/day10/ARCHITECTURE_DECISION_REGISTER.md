# Architecture decision register

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

Earlier decisions (Days 3–9) are summarised; Day 10 decisions are in full. Status: accepted unless stated.

| ID | Decision | Why | Consequence |
|---|---|---|---|
| D3-01 | Evidence records are `ava-evidence/1.0`, sealed by a SHA-256 digest; integrity only | stdlib, checkable anywhere | no authenticity claim; signing is a later item |
| D3-02 | Outcome comes only from the observed exit status, never from a label | a label can lie | `UNVERIFIED` exists for asserted results |
| D4-01 | The graph is an in-process store with a JSON snapshot and journal, not a graph database | measured answers identical to SQL on four datasets; no server | single process, global lock |
| D4-02 | Edges carry strength (recorded, derived, inferred) and provenance | tiers can rest on what an edge is | annotation links stay "inferred" |
| D5-X7 | No new Atlassian Forge features before the Codegeist submission (M7) | hard external deadline | Forge-side work waits; AVA side continues |
| D6-01 | A regression needs a recorded passing baseline; weak or dirty passes carry caveats | an all-failing history proves nothing | the Ibex sample yields no regression |
| D7-01 | "confirmed" needs a reproduction (and a passing control for configuration causes) | one run is not isolation | most real conclusions are `strongly_supported` |
| D7-02 | Patches are validated in throwaway worktrees with a control run; refs are compared before and after | never touch the engineer's branches | validation is as good as the runner available |
| D8-01 | Campaigns need a named engineer's approval; the API has no run op | execution is an engineer's act | runs start from the CLI |
| D8-02 | Budgets never drop a mandatory test; the cut is reported, not applied | dropping coverage is a human decision | over-budget plans are flagged |
| D9-01 | Records are the source of truth; the graph is derived and repaired by reconcile | one direction of repair | graph loss is recoverable |
| D9-02 | Process limits and an environment allow-list are recorded as `isolation`, with `sandbox: false` | honest about what it is | untrusted RTL still needs a container (R1) |

## ADR-D10-01: one workflow module composes the existing engines

**Context.** Days 3–9 built engines that each worked alone; nothing ran them in order with shared state, and a failure in one stage was invisible to the next.
**Decision.** `ava_graph/workflow.py` runs sixteen stages in a fixed order with explicit dependencies, persists each stage's status, summary and error, and adds no analysis of its own.
**Alternatives.** A task queue (Celery, already in requirements but unused) — rejected: no measured need, more moving parts. Folding stages into the scheduler — rejected: mixes execution with analysis.
**Consequences.** One file to read to follow the whole flow; stages can be reset and re-run; a stage failure blocks its dependants visibly.

## ADR-D10-02: the engineering workspace lives in this repository; the Atlassian Forge app is left alone until after 22 December

**Context.** The brief asks Forge to become the primary workspace. The Atlassian app is a separate repository on the laptop with a submission due 22 December 12:00 PT, and D5-X7 forbids new Forge features before then. This environment cannot reach that repository.
**Decision.** Build a local, read-only workspace (`ava_graph/workspace.py`, `ava_graph/web/`) that uses the same panel functions (`forge.campaign_panel`, the debug panel data) and the same tokens as the graph API. Prepare the Forge-side change as a handoff for after the submission.
**Consequences.** The engineer can inspect everything today without touching the hackathon app. Two front ends exist until the Forge panels land; both read the same data, so they cannot disagree on facts. Revisit after 22 December.

## ADR-D10-03: the workspace is read-only; running and approving stay in the CLI

**Context.** A browser button that runs a campaign or validates a patch would be an unauthenticated-identity approval (tokens identify a role, not a person) and would need CSRF protection.
**Decision.** No write op in the workspace. Approvals are recorded by `workflow approve --by NAME`.
**Consequences.** Smaller attack surface; the engineer switches to a terminal to act. A write path needs per-person identity first (roadmap).

## ADR-D10-04: no new infrastructure

No database server, queue or service split. Files on disk, atomic writes, file locks. Revisit when a measured workload needs it (the Day 9 scalability assessment names the thresholds).

## ADR-D10-05: status vocabularies are mapped, not unified

Each layer keeps its states (outcome, validation, trust, campaign, patch, validation result, tier, stage). A single merged enum would rewrite every record and test since Day 3 and blur distinctions that matter (a COMPLETED campaign can hold failing tests). The mapping is in `FINAL_SYSTEM_ARCHITECTURE.md`.

## ADR-D10-06: synthetic demonstration data is labelled at every layer

`project.json` carries `data_kind`; the workspace shows a banner for synthetic projects; the generator's ground truth goes to `labels/`, which no stage reads; approvals in scripted tours are named `engineer:demo-tour`.

## ADR-D10-07: the workflow is an orchestration layer, exempt from the engine import guard

The workflow drives the synthetic fixture (its runner, its front end, its controlled changes), so it imports the fixture modules. It is listed in `intel/validation.ORCHESTRATION` and a test checks that it never reads `labels/`. Analysis engines remain guarded.

## ADR-D10-08: each workflow gets its own campaign id and report folder

The workflow id and objective statement are part of the plan objective, so two workflows on the same change get different campaign ids; reports are written under `reports/<workflow id>/` so earlier workflows stay inspectable.
