# Release security assessment

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

Scope: `main` at `0f6d226b` plus the Day 10 branch. Builds on `docs/day9/SECURITY_AUDIT_REPORT.md` and `SECURITY_THREAT_MODEL.md`. A checklist being complete does not make the platform production-secure, and it is not: the release candidate is for a single engineer or a trusted team on one machine.

Severity is for the release as scoped (local, trusted users). Where severity changes for an external release, the "Release impact" column says so.

## Findings

| # | Sev. | Component | Scenario | Evidence | Consequence | Existing mitigation | Remediation | Release impact |
|---|---|---|---|---|---|---|---|---|
| F1 | **Critical** for untrusted input; High here | runner (`run_and_record`), patch validation, Verilator lint | a malicious RTL file, testbench or patch runs code during simulation or elaboration | `execution.isolation` records `filesystem: not restricted`, `network: not restricted`, `sandbox: false` (Day 9 S1) | full access to the engineer's files, keys and network | env allow-list and CPU/memory/file limits (fixture runner); patch paths refuse shell characters | container worker: `--network none --read-only`, fresh output volume, behind `allow_external` (Day 10 backlog item 2) | **blocks any release that accepts RTL from outside the team** |
| F2 | High | graph API, workspace | one token reads every project in a service or workspace | no project key on nodes or ops (Day 9 R2) | data of one project visible to another project's user | one service per project | per-project tokens or a project key checked on every op | blocks multi-team use |
| F3 | High | approvals (`workflow approve`, `campaign approve`) | anyone at the terminal types any name | approvals record a free-text name | approval records are not proof of who approved | CLI is local; audit chain shows when | per-person identity (OS user or signed approval) | blocks any claim of sign-off |
| F4 | Medium | `serve`, `workspace` | traffic beyond the machine is plain HTTP | wsgiref has no TLS; `--allow-remote` needed to bind elsewhere | token theft on a network | 127.0.0.1 by default, refusal without the flag | TLS proxy in front, or keep local | keep local |
| F5 | Medium | `serve`, `workspace` | a slow or large request stalls the only thread | wsgiref is single-threaded (Day 9 R6) | denial of service of the local tool | 4 MB cap, depth 32, rate limits | a threaded server behind a proxy | none for local use |
| F6 | Medium | `run_and_record` | a hung tool runs forever when no timeout is passed | `timeout: Optional[float] = None` in `ava_evidence/manifest.py` (R3) | stuck campaign until recovered | fixture runner passes 120 s; scheduler run lock with stale detection; CPU limit when `isolation` is used | a default timeout in the AVA adapter | none for the demo |
| F7 | Medium | dependencies | a compromised package version | `requirements.txt` pins versions, no hashes, no audit (R4) | supply-chain risk on install | the demo and graph code use the standard library only | hash-pinned requirements and `pip-audit` in CI | none for the demo |
| F8 | Medium | evidence | an attacker with write access edits a record and recomputes its digest | digests are unsigned SHA-256 (R5) | integrity check passes on a forged record | file permissions; audit chains | signing (keyless or a project key) | blocks any authenticity claim |
| F9 | Low | `Makefile` `push` target | `make push` stages everything (`git add -A`) and pushes to `main` | Makefile | unreviewed files, secrets included, reach the public repository | interactive commit message | remove the target or make it push a branch | none; recommend removing |
| F10 | Low | workspace view | absolute run directory paths appear in campaign results | `results.json` `run_dir` | local path disclosure to a token holder | local only | relative paths in the view | none |
| F11 | Low | `demo setup` | the demo reader token is printed to stdout | by design, shown once | token in terminal scrollback | only its hash is stored; reader role only | none needed | none |
| F12 | Low | runner | memory exhaustion exits 1 and reads as a test fail | Day 9 R7 | a resource problem shown as a design bug | signal exits are `error` | tool-specific exit semantics and limit-hit detection | none |
| F13 | Info | workspace | — | CSP `default-src 'self'`, `nosniff`, `X-Frame-Options: DENY`, `no-store`; data written with `textContent` only (tested); no external assets | — | — | — | — |
| F14 | Info | workspace `/api/graph` | an unauthenticated caller learned whether an op or project existed before auth | found while writing the API reference | minor information disclosure | — | fixed on this branch: authenticate first | fixed |

## Review list

| Area | State | Evidence |
|---|---|---|
| Authentication | tokens hashed, constant-time compare, failed sign-in limit | test_day9, test_day10 |
| Authorisation | three roles; workspace forwards reader ops only and refuses admin ops for any token | test_day10 |
| Project isolation | none (F2) | — |
| Secret management | no secrets in records or the repo; child processes get an allow-listed env when `isolation` is used | Day 9 S1 |
| Untrusted RTL execution | not isolated (F1) | — |
| Command execution safety | argv lists, no `shell=True` in `ava_graph`/`ava_evidence`, git hooks disabled for patches | Day 7, Day 9 |
| Artifact access | paths checked with `resolve_inside`; ingest root containment | Day 4 tests |
| File handling | atomic writes, locks, torn-tail handling; `demo clean` deletes only a workspace | test_day9, test_day10 |
| Database security | files; no server | — |
| Graph query safety | no query language; per-request budgets | Day 4 |
| Patch isolation | throwaway worktrees, refs compared before and after (unchanged in every run) | test_day10, Day 7 |
| Audit logging | API audit lines with token hash prefix and args digest; campaign and patch hash chains | Day 7–9 |
| Resource limits | process limits when `isolation` is passed; request limits | Day 9 |
| Dependency security | not checked (F7) | — |
| Error exposure | no tracebacks to callers; request ids instead | test_day9 |
