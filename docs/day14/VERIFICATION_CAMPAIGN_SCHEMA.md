# Verification campaign schema (`ava-vcampaign/1.0`)

Validated by `ava_graph/vcampaign/spec.py:validate`; examples in `phase3/campaigns/alu_good.json` and `alu_buggy.json`.

```json
{"schema": "ava-vcampaign/1.0", "name": "...",
 "design": {"name": "alu", "sources": ["phase3/rtl/alu.sv"], "params": {"INJECT_BUG": 0}},
 "objectives": [{"id": "alu.equivalence.exhaustive", "required": true, "needs": "exhaustive",
                 "claim": "the ALU result equals the golden model for every input"}],
 "stages": [{"id": "fv-prove", "kind": "formal", "check": "alu.golden_equivalence",
             "objectives": ["alu.equivalence.exhaustive"], "requires": [], "seed": null,
             "args": {"top": "alu_fv", "sources": ["..."], "mode": "prove", "depth": 2, "params": {}},
             "timeout_s": 600, "why": "selection rationale"}],
 "limits": {"workers": 3, "cpu": 3, "retries_on_error": 0}}
```

Rules the validator enforces: repository-relative paths only (no `..`, no absolute paths), unique stage and objective ids, known stage kinds and their required arguments, an integer seed for random-stimulus stages, exactly one prerequisite of the right kind for a stage that consumes a build, every objective addressed by some stage, a `check` on every non-build stage, timeouts 1..7200 s, and no dependency cycle (reported as a path).

## What every campaign records

| Field | Where |
|---|---|
| Campaign id | `CP-<12 hex>` from the spec digest and a nonce (`campaign.json`) |
| Source revision, dirty state | each record's `source` (git commit, dirty, dirty paths) |
| RTL hashes | each record's repo `source` artifacts |
| Design configuration | `design.params`; stage `args` in the hashed `test.config` |
| Objectives, rationale | `vspec.json` (digest in the audit log), `why` per stage |
| Tools and versions, adapter version | record `tools[]`, `test.config.adapter` |
| Environment | record `environment` and `execution.isolation` |
| Dependencies | plan `dependencies`, record `lineage.upstream` |
| Seeds | record `seed`, or `test.config.directed` with the reason |
| Timestamps, timeouts, limits | record `execution`, stage `timeout_s`, `execution.isolation.limits` |
| Normalized results, evidence references | `analysis.json` (digest in the audit log) |
| Completion state | `vstate` entries in `audit.jsonl` |
