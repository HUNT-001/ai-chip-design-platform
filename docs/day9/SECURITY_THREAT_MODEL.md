# Security threat model

Scope: the platform in this repository (AVA pipeline, evidence kernel, graph service, intel, campaigns) as it runs today: one person's laptop or a CI runner, a local graph service bound to 127.0.0.1, and the Forge app reached through its webtrigger. A completed review does not make the platform secure against every threat.

## Assets
Sealed execution records and their artifacts (the evidence), trust assessments, campaign plans and audit logs, the graph snapshot, API tokens, the source repository, and the user's machine.

## Trust boundaries
```
 untrusted inputs                       platform process                         outputs
 ───────────────                        ────────────────                         ───────
 RTL, testbenches, scripts  ──► [B1] runner subprocess (simulator, sim.py) ──► records/artifacts
 API clients (token)        ──► [B2] graph service (wsgi, roles, budgets)  ──► JSON answers
 records submitted to ingest──► [B3] validate + trust.assess              ──► graph (derived)
 patch proposals            ──► [B4] isolated worktree, path checks        ──► patch.diff, handoff script
 campaign files on disk     ──► [B5] load(): plan digest + audit hash chain
 dependencies (pip)         ──► [B6] import time
 Forge webtrigger           ──► [B7] Forge app (separate repo)
```

## Threat actors and what stops them today
| Actor | Goal | Boundary | Control today | Status |
|---|---|---|---|---|
| Malicious RTL or testbench author | run code on the host, read secrets | B1 | argv lists, no shell; Day 9 `isolation`: allow-listed env, CPU/memory/file-size limits | **Partial.** Not a sandbox: file system and network are open. |
| Compromised verification script | same as above; fake a pass | B1, B3 | outcome from exit status only, never from output; digest checked before a result counts | Partial (as above for host access); verdict faking blocked |
| Malicious dependency | code execution at import | B6 | pinned versions | **Gap:** no hashes or lockfile |
| Unauthorised project member | approve campaigns, decide patches | B2 | roles reader < ingester < admin; admin-only decisions; audit log per request | Verified by tests |
| Compromised worker | forge evidence or results | B3, B5 | record digests, trust assessment, hash-chained audit | Partial: digests are not signatures; a writer with file access can rewrite a whole chain |
| Malicious API client | guess tokens, crash or exhaust the service | B2 | constant-time token check; Day 9: per-client limit on failed sign-ins, depth limit on JSON; graph query budgets; 4 MB request cap | Verified by tests; single-threaded server can be held by a slow client |
| Cross-project reader | read another project's artifacts | B2 | one service per graph; no project field | **Gap by design:** isolation is per service instance, not per project |
| Evidence manipulator | turn a fail into a pass, or a skip into a pass | B3, B5 | digest mismatch quarantines; trust rules; audit chain verification | Verified by tests |

## Untrusted execution: the boundary we need
Running a process in a separate directory is not a sandbox, and Day 9 does not claim one. The fixture runner now gets an allow-listed environment and resource limits, recorded in each record as `execution.isolation` with `sandbox: false`.

The required boundary for real RTL:
1. A separate worker (container or VM) per run, with no network, a read-only bind of the inputs, a fresh writable output directory, and no host credentials.
2. Limits on CPU time, memory, processes and output size; a wall-clock timeout on every run.
3. Only allow-listed tools on PATH, at recorded versions.
4. The worker returns only the output directory; the host hashes every artifact itself and seals the record.
5. The host never executes anything produced by the run.

This cannot be demonstrated here (no container runtime). It is Day 10 backlog item 1; the runner interface (`external=True` needs `allow_external` in the approval) already gates it.
