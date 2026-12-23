# RTL patch request schema (`ava-rtl-repair-request/1.0`)

| Field | Content |
|---|---|
| `request_id` | `RQ-` + sha256 of the request body |
| `revision`, `source_hashes` | the failing revision and the sha256 of the target file and its parent/child module files |
| `failure_ids`, `group_id`, `diagnosis_status` | what is being repaired |
| `hypotheses` | the top five: id, kind, tier, key, score |
| `top_hypothesis` | id, kind, tier, module, path, region (lines, text, hashes), behaviour, source changes |
| `supporting_evidence`, `contradicting_evidence` | the top hypothesis's evidence items with provenance |
| `target_files` | the only files a candidate may change |
| `relevant_context` | the region |
| `design_constraints` | design sources only, keep ports and parameters, no new files, at most 20 changed lines, every changed line inside the target module |
| `required_objectives`, `required_tests`, `mandatory_objectives` | what validation must cover |
| `coding_conventions` | match the surrounding code |
| `dependencies` | modules it instantiates and modules that instantiate it |
| `baseline_hunks` | the changes since the passing baseline in the target file |
| `limitations` | the top hypothesis's limitations |

Candidate record (`ava-rtl-candidate/1.0`): `candidate_id` (`RP-` + sha256(revision, diff)[:12]), engine, strategy, request id, revision, failure ids, hypothesis id and tier, changed files and lines, the edit (before/after/why), rationale, assumptions, expected side effects, base source hashes, `diff_sha256`, `pushed: false`, `merged: false`, and the command to reproduce the patched tree.
