# Patch validation evidence model (`ava-patch-validation/1.0`)

`validation.json` in the candidate directory:

| Field | Content |
|---|---|
| `candidate_id`, `revision`, `diff_sha256` | what was validated |
| `outcome`, `reasons` | one of the five outcomes and why |
| `steps.integrity_and_scope` | static problems, diff digest, audit chain check |
| `steps.isolation` | applied, candidate commit, branch, worktree, base revision, refs unchanged |
| `steps.lint`, `steps.synthesis` | executed, command, exit status, errors, tool version |
| `steps.plan` | plan id, selected, mandatory, repair additions, expansion, stop, rounds with campaign ids and directories, objectives, impact bands, wall time |
| `steps.control` | revision, campaign id and directory, outcomes |
| `steps.comparison` | per-test change, original failures, newly failing, still failing, no verdict |
| `steps.formal` | applicable, tests, executed, results |
| `steps.tools` | tool versions from the probe |
| `state`, `design_correctness: NOT_CLAIMED`, `pushed: false`, `merged: false` | |

The file's sha256 is appended to the audit log (`validation_recorded`), so VOE can tell whether `validation.json` was edited afterwards. Every campaign directory it names holds sealed Day 14 records, logs and artifacts.
