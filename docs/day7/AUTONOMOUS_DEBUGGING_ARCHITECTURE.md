# Debugging workflow architecture (Day 7)

"Autonomous" here means the engine gathers evidence, ranks causes and drafts a
patch without being asked step by step. It never applies a patch to a tracked
branch, pushes, merges or decides acceptance. Every irreversible step waits for
a named engineer.

## Components

| Module | Role | Runs code? |
|---|---|---|
| `intel/debug.py` | the 9-step investigation; returns `ava-debug-report/1.0` | no |
| `intel/investigate.py` | hypotheses, evidence, tiers (Day 6, amended) | no |
| `intel/patch.py` | patch proposal, diff safety, isolation, state machine, audit log | git only |
| `intel/patch_validation.py` | runs a patch in throwaway worktrees and grades it | yes, through an injected runner |
| `forge.py` `debug_panel` | read-only payload for the Forge issue | no |
| `api.py` ops | `debug_failure`, `forge_debug_panel`, `patch_status` (reader); `patch_decision` (admin) | no |
| `__main__.py` | `ava debug`, `ava patch propose/decide/status/validate` | `validate` only |

No API op runs a test or applies a patch. Validation runs only from the CLI or
Python, on a machine the engineer chose.

## The nine steps

`debug_failure(g, failure)` runs each step through an audit trail (step, query,
arguments, what was found, milliseconds):

1. **Execution and evidence**: `history.facts` plus `EXECUTION_PRODUCES_EVIDENCE`.
2. **Provenance**: completeness and integrity. SHA-256 digests show the bytes did
   not change since recording; they are not signatures and prove nothing about
   who recorded them.
3. **RTL modules and dependencies**: recorded source paths mapped to repo paths,
   `FILE_CONTAINS_MODULE`, `MODULE_DEPENDS_ON_MODULE`.
4. **Revision changes**: baseline, failure class, source files whose digests
   differ (`changed_files`), intervening commits.
5. **History**: timeline of the test, same-signature runs, fixes seen, related
   clusters.
6. **Ranked hypotheses**: `investigate.investigate`.
7. **Supporting, contradicting and set-aside evidence** per hypothesis.
8. **Diagnostic tests**: `recommend_tests` for the changed files plus a next step
   per hypothesis. Marked `executed: false`: these are recommendations.
9. **Structured report**: JSON, plus `render_markdown`.

## Evidence tiers

| Tier | Meaning | Required |
|---|---|---|
| confirmed | an independent check agrees | commit or environment cause: the failure reproduced. Configuration cause: a control run without the fault passed at the same setup and the failure reproduced |
| strongly_supported | one cause explains every recorded difference | complete, clean provenance; a single candidate; no unexplained contradiction |
| weak | plausible, rests on inferred links (design annotations) or several candidates | |
| insufficient_evidence | the evidence cannot decide | incomplete, dirty or weak-trust runs; no baseline; disputed results |

A known injected fault is never confirmed because its label is in the
configuration; see `DAY_7_DAY_6_AUDIT.md` F1.

## Patch life cycle

```
PROPOSED --approve_validation(engineer)--> APPROVED_FOR_VALIDATION
APPROVED_FOR_VALIDATION --validate(system)--> VALIDATED (with a status)
VALIDATED --accept(engineer)--> ACCEPTED     (only for an acceptable status)
any of the above --reject(engineer)--> REJECTED
```

Acceptance records a decision. It does not merge, push or edit any tracked
branch; the engineer applies an accepted patch with their own tools.

## Data that leaves the engine

Patch directories (`patch.json`, `patch.diff`, `audit.jsonl`,
`validation.json`, `runs/*.json`, optional `handoff_validate.sh`) live under a
patch root the operator chooses, outside the repository.
