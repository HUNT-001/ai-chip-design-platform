# Experiment manifest specification (`day11-evaluation/1`)

> Scope: describes the manifest for a synthetic evaluation suite. It is a demo, not validation. There is no sandbox and no project isolation.

`research.day11.run_all` writes `manifest.json` next to the results. Each experiment's result file carries its own header in addition.

## manifest.json

| Field | Type | Meaning |
|---|---|---|
| `suite` | string | `"day11-evaluation/1"` |
| `quick` | bool | true when run with `--quick`. Quick results must not be reported. |
| `started_utc`, `finished_utc` | ISO-8601 | wall-clock bounds of the run |
| `revision` | object | `commit`, `branch`, `dirty_paths` (up to 50) of the repository that ran |
| `environment` | object | `python`, `implementation`, `os`, `release`, `machine`, `cpu_count` |
| `runs[]` | list | one entry per experiment: `id`, `command` (repository-relative), `exit_code`, `seconds`, `log` |
| `result_sha256` | object | file name → sha256 for every result JSON in the output directory |
| `sample` | object or null | `path` and `sha256` of the optional Ibex sample graph |

## Per-experiment result header (every `e*.json`)

| Field | Meaning |
|---|---|
| `experiment` | id and name, e.g. `E4-regression-rootcause` |
| `category` | one of: `synthetic controlled fixture`, `public project data`, `genuine project executions`, `simulation-only demonstration`, `hardware-validated` |
| `revision`, `environment` | as above |
| seeds / parameters | every parameter that changes the result (`seeds`, `chains`, `reps`, `sizes`, `gen_seeds`, `param_seed`) |
| `summary` | computed from the rows in the same file, never typed in |
| rows | every individual outcome (`rows`, `per_seed`, `per_scenario`) |
| `seconds` | wall time of the experiment |

## Rules

1. A summary number must be computable from the rows in the same file.
2. A result labelled `synthetic controlled fixture` may not be quoted as real-design accuracy.
3. Changing any parameter or any analysis rule after seeing results makes the result post hoc. Post-hoc results go in a separate file with `"post_hoc": true` (as `e4_posthoc_baseline.json` does).
4. Seeds used for smoke runs (9001–9906 on Day 11) are never reported.
5. Ground truth lives in files the methods never read. The manifest's commands are the only way the methods are run.
