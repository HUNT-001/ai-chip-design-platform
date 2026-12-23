# Failure record and signature schema (`ava-failure-triage/1.0`)

| Field | Meaning |
|---|---|
| `failure_id` | `F-` + sha256(campaign id, result id)[:12]; stable across re-triage |
| `campaign_id`, `execution_id`, `result_id`, `stage`, `test`, `check`, `kind` | where it was observed |
| `revision` | commit and dirty flag from the record |
| `source_hashes` | repo path -> sha256 of every source the record hashed |
| `tools`, `seed`, `config_digest`, `design_digest` | the setup (Day 14 design digest = RTL bytes + design parameters) |
| `classification`, `error_class` | Day 14 normalized class, Day 13 error class |
| `category`, `subcategory` | `FAILURE_CLASSIFICATION_TAXONOMY.md` |
| `failure_signatures` | Day 14 signatures: sha256(check, failing `a` operand)[:12] |
| `objectives`, `objective_categories`, `modules` | from the catalog and the Day 15 model, with each module's basis (declared/inferred) |
| `raw_evidence` | the raw files with their sha256, as the record lists them |
| `normalized_evidence` | parsed mismatch lines (op, a, b, observed, expected), tool-reported file:line locations, the formal counterexample values |
| `evidence` | items with `kind`, `detail` and `provenance` (`record:<execution>@<digest>`) |
| `rationale` | the triage rules that fired |
| `uncertainty` | `level` and `reasons` |
| `next_action` | the next diagnostic step for this category |

The signature used for grouping is not one hash: correlation compares the stage, design digest, configuration, seed, tools and Day 14 signatures for duplicates, and the failing operation/operands, counterexample operation and tool locations for strong correlation (`CROSS_EXECUTION_FAILURE_CORRELATION.md`).
