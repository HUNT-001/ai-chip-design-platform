# Execution record specification — `ava-evidence/1.0`

One JSON object per execution. Readers accept any `ava-evidence/1.x`; an unknown
major version is refused (VOE quarantines it). Example: `examples/01_replay.record.json`.

## Serialisation and sealing

- Canonical JSON: keys sorted, separators `,` and `:`, UTF-8, `ensure_ascii=false`,
  NaN/Infinity refused, no fallback stringification of unknown types.
- `record_digest` = lowercase hex SHA-256 of the canonical JSON of the record with
  `record_digest` removed. `seal()` sorts `artifacts` by (role, base, path) and
  `tools` by name, then sets the digest.
- Files on disk are the canonical bytes plus one `\n`.

## Top level

| Field | Type | Required | Meaning |
|---|---|---|---|
| `schema` | string | yes | `ava-evidence/1.0` |
| `execution_id` | string | yes | `^[A-Za-z0-9][A-Za-z0-9._-]{5,127}$`; default `YYYYmmddTHHMMSSZ-<16 hex>`; AVA uses its `run_id` |
| `campaign_id` | string/null | no | groups runs; absence is an info finding only |
| `activity` | enum | yes | `simulation`, `comparison`, `replay`, `formal`, `report` |
| `producer` | string | yes | who wrote the record (`ava`, `ava-evidence`, ...). Not authenticated |
| `test` | object | yes | `{id, config, config_sha256}`; `config_sha256` is the canonical hash of `config` |
| `seed` | int/null | by activity | required for `simulation` |
| `source` | object | yes | `{repo, commit, dirty, dirty_paths[], unavailable?}` |
| `tools` | array | by activity | `{name, version, implementation?, version_args?, unavailable?}` |
| `environment` | object | yes | `{os, os_release, machine, python}` only; no environment variables |
| `artifacts` | array | by activity | see below |
| `execution` | object | by activity | see below |
| `claims` | array | no | `{result, by, kind, note}`. A label, never evidence |
| `evidence_refs` | array | for `report` | `{execution_id, record_digest}` of the records a report rests on |
| `independent_checks` | array | no | `{kind: tool/human/ai, checker, result, evidence[], independent?}` |
| `reproduction` | object | no | `{of, of_digest}` on an attempt record |
| `lineage` | object | no | `migrated_from {path, sha256}`, capture notes |
| `record_digest` | hex64 | yes | the seal |

`source.dirty` is `true`, `false`, or `null` (unknown). Untracked files count as dirty.
Only `false` allows a package to be reproduction-ready.

## Artifacts

| Field | Meaning |
|---|---|
| `path` | relative POSIX path; no `..`, no leading `/`, no drive letter, no backslash, no `./` |
| `base` | `run` (default, the run directory) or `repo` (the repository checkout) |
| `role` | `input`, `output`, `source`, `config`, `log` |
| `required` | false for optional files (logs, AVA's confidence report) |
| `sha256`, `size` | measured at capture; `null` plus `unavailable` if the file was absent |
| `kind` | optional free label (`rtl`, `elf`, `commit_log`, ...) |

Two entries with the same (base, path) and different hashes are a contradiction.

## Execution

| Field | Meaning |
|---|---|
| `command` | list of strings, no shell. `{python}` means "this interpreter"; `{repo}/<relpath>` means that file in the repository given to the run |
| `started_at`, `ended_at` | UTC, `YYYY-MM-DDTHH:MM:SS[.ffffff]Z`; end before start is a contradiction |
| `exit_status` | int or null |
| `exit_semantics` | `posix` (0 pass, else fail) or `ava` (0 pass, 1 fail, 3 incomplete, other error) |
| `outcome` | derived from `exit_status` and `exit_semantics`; a mismatch is a contradiction |
| `observed_by` | `process_exit` (the engine ran it), `tool_report` (the tool's own result file), `engine_error` (could not start / timed out) |
| `observations` | other signals `{source, result, detail}`; one that disagrees with the outcome is a contradiction |

## Required fields per activity

| Activity | seed | tools with version | observed exit | min inputs | min outputs | min sources | evidence_refs |
|---|---|---|---|---|---|---|---|
| simulation | yes | yes | yes | 1 | 1 | 1 | – |
| formal | no | yes | yes | 1 | 1 | 1 | – |
| comparison | no | yes | yes | 2 | 1 | – | – |
| replay | no | yes | yes | 1 | 1 | – | – |
| report | no | no | no | – | 1 | – | 1 |

Python counts as a tool and is always captured.

## Validation states (worst first)

`INVALID` > `CONTRADICTORY` > `UNVERIFIED` > `INCOMPLETE` > `COMPLETE`.
Finding severities map to them: `invalid`, `contradiction`, `unsupported`,
`missing`; `warning` and `info` never change the state. A dirty tree is a warning
(`weak:source.dirty`); it does not invalidate a run but blocks reproduction-ready.

## Store and bundles

Store layout: `records/<execution_id>.json`, `artifacts/<sha256>`,
`imports/<execution_id>.json` (origin sidecar). Writes are atomic and never overwrite.
Bundle (`ava-evidence-bundle/1.0`): a zip with `bundle.json`, `records/*.json` and
`artifacts/<sha256>`; no other member names, no links; member and total size limits.

## Reproduction package (`ava-evidence-repro/1.0`)

`record.json` (verbatim), `package.json` (status, gaps, command, seed, source, tools,
expected outputs and their hashes, instructions), `inputs/` (run-base inputs, hashes
verified when copied), `reproduce.sh` (LF) and `reproduce.ps1` (CRLF).

## Migrating existing AVA output

```
python -m ava_evidence migrate <ava run dir>          --repo . --out run.record.json
python -m ava_evidence migrate <replay evidence.json> --repo . --out replay.record.json
```

The migration never edits the original files. It records their hashes under
`lineage.migrated_from` and lists every gap in its report. An AVA run directory from
before Day 3 lacks tool versions and the command, so it migrates as INCOMPLETE.
