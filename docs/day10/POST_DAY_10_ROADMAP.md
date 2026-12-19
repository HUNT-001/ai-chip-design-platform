# Post-Day-10 roadmap

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

Ordered by what removes the most doubt about the platform per hour. Sizes are estimates for one person.

## Now (your decisions, minutes)

1. Push `feat/day10-release-candidate` and open a draft PR (your yes).
2. Codegeist submission (Forge chat, 22 Dec 12:00 PT).
3. Close issues #224, #228, #231 if you agree they are fixed; decide #171, #190 and the VOE hold.
4. Remove or change `make push` (security F9).

## Next: real evidence (laptop, WSL)

| # | Item | Why | Size |
|---|---|---|---|
| 1 | Pre-registered round 3 (Ibex RVFI): a clean Ibex run that passes | the first passing baseline; without it no real regression can be claimed | 1 day |
| 2 | Pre-registered #217 round: `run_rtl_bugs.sh` on Verilator and Spike | the first real RTL bug result, caught or missed | 50–90 min run + 0.5 day write-up |
| 3 | A real Ibex runner behind the workflow's execute stage (`runner: ibex`) | lets all 16 stages run on real data | 1–2 days |
| 4 | Isolation check: `run_and_record(isolation=...)` with Verilator and Spike, then default in the AVA adapter | Day 9 backlog item 1 | 2–3 h |
| 5 | Fix #159/#160 (comparator single-field divergences) | verdicts on real runs depend on it | 1–2 days |

## Then: safety and multi-user

| # | Item | Size |
|---|---|---|
| 6 | Container worker (`--network none --read-only`) for untrusted RTL (F1) | 2–3 days |
| 7 | Per-person identity for approvals; then approval and run actions in the workspace with CSRF protection | 2 days |
| 8 | Per-project tokens (F2) | 1 day |
| 9 | Hash-pinned requirements and `pip-audit` in CI (F7) | 2 h |
| 10 | Default timeout in the AVA adapter (F6); limit-hit detection (F12) | 0.5 day |

## Then: engineering quality

| # | Item | Size |
|---|---|---|
| 11 | Forge panels from the workspace view (H5), after 22 Dec | 1 day, Forge side |
| 12 | Plans for changes no test reads (top-module changes give an empty plan today) | 0.5 day |
| 13 | Reader/writer lock and a per-test history index (planning 1.8 s at 8,000 executions) | 1.5 days |
| 14 | Patch strategies beyond reverting a commit's hunks | open-ended |
| 15 | Record signing (authenticity, F8) | 1–2 days |
| 16 | Package `ava_graph` and `ava_evidence` | 0.5 day |

## Not planned

A graph database, a queue, microservices, or any op that runs campaigns from the API. Nothing measured needs them.
