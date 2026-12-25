# Verification policy schema (`ava-verification-policy/1.0`)

```json
{"schema": "ava-verification-policy/1.0", "id": "minicore-readiness", "version": "1.0.0",
 "mandatory_tests": ["t_top_smoke", "t_alu_formal", "t_fifo_formal", "t_ctrl_formal", "t_rst_sim"],
 "include_release_gate": true, "require_same_tool_versions": false,
 "gates": [{"id": "G08-code-coverage", "kind": "code_coverage",
            "params": {"minimum": {"mc_fifo": {"line": 90.0, "branch": 80.0}}}}]}
```

- No threshold lives in code. A gate with `"enabled": false` is NOT_APPLICABLE.
- Mandatory tests = the policy list, plus the catalog policy's `always_run`, plus its `release_gate` when `include_release_gate` is true.
- `formal` params: `required_result` (default), `required` (per test), `min_bound` (per test).
- `traceability` params: `scope` (`mandatory` or `all`), `unmapped_outcome` (`FAIL`, the default, or `INCOMPLETE`): what an open unmapped or untested gap in scope makes the gate. `validate` rejects anything else, so it can never be a pass.
- Versions are MAJOR.MINOR.PATCH; a waiver applies only under the version it was granted for.
- `validate` rejects unknown gate kinds, unknown mandatory tests, bad versions and percentages outside 0..100.

`phase18/policy.json` 1.0.0 has 16 gates: line ≥ 90% and branch ≥ 80% for the six design modules, mutation score ≥ 0.8, reproducibility and human review not required. These thresholds were committed in d0d154e, before the first real coverage or mutation run. The per-test formal requirement was added after the fixture dry run (DAY_18_EVALUATION_PROTOCOL.md), also before any real run.
