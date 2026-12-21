# EDA adapter architecture

One runner, one record format, one adapter table. Day 13 adds a contract around Day 14's stage kinds; it does not add a second orchestration path.

```
spec (JSON) ──► spec.validate ──► config.check_args            (no checkout needed)
                     │
campaign scheduler (Day 8) ──► stages.make_runner ──► per stage:
    1 discover   tools.probe per tool of the kind       → missing: record, never run (TOOL_NOT_FOUND)
    2 validate   config.check_stage (files exist, in repo) → refused: record, never run (INVALID_CONFIG / MISSING_SOURCE)
    3 configure  stages.command_for (argv list, no shell)
    4 run        manifest.run_and_record: own process group, timeout, env allow-list, rlimits,
                 output straight to log files, hashes of every input/source/output/log, sealed record
records/*.json ──► eda.contract.normalize_execution ──► ava-eda-execution/1
                     uses: eda.classify (hash-checked logs), vcampaign.normalize (per-check results),
                           ava_evidence.validate (VOE re-hash)
                 ──► eda.contract.check_execution  → refused if the record does not back it
                 ──► eda.executions.ingest → Day 14 graph ingest + lifecycle + counterexample edges
FuseSoC: eda.fusesoc.resolve (recorded) → EDAM → stage_args (hash-mapped to repo files) → spec
```

| Responsibility (brief) | Where |
|---|---|
| tool identification, version discovery | `vcampaign/tools.py`, `eda/contract.py: descriptor, discover` |
| environment validation | `discover`; `run_and_record` isolation |
| project configuration ingestion | spec; `eda/fusesoc.py` |
| command construction | `stages.command_for` |
| execution, monitoring, exit status | `manifest.run_and_record` |
| log and artifact collection | `run_and_record` (logs, outputs), `stages` (optional outputs, output directories) |
| result normalization | `vcampaign/normalize.py` (per check), `eda/contract.py` (per execution) |
| provenance manifest | the sealed record (`ava-evidence/1`) |
| error classification | `eda/classify.py` |
| cancellation, timeout | scheduler cancel (before a stage starts); timeout kills the process group |

Each kind is testable alone: `tests/test_day13_eda.py` runs single stages through `make_runner` with real tools and with stand-ins.
