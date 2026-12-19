# Scalability assessment

Based on the measurements in `PERFORMANCE_BENCHMARK_REPORT.md`. Lines marked **estimate** extrapolate linearly from those measurements and were not run.

| Dimension | Measured behaviour | Limit | Needed when |
|---|---|---|---|
| Executions / graph size | snapshot ~5.6 kB and RSS ~56 kB per execution; load 3.4 s at 8000 | **estimate:** ~100k executions needs ~5–6 GB RAM and ~40 s to load | real campaigns pass ~30k executions on the laptop |
| Multi-hop and history queries | grow faster than linear (risk 33 ms → 1.08 s for 16× data) | **estimate:** risk ~5 s at 32k executions | after memo, the next step is incremental per-test history indexes |
| API concurrency | one request at a time (global lock; `wsgiref` single-threaded) | readers wait behind a 1.8 s plan | more than one engineer or Forge polling often |
| Concurrent campaigns | one run per campaign (lock); campaigns run independently in their own processes | the graph is updated by ingest, one writer | many workers ingesting at once |
| Scheduler | ~1 ms per task overhead; loop rescans pending tasks | **estimate:** fine to ~10k tasks per campaign | not a near-term limit |
| Workers and resources | resource pool per campaign; no cross-campaign pool | two campaigns can oversubscribe one machine | several campaigns on one laptop |
| Evidence storage | ~3.8 kB per record plus logs and artifacts | grows without bound; no retention policy | months of nightly campaigns |
| Audit logs | linear read per append | fine at tens to hundreds of entries | long campaigns with many adaptive rounds |

## What the design needs, and what it does not
- **Implemented:** per-call memoisation of execution facts (measured 2–2.9×).
- **Needed next (measured reason):** per-test history indexes updated at ingest, so risk and planning stop scanning every execution; a read/write lock or a copy-on-write snapshot, so readers do not wait behind a plan.
- **Needed later:** a retention policy for run directories (keep records, archive artifacts); a machine-wide resource pool when two campaigns share a host.
- **Not needed now:** a separate graph database, a message queue or microservices. At today's sizes the in-memory graph answers most ops in milliseconds, and nothing measured points to a distributed design.
