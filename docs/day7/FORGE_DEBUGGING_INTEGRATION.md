# Forge debugging integration (platform side only)

Decision X7 holds: no new Forge features before the M7 milestone (Dec 21).
Day 7 adds the platform contract, API operations and a handoff; the Forge
repository (`ava-triage-forge`) was not changed, and no second UI was built.
The panel extends the Day 6 explanation panel on the existing `ava-sig-<signature>`
Forge issue.

## Payload: `forge.debug_panel(g, signature, patch_root)` (`ava-debug/1.0`)

| What the engineer inspects | Field |
|---|---|
| original execution | `original_execution` (execution, test, commit) |
| failure details | `failure` (id, signatures) |
| provenance and evidence | `provenance`, `evidence` (first 20 items) |
| hypotheses | `hypotheses`, `conclusion` (tier, rationale, missing evidence) |
| diagnostic tests | `diagnostic_tests` (recommended, `executed: false`) |
| patch and diff | `patches[].diff` (first 8,000 characters, `diff_truncated`), `before_after` |
| validation progress | `patches[].validation.progress` (steps completed) |
| final results | `patches[].validation.status`, per-test before and after, new failures |
| remaining risks | `patches[].risks` (side effects; missing elaboration) |
| audit | `patches[].audit` and `audit_chain_ok` |
| approval checkpoints | `checkpoints`, `patches[].next_actions` |

The payload is read-only and capped at 120,000 bytes (it drops hypothesis
detail and evidence beyond 5 items, and sets `truncated`, when larger). A patch
whose files fail their digest or chain check appears as `state: UNTRUSTED` with
the problem, never with its diff.

## API operations

| Op | Role | Effect |
|---|---|---|
| `debug_failure` | reader | the 9-step report; `format: markdown` adds the rendered text |
| `forge_debug_panel` | reader | the payload above for a 12-hex signature |
| `patch_status` | reader | record, state, validation result, audit log and chain check |
| `patch_decision` | admin | `approve_validation`, `accept` or `reject` by a named engineer; 409 if the state machine refuses; always returns `pushed: false, merged: false` |

No op runs a test, applies a patch, pushes or merges. Validation runs only from
the CLI or Python on a machine the engineer chose.

## Approval checkpoints

1. **Before validation**: an engineer approves; until then `validate` refuses.
2. **After validation**: an engineer accepts or rejects. Accept is refused unless
   the status is VALIDATED_IN_AVAILABLE_ENVIRONMENT, PARTIALLY_VALIDATED or
   REQUIRES_HARDWARE_VALIDATION.
3. **Outside AVA**: applying an accepted patch to a real branch, pushing and
   merging are the engineer's own steps with their own tools.

## Forge-side work after M7 (not done)

Handoff `HANDOFF_H4_FORGE_DEBUG_PANEL.md` (in the coordination folder) lists the
Forge changes: render the panel sections on the issue, show `next_actions` as
buttons that call `patch_decision` with the engineer's identity, show
`UNTRUSTED` patches as warnings, and never cache or edit diffs on the Forge side.
