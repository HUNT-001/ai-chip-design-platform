# Architecture

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

The release-candidate architecture is described in [`docs/day10/FINAL_SYSTEM_ARCHITECTURE.md`](docs/day10/FINAL_SYSTEM_ARCHITECTURE.md), with the data flow in [`FINAL_PLATFORM_DATA_FLOW.md`](docs/day10/FINAL_PLATFORM_DATA_FLOW.md) and the decisions in [`ARCHITECTURE_DECISION_REGISTER.md`](docs/day10/ARCHITECTURE_DECISION_REGISTER.md).

In one paragraph: AVA (`ava_patched.py`, agents A–L) runs tandem RTL/ISS verification. Every run becomes a sealed `ava-evidence/1.0` record (`ava_evidence/`), which is validated and given a trust state. Records are ingested into a verification graph (`ava_graph/`) that links executions to tests, revisions, source files, modules, failures and evidence. On the graph, `ava_graph/intel/` finds regressions, clusters failures, grades root-cause hypotheses, recommends tests, and proposes and validates patches in isolated worktrees; `ava_graph/campaign/` assesses risk, plans campaigns and schedules them after an engineer approves. `ava_graph/workflow.py` runs all of this in sixteen stages with explicit states, and `ava_graph/workspace.py` shows it read-only in a browser. Records are the source of truth; the graph and reports are derived and can be rebuilt.

```
AVA run ─► sealed record ─► validate + trust ─► graph ─► regression / root cause / recommend
                │                                   │                  │
         campaign audit                       risk + plan ◄──────── patch + validation
                └────────────── workflow (16 stages) ─────► workspace (read-only)
```

The earlier architecture review is in [`docs/ADR-001_architecture_review.md`](docs/ADR-001_architecture_review.md).
