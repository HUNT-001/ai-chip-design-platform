# Patch generation specification (`ava-patch/1.0`)

Code: `ava_graph/intel/patch.py`. Example: `demo/demo2_patch_revert/`.

## Rules

* A patch is a file in a patch directory outside the repository, never a commit
  on a tracked branch. The original RTL is never overwritten.
* Proposal writes nothing to the repository. Isolation (`isolate`) creates a
  throwaway worktree on an `ava-patch/...` or `ava-validate/...` branch, applies
  the diff there, and checks that every other ref is unchanged before and after
  (`refs_snapshot`). Validation removes its worktrees and branches when done.
* Nothing is pushed or merged. Every record carries `pushed: false` and
  `merged: false`; no code path pushes.
* Repository hooks never run (`core.hooksPath` is set to the null device for
  every git call), because the repository and the patch are untrusted.

## When a patch is proposed

`propose(g, report, repo, out)` proposes only when the investigation concluded
**commit** at tier confirmed or strongly supported. It reverses that commit's
hunks in the files the failing run read and the commit touched, and leaves the
commit's other files alone. Any other conclusion returns `proposed: false` with
the reason and the diagnostic next step. On the real Ibex sample the conclusion
is a configured trace fault, so no source patch is proposed
(`demo/demo4_real_ibex_patch_proposal.json`).

`propose_from_diff(...)` registers a hand-written patch (from an engineer or a
future generator). It gets the same record and checks, and any safety problem
is stored as `safety_problems`, which makes validation reject it.

## Record fields

| Field | Content |
|---|---|
| `patch_id` | `P-` + first 12 hex of SHA-256(source revision, NUL, diff) |
| `source_revision` | full commit SHA the diff applies to |
| `failure_ids`, `executions` | the failure(s) and run(s) it addresses |
| `root_cause_hypothesis` | tier, kind, commit, statement, rationale from the report |
| `modified_files`, `locations` | files and first changed line per hunk |
| `defect_explanation`, `before_after` | what changed and the before and after lines |
| `reasoning` | why this edit should address the cause |
| `affected` | modules, dependent modules, directly and indirectly affected tests |
| `possible_side_effects` | which tests run the changed code; reverts of intended changes |
| `expected_behavior` | what should hold after the patch |
| `validation_plan` | applicability, elaboration, targeted, recommended, broader, comparison, provenance |
| `tests` | targeted and recommended test ids |
| `hardware_targets` | files that match constraint, board or bitstream patterns |
| `diff_sha256` | digest of `patch.diff` |
| `pushed`, `merged` | always false |

## Diff safety checks (`check_diff`)

Rejected: over 64 KB, over 400 changed lines or over 10 files; no file headers;
renames; absolute paths, backslashes, `..` or `.git`; a file missing at the
source revision or not a regular file (mode 100644); new, deleted, mode-change,
rename, similarity or binary markers; **any file the test or build flow
executes** (`.sh`, `.py`, `.tcl`, Makefiles, `validation/`, `scripts/`,
`tests/`, `.github/`, `.gitattributes`, `.gitmodules`), so a patch cannot change
how it is itself tested.

## Approval and audit

`audit.jsonl` is append-only and hash-chained: each entry has the previous
entry's digest. `verify_log` re-computes the chain; `load` also re-checks
`patch.diff` against `diff_sha256`. Any mismatch makes the patch UNTRUSTED. The
chain shows that recorded entries were not edited individually; it is not a
signature, and someone who can rewrite the whole file can rewrite the chain.

Decisions (`approve_validation`, `accept`, `reject`) need a named actor that is
not `system`. `validate` is recorded only by the validation engine. `accept` is
refused unless the last validation status is VALIDATED_IN_AVAILABLE_ENVIRONMENT,
PARTIALLY_VALIDATED or REQUIRES_HARDWARE_VALIDATION.

## Interfaces

```
python -m ava_graph debug --graph G.json --failure FID [--json]
python -m ava_graph patch propose --graph G.json --failure FID --repo REPO --out PATCHES
python -m ava_graph patch decide --dir PATCHES/P-... --decision approve_validation --engineer "Name"
python -m ava_graph patch status --dir PATCHES/P-...
```

API (no op applies or runs anything): `patch_status` (reader) and
`patch_decision` (admin; returns `pushed: false, merged: false`).
