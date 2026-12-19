# Day 10 implementation backlog

Ordered by risk removed per hour. Times are estimates for one person.

| # | Item | Why (Day 9 evidence) | Size (estimate) |
|---|---|---|---|
| 1 | Laptop check of `isolation` with real tools: run `run_rtl_bugs.sh` through `run_and_record(isolation=...)` in WSL, widen the env allow-list only where a tool needs it, then make it the AVA adapter's default (D2, D3) | the adapter still passes the whole environment to every tool | 2–3 h, needs Verilator and Spike |
| 2 | Container worker for untrusted runs: `docker run --network none --read-only` with a fresh output volume, as an `external=True` runner behind `allow_external` approval (D1) | the only real isolation boundary | 2–3 days |
| 3 | Reader/writer lock (or snapshot reads) in the API (D4) | readers wait up to 1.8 s behind one plan at 8000 executions | 0.5 day |
| 4 | Per-test history index updated at ingest (D5) | risk 1.08 s, planning 1.81 s at 8000 executions after the memo | 1 day |
| 5 | Hash-pinned requirements and `pip-audit` in CI (D7) | no supply-chain check today | 2 h |
| 6 | Tool-specific exit semantics, and detection of limit hits (D9) | memory exhaustion reads as a fail | 0.5 day |
| 7 | Include run directories in backups, with a size cap; a retention policy (D12, D16) | restored records lose artifact re-hashing | 0.5 day |
| 8 | Forge: health and campaign panels on `ava-triage-forge`, after M7 (Dec 21) | X7 | 1 day, Forge side |
| 9 | Merge #229 and drop its overlap note | open PR | 5 min once you merge |

Not to do: a separate graph database, a message queue or microservices (nothing measured needs them); any API op that runs campaigns; dropping a verdict or a mandatory test to make a run faster.
