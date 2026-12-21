# Resource and concurrency policy

| Risk | Control | Where |
|---|---|---|
| Two builds in one output directory | every execution has its own `work/<execution_id>/`; an existing directory is refused, never reused | `stages.make_runner` |
| Artifact overwrite | execution ids carry the attempt number; the scheduler never overwrites a record | scheduler `_eid`, `_kept_records` |
| Shared mutable config | stage args are written into the stage's own directory and hashed as an input | `stages.command_for` (`write`) |
| Duplicate campaign execution | the scheduler's `run.lock` with heartbeat; a second run raises | `test_s12_*` |
| Unbounded parallelism | `limits.workers` and a `cpu` pool (each stage takes 1) | plan `resource_requirements` |
| Runaway process | stage `timeout_s`; rlimits cpu 900 s, address space 4 GiB, file 512 MiB | `stages.ISOLATION` |
| Secrets in the environment | allow-listed environment (`ava_evidence.manifest.safe_env`) | `run_and_record(isolation=...)` |

Not covered: this is process hygiene, not a sandbox. A stage can read the file system and use the network. Cancellation takes effect at the next launch: a running stage finishes or hits its timeout, and what it produced is kept.
