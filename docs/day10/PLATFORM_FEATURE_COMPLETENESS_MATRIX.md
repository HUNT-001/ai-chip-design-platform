# Platform feature completeness matrix

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

A component counts as present only if code exists and a test that ran here exercises it. A design document alone counts as nothing. "Synthetic" means the tinysoc-c fixture: synthetic design, Python reference simulator, real processes with sealed records.

Release status values are those of `FINAL_PLATFORM_STATUS_MATRIX.md`; READY_FOR_DEMONSTRATION means demo-ready only, not validated.

## AVA

| Feature | Implementation | Entry points | Depends on | Tests | Limits | Status |
|---|---|---|---|---|---|---|
| Campaign management | `ava_graph/campaign/scheduler.py` (states, approval, audit chain, recover/resume) | `python -m ava_graph campaign`, `workflow` | ava_evidence | test_day8, test_day9, test_day10 | fixture runner only here | FUNCTIONAL_BUT_LIMITED |
| Test orchestration | scheduler stages, dependencies, resource pool, retries, adaptive rules | as above | catalog JSON | test_day8 | no external runner in this environment | FUNCTIONAL_BUT_LIMITED |
| RISC-V workflow | `ava_patched.py`, AGENT_A–L, `validation/ibex/` | `python ava_patched.py`, `run_rtl_bugs.sh` | Verilator, Spike | pure-Python suites, CI smoke | no simulator run here; #217 unrun | EXPERIMENTAL |
| Execution lifecycle | `ava_evidence.manifest.run_and_record` (+ `isolation` limits) | API, CLI, scheduler | — | test_evidence_*, test_day9 | process limits, not a sandbox | FUNCTIONAL_BUT_LIMITED |
| Failure reporting | failure classes (`reliability.py`), bug_report.json, workflow stage errors | — | — | test_day9, test_day10 | — | READY_FOR_DEMONSTRATION |

## VOE and trust

| Feature | Implementation | Entry points | Tests | Limits | Status |
|---|---|---|---|---|---|
| Evidence validation | `ava_evidence/validate.py` (COMPLETE … INVALID) | `python -m ava_evidence validate`, workflow `evidence` | test_evidence_* | — | READY_FOR_DEMONSTRATION |
| Integrity | record digest + artifact SHA-256 | as above | yes | integrity only, unsigned | FUNCTIONAL_BUT_LIMITED |
| Trust scoring | `ava_evidence/trust.py` (VERIFIED needs reproduction + independent check) | workflow, API `explain_*` | yes | independent checks rarely present | READY_FOR_DEMONSTRATION |
| Confidence score (AVA) | `confidence_scorer` with verdict caps | AVA run | yes | — | FUNCTIONAL_BUT_LIMITED |
| VOE kernel/policies | `voe/` | VOE CLIs | own tests | research track on hold (#149) | EXPERIMENTAL |
| Auditability | hash-chained audit logs (campaign, patch), API audit lines | — | yes | tamper-evident, not signed | FUNCTIONAL_BUT_LIMITED |

## Provenance

| Feature | Where | Status |
|---|---|---|
| Git revision, dirty flag | record `source.commit`, `source.dirty` | READY_FOR_DEMONSTRATION |
| RTL source hashes | artifacts with role `source` | READY_FOR_DEMONSTRATION |
| Execution manifest | `ava-evidence/1.0` record | READY_FOR_DEMONSTRATION |
| Tool and configuration | `tools`, `test.config_sha256` | READY_FOR_DEMONSTRATION |
| Seed | `seed` | READY_FOR_DEMONSTRATION |
| Artifact references | `artifacts[]` with path, role, sha256 | READY_FOR_DEMONSTRATION |
| Reproducibility | `ava_evidence/repro.py`, patch control runs | FUNCTIONAL_BUT_LIMITED (fixture and recorded replay only) |

## Verification graph

| Feature | Where | Tests | Status |
|---|---|---|---|
| Ingestion (records, RTL, git) | `ava_graph/ingest/`, `ops.reconcile` | test_graph_* | READY_FOR_DEMONSTRATION |
| RTL module relationships | `ingest/rtl.py`, `design.annotate_failures` | yes | FUNCTIONAL_BUT_LIMITED (regex scan, not elaboration) |
| Execution relationships | schema edges | yes | READY_FOR_DEMONSTRATION |
| Historical failure analysis | `queries.py`, `intel/history.py` | yes | READY_FOR_DEMONSTRATION |
| Multi-hop queries | `trace_failure`, `investigate_regression` with budgets | yes | READY_FOR_DEMONSTRATION |
| Evidence traceability | `EXECUTION_READS_EVIDENCE`, `EVIDENCE_COPY_OF_FILE` | yes | READY_FOR_DEMONSTRATION |

## Engineering intelligence

| Feature | Where | Status | Note |
|---|---|---|---|
| Regression detection | `intel/history.regression_events` | FUNCTIONAL_BUT_LIMITED | synthetic only; no passing Ibex baseline |
| Failure clustering | `intel/clusters.py` | FUNCTIONAL_BUT_LIMITED | synthetic labels |
| Root-cause hypotheses | `rootcause.py`, `intel/investigate.py`, `intel/debug.py` | FUNCTIONAL_BUT_LIMITED | tiers, never "confirmed" without reproduction |
| RTL impact | `intel/impact.py`, `campaign/risk.py` | FUNCTIONAL_BUT_LIMITED | |
| Test recommendations | `intel/recommend.py` | FUNCTIONAL_BUT_LIMITED | |
| Risk assessment | `campaign/risk.py` | FUNCTIONAL_BUT_LIMITED | |

## Autonomous debugging

| Feature | Where | Status | Note |
|---|---|---|---|
| Failure investigation | `intel/debug.py` (nine steps) | FUNCTIONAL_BUT_LIMITED | |
| Patch generation | `intel/patch.py` (revert of suspect hunks; hand-written diffs) | EXPERIMENTAL | revert strategy only; no synthesis of new logic |
| Isolated patch management | git worktrees, refs compared before/after | READY_FOR_DEMONSTRATION | |
| Patch validation | `intel/patch_validation.py` | FUNCTIONAL_BUT_LIMITED | real only where a runner exists (fixture here) |
| Regression checking | control vs patched comparison over every known test | FUNCTIONAL_BUT_LIMITED | |

## Campaign optimization

| Feature | Where | Status |
|---|---|---|
| Risk-based planning | `campaign/planner.py` | FUNCTIONAL_BUT_LIMITED |
| Test selection | planner + `optimize.py` | FUNCTIONAL_BUT_LIMITED |
| Resource-aware scheduling | catalog resources in scheduler | FUNCTIONAL_BUT_LIMITED |
| Execution management | scheduler | FUNCTIONAL_BUT_LIMITED |
| Adaptive decisions | `campaign/adaptive.py` (rules logged with audit refs) | FUNCTIONAL_BUT_LIMITED |

## Forge and the engineering workspace

| Feature | Where | Status | Note |
|---|---|---|---|
| Engineering workspace (projects, campaigns, evidence, failures, investigation, planning, audit) | `ava_graph/workspace.py`, `ava_graph/web/` (new) | FUNCTIONAL_BUT_LIMITED | read-only, local, token auth, no TLS |
| Project and campaign management | `workflow.py` (new) | FUNCTIONAL_BUT_LIMITED | CLI drives; workspace shows |
| Graph exploration | `/api/graph` reader ops | FUNCTIONAL_BUT_LIMITED | JSON answers; no visual graph |
| Patch review, campaign review | workspace Investigation and Planning panels | FUNCTIONAL_BUT_LIMITED | approval stays in the CLI |
| Atlassian Forge app | separate repository | BLOCKED here | not reachable; X7 until 22 Dec |
| Teamwork Graph | — | NOT_IMPLEMENTED | |

## Platform reliability

| Feature | Where | Status |
|---|---|---|
| Error handling | failure classes, stage statuses | READY_FOR_DEMONSTRATION |
| Security controls | tokens, roles, rate limits, depth limit, env allow-list, rlimits | FUNCTIONAL_BUT_LIMITED |
| Observability | `ava.events` structured events, request ids, health ops | FUNCTIONAL_BUT_LIMITED |
| Data integrity | atomic writes, journal torn-tail handling, digests | READY_FOR_DEMONSTRATION |
| Recovery | `ops` backup/verify/restore, scheduler recover/resume | FUNCTIONAL_BUT_LIMITED |
| Performance | memoised facts; single global API lock | FUNCTIONAL_BUT_LIMITED |
