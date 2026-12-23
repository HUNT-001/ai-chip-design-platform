# Incremental verification architecture

Source: `ava_graph/planning/cache.py`, used by `engine.execute`.

1. Before a round, every unsettled test gets its identity (`cache.identity`): canonical JSON of every correctness input, hashed (see `EXECUTION_CACHE_IDENTITY_SPEC.md`).
2. `Cache.lookup` returns REUSE only after re-validation; otherwise MISS or REJECT with the reason, and the test runs.
3. After a run, tests that reached verdicts are stored (`Cache.put`): their sealed records and run directories are copied into the entry; the entry carries its own digest.
4. A reused result is an execution result. The campaign assessment is always recomputed from executed and reused results together; VOE trust of reused records is re-run at lookup.
5. Retries (E2) never use the cache.

Reuse levels: raw artifacts and execution results are reusable after validation; coverage observations would be reusable the same way (none recorded yet); verification assessments are never reused; anything stale, corrupt or incomplete is rejected.
