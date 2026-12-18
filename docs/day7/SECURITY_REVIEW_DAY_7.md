# Security review, Day 7

Scope: `ava_graph/intel/{debug,patch,patch_validation,holdout,validation,infer,selection,demos7}.py`,
the new API ops and CLI commands. Method: reading the code paths that take
untrusted input (repository content, patch diffs, records, API arguments) and
testing the ones that changed. Two issues were fixed today (S1, S2).

## Threat model

Untrusted: the repository under test (its files and its `.git` config and
hooks), any patch diff, run records, API callers below admin. Trusted: the
operator who chooses the patch root, the repository path and the runner.

## Findings

| # | Area | Finding | Status |
|---|---|---|---|
| S1 | unsafe commands / untrusted repo | `git worktree add` and `git commit` ran the repository's own hooks (verified: a `post-checkout` hook ran on a plain `worktree add`) | **Fixed**: every git call sets `core.hooksPath` to the null device; test `test_repository_hooks_never_run` |
| S2 | unauthorized patch modification | a patch could edit the scripts the validation runs (`validation/ibex/*.sh`, a `sim.py`, a Makefile) and so change how it is itself tested | **Fixed**: `check_diff` rejects files the test or build flow executes; test `test_unsafe_diffs_are_flagged` |
| S3 | untrusted RTL | the fixture front end evaluated shift amounts without a bound | **Fixed**: shifts must be under 64; other node types are refused |
| S4 | resource exhaustion | runners have a per-run timeout (60 s in the fixture; 120 s per git call; 300 s for lint) but no memory or CPU cap. The fixture simulator would still accept a large shift inside a run | Open: Day 8, run validation under `ulimit` / cgroup limits or in a container |
| S5 | untrusted RTL in real tools | the handoff runs Verilator and the Ibex build on patched RTL on the engineer's machine | Open by design: the script says so; recommend running it in WSL or a container with no credentials |
| S6 | audit integrity | `audit.jsonl` is hash-chained; it detects edits to single entries (tested) but not a rewrite of the whole file, and it is not a signature | Accepted for now; Day 8: write the chain head to a separate append-only store, or sign it |
| S7 | revision integrity | patches pin the full source SHA; patch id = SHA-256(revision, diff); diff digest re-checked on every load (tested) | OK |
| S8 | artifact isolation | patch directories live under an operator-chosen root outside the repo; run directories go outside worktrees; worktrees and `ava-validate/*` branches are removed in `finally`; refs compared before and after (tested) | OK |
| S9 | repository access | no code path pushes, fetches from a remote, merges or edits a tracked branch; patched commits go only on `ava-patch/*` or `ava-validate/*` and are deleted | OK |
| S10 | path traversal | diff paths: no absolute, `..`, backslash or `.git`; regular files that exist at the revision only. API `patch_id` must match `P-[0-9a-f]{12}` (tested with `../etc`) | OK |
| S11 | command injection | all subprocesses use argument lists, no shell; file names reach git after `--` | OK |
| S12 | secrets | API tokens are stored hashed; patch records hold no credentials; run records hold tool versions and digests, not environment variables | OK; real runners must keep that property |
| S13 | authorization | only `admin` can record decisions; decisions need a named engineer, not `system`; `validate` is recorded only by the engine | OK (tested) |
| S14 | leakage into the engine | the validation scorer and generator cannot be imported by engine modules (AST check, tested) | OK |

## Recommendations for Day 8

1. Run every runner in a sandbox with memory, CPU-time and process limits, no
   network and a read-only view of everything but its run directory.
2. Anchor the audit chain head outside the patch directory.
3. Give a real Ibex runner its own allow-list of commands.
