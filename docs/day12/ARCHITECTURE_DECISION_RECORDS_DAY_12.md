# Architecture decision records, Day 12

## ADR-012-1: Derived history is cached per graph revision

- **Status:** accepted on the branch, awaiting my review.
- **Context:** E9 showed analysis ops rescanning history on every request (`ARCHITECTURE_OPTIMIZATION_REPORT.md`).
- **Decision:** cache execution facts, per-test execution lists, intermittency and regression events per `GraphStore`, keyed on `(revision, node count, edge count)`.
- **Consequences:** warm requests are much cheaper; the first request after a write is not. Day 9's guarantee that in-place edits are always seen is withdrawn; `history.invalidate()` exists for that case. `tests/test_day9.py` now states the new contract.
- **Rejected:** a materialised facts table in SQLite (more moving parts, and storage is not the bottleneck); incremental per-record updates (more code for a gain the revision cache already gives for read-heavy use).

## ADR-012-2: Independence is about the program, not the tool name

- **Status:** accepted on the branch.
- **Decision:** a tool check counts as independent only if its run's command, or the bytes of an input the command names, differ from the checked run's. A human attestation never confirms; it can still dispute.
- **Consequences:** Day 3's own test fixtures used the same program under two names; they now use a second program (`make_ref_run`). Independence is still a property of declared records: someone who writes both records can declare different programs. Signed records would close that, and are out of scope.

## ADR-012-3: Commit existence is checked only against a full checkout

- **Status:** accepted on the branch.
- **Decision:** when the `repo` base is the top of a full git checkout, a commit that isn't in it makes the record INCOMPLETE (Day 11's proposal). A shallow clone, a non-git copy or no repository leaves it unchecked, with an `unchecked:` info finding.
- **Why INCOMPLETE and not INVALID:** a missing commit might be a fetch problem, not tampering.

## ADR-012-4: Hybrid storage is deferred

- **Status:** deferred to Day 13 or later.
- **Why:** the evidence (E3) is real but couldn't be reproduced here, and the ADR-012-1 cache already removes the per-request cost that made load time matter less than query time. Revisit when real histories (#217) exist.

## ADR-012-5: No new services, databases or event bus

- **Status:** accepted.
- **Why:** no Day 11 measurement points to a boundary or infrastructure problem.
