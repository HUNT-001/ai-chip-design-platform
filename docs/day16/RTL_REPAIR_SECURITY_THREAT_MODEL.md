# RTL repair security threat model

Assets: the repository and its branches, the release candidate, the evidence (records, logs, case files), the approval record, credentials on the runner.

| Threat | Control | Where |
|---|---|---|
| a candidate patch edits how it is tested (tests, scripts, Makefiles, CI) | Day 7 `check_diff` refuses build and test files; Day 16 `static_check` allows only the request's target files | `intel/patch.py`, `repair/repair.py` |
| path traversal, renames, mode changes, binary or new files | `check_diff` (absolute paths, `..`, `.git`, rename/mode markers, regular files only) | `intel/patch.py` |
| a patch that hides a defect (removes an assertion, adds `translate_off`, lint escapes) | `static_check` rejects removed assertion lines and escape comments | `repair/repair.py` |
| a patch spilling outside the diagnosed module | every changed line must sit inside the target module | `repair/repair.py` |
| overwriting the baseline or another branch | worktrees on local `ava-patch/*` / `ava-validate/*` branches; refs and main-worktree status compared before and after; removed in `finally` | `intel/patch.py`, `repair/sandbox.py`, `repair/validate.py` |
| repository hooks running attacker code | `core.hooksPath` set to the null device for git calls (Day 7) | `intel/patch.py` |
| shell injection through file names | argument lists only, no shell; Day 7 `SAFE_PATH` character set for changed paths | all subprocess calls |
| runaway or resource-hungry tools | Day 14 stage isolation: allow-listed environment, CPU 900 s, memory 4096 MB, file 512 MB, stage timeouts; lint/synth timeouts 300 s | `vcampaign/stages.py`, `repair/validate.py` |
| generated scripts executed | the repair engine generates RTL diffs only; it writes no script and runs none | `repair/repair.py` |
| credentials leaking into prompts or logs | no model is called; Day 14 isolation strips the environment for tool runs | `repair/repair.py`, `vcampaign/stages.py` |
| tampered evidence or candidate | digests on records, logs, case files, diffs and validation files; VOE re-checks before review and before approval | `repair/assess.py` |
| an automated actor approving | engineer-only approve/reject; `system` and `ava*` refused | `repair/repair.py`, `repair/assess.py` |
| an interrupted validation leaving state behind | `finally` removes worktrees and branches; a candidate stays in its last recorded state and can be re-validated from VALIDATION_INCOMPLETE | `repair/validate.py` |

Not claimed: this is not a sandbox against a hostile simulator binary. Tool runs are processes with resource limits and an allow-listed environment on the same machine and user; there is no container, seccomp or network isolation in this repository.
