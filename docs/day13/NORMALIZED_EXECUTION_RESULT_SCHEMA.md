# Normalized execution result schema (`ava-eda-execution/1`)

Derived from one sealed record and nothing else. Rules in `UNIFIED_TOOL_EXECUTION_CONTRACT.md`.

| Field | Meaning |
|---|---|
| `execution_id`, `campaign_id`, `stage`, `kind`, `role`, `adapter` | identity |
| `observed` | `real` (a tool ran), `none` (no record) |
| `tools[]` | `{name, version}` as recorded |
| `lifecycle`, `lifecycle_path` | terminal state and the path to it |
| `result` | PASS, FAIL, INCONCLUSIVE, NONE |
| `result_items[]` | per-check results from `vcampaign.normalize` (`result_id`, `item`, `classification`); one per cocotb test |
| `error_class`, `error_evidence[]` | from `eda.classify`; at most 5 lines, each from a hash-checked log |
| `exit_status`, `exit_semantics`, `outcome`, `observed_by` | as recorded |
| `started_at`, `ended_at`, `duration_s`, `command` | as recorded (command unexpanded) |
| `source` | `{repo, commit, dirty}` |
| `config_digest` | the record's `test.config_sha256` |
| `artifacts[]` | `{path, role, base, sha256}` |
| `record_digest` | the record's |
| `evidence` | VOE: `{voe_state, integrity, findings}` |
| `design_correctness` | always `NOT_CLAIMED` |

Samples: `docs/day13/raw/demo/A5_executions_full.json`, `B4_executions_full.json`.
