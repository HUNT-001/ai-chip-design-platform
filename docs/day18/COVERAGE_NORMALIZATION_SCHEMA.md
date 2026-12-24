# Coverage normalization schema (`ava-coverage-observation/1.0`)

| Field | Meaning |
|---|---|
| observation_id | `COV-` + hash of (module, type, file, file sha256, tool version) |
| identity | file, sha256, tool_version, instrumentation (`verilator --coverage`), adapter |
| campaign_ids, execution_ids | the runs whose points are merged |
| design_revisions | each run's recorded commit and dirty flag |
| rtl_source_hashes | the module file's sha256 as read |
| tool, tool_version, adapter, adapter_version | `verilator`, the probe string, `verilator_coverage_dat`, `ava-coverage-adapters/1.0` |
| coverage_type | line, branch, toggle, functional, condition (fsm_state, fsm_transition never measured here) |
| scope, module, module_role | `module`; design or testbench |
| objectives | objectives that name the module (module-level link, inferred) |
| numerator, denominator, unit | hit points, all points, `verilator <type> points` |
| percentage | only with a non-zero denominator |
| instances | hierarchy paths that contributed points |
| raw | per run: coverage.dat path and sha256 |
| collected_at, integrity, fresh | latest run end; VALID / STALE / ...; file hash equals the checkout's |

Rules: different coverage types are never added or averaged; there is no design-level coverage number. An unmeasured type is `NOT_MEASURED`; a type for which an instrumented module has no points at all (no if/else, so no branch points) is `NO_POINTS`. Neither is zero.
