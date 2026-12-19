# Security audit report

Checked against `main` `b7568d7f`; fixes are on `feat/day9-reliability`. Each finding says whether it is **verified** (a test shows the control works), **partial**, a **design recommendation**, or an **unresolved risk**.

## Findings fixed on this branch (red test first, then the fix)
| # | Finding | Evidence | Fix | Status |
|---|---|---|---|---|
| S1 | A recorded run passed the whole host environment, tokens and cloud keys included, to the command it ran, with no limits | `test_isolated_run_does_not_pass_host_secrets_and_records_the_limits` failed on main | `run_and_record(isolation=...)`: allow-listed env, CPU/memory/file-size limits on POSIX, recorded in `execution.isolation`; the fixture runner uses it | Verified for the fixture runner. Default (no `isolation`) is unchanged, so the AVA adapter still inherits the environment (unresolved risk R1). |
| S2 | A deeply nested JSON body raised `RecursionError` out of the WSGI app | `test_deeply_nested_request_is_rejected_not_crashing` failed on main | catch it; reject depth > 32 | Verified |
| S3 | Bad tokens were never rate-limited, so a client could guess tokens without limit | `test_repeated_bad_tokens_from_one_client_are_rate_limited` failed on main | 20 failed sign-ins a minute per client address, then 429; other clients unaffected; memory bounded | Verified |
| S4 | A run killed by a signal (crash, OOM killer, limit) was recorded as a test **fail** under posix exit semantics | `test_cpu_exhaustion_is_stopped_by_the_limit_and_recorded` failed on this branch before the fix | negative exit status is `error` (no verdict) | Verified |
| S5 | A record edited after sealing could still be counted as a verdict by the scheduler | `test_tampered_record_is_not_counted_as_a_verdict` failed on main | digest checked before an outcome counts; class `evidence_validation_failure` | Verified |

## Attack surfaces reviewed
| Surface | What I found | Status |
|---|---|---|
| Authentication | sha256-hashed tokens, constant-time compare, tokens from a file, one-off token for `query` | Verified (plus S3) |
| Authorisation | three roles; decisions (patch, campaign) admin-only; no op runs tests or applies patches | Verified by Day 7/8 tests and Day 9 demo |
| Project isolation | none inside one service; one graph per service | Unresolved R2: run one service per project, or add a project key to every node and op |
| API endpoints | regex-checked ids and paths, 4 MB cap, query budgets, pagination | Verified; plus S2 |
| Uploaded RTL and artifacts | content-addressed; paths checked with `resolve_inside`; ingest root containment | Verified by existing tests |
| Simulation execution | argv lists, no `shell=True` anywhere in `ava_graph`/`ava_evidence`; timeouts optional | Partial: `run_and_record` has no default timeout (R3) |
| External tools | `git` with hooks disabled for patches; Verilator lint on patched HDL | Partial: lint runs on untrusted HDL with host privileges |
| Shell construction | handoff script quotes paths; shell characters refused in patch paths (#226) | Verified |
| File handling | atomic writes for records, results, snapshots; torn tails handled | Verified (Day 9) |
| Artifact storage | local files; no encryption at rest | Design recommendation |
| Database / graph queries | in-memory graph, no query language, so no injection; per-request budgets | Verified |
| Secrets | none found in the repo (searched for common token patterns); records hold platform facts only, never env vars | Verified for records; S1 for child processes |
| Dependencies | pinned versions in `requirements.txt`, no hashes, no lockfile, no CVE scan | Unresolved R4 |
| Logging and audit | per-request audit with token hash prefix, args digest, request id; events carry ids only | Verified; logs never include record bodies |
| Generated patches | isolated worktree, protected paths, approval state machine | Verified by Day 7 tests |
| Workers and queues | one run per campaign (lock), audit appends serialised | Verified (Day 9); no worker isolation (R1) |

## Unresolved risks
- **R1** Untrusted RTL still runs as the host user with network and file-system access. Needs the worker boundary in `SECURITY_THREAT_MODEL.md`.
- **R2** No project isolation inside a service.
- **R3** No default timeout on recorded runs; a hung tool blocks its worker until someone kills it.
- **R4** Dependencies are not hash-pinned or scanned.
- **R5** Audit chains and digests are tamper-evident, not signed; anyone who can write the campaign directory can rewrite a whole chain.
- **R6** The bundled server is `wsgiref` (single-threaded, no TLS); a slow client holds it. Fine on 127.0.0.1, not for a network.
- **R7** Python's `MemoryError` under a memory limit exits with status 1, which posix semantics read as a test fail. Only tool-specific exit semantics can tell resource exhaustion from a failure.
