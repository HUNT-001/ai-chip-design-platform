# Verification evidence freshness model

Code: `ava_graph/readiness/freshness.py`, and the configuration check in `trace._stage_evidence`.

| Part of the identity | Source | Checked |
|---|---|---|
| RTL, testbench, harness, driver bytes | the record's repo-source artifacts (sha256) | against the checkout, file by file |
| test configuration (stage args incl. coverage flag, defines, seed, check, adapter version) | the record's `test.config` | equal to `vcampaign.stages.stage_config(catalog stage)`, else STALE_CONFIG |
| tool versions | the record's `tools[]` | against a probe, only when the policy sets `require_same_tool_versions` |
| formal mode, depth, solver; build options | inside the configuration | as above |
| coverage instrumentation | `args.coverage`; observation identity | as above |
| execution identity, artifact hashes | record digest; output sha256 | evidence index load; artifact re-hash at assessment |

States: FRESH, STALE_RTL, STALE_TESTBENCH (harness edits, and so formal constraint edits, land here), STALE_TOOL, MISSING_SOURCE, NO_SOURCE_RECORD, plus STALE_CONFIG at the stage.

Environment settings outside the record (Python, OS) are part of the Day 15 cache identity, not of this model.
