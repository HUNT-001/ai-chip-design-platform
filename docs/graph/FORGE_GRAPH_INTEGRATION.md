# Forge integration

Code: `ava_graph/forge.py`. Tests: `tests/test_graph_forge_contract.py`.
Fixtures: `tests/fixtures/forge_contract/`.

AVA Triage for Jira (the Forge app, `HUNT-001/ava-triage-forge`) is a
separate repository. I read it at commit 26ff117 and changed nothing in it.

## The contract today

Forge has one inbound route, its `ava-ingest` webtrigger:

```
POST <webtrigger url>?run=<run id>
x-ava-token: <shared secret>
body: an AVA bug_report.json, at most 2,000,000 bytes
```

From each report Forge:

- rejects bodies that are empty, too large, not JSON, not an object, missing
  both `status` and `passed`, missing `mismatches`, or `passed: true` with
  mismatches
- groups mismatches into findings by signature
  `sha256("type|field|mnemonic")[:12]`
- labels each Jira issue `ava`, `ava-<type>`, `ava-instr-<mnemonic>`,
  `ava-sig-<signature>`, with any character outside `[a-zA-Z0-9_.-]` replaced
  by `-`
- stores `{sig, type, field, mnemonic}` in the issue property `ava`
- keys a test by `sha256("<reprocmd or empty>|<rtl_log basename>")[:16]`
- accepts run ids matching `^[\w.:-]{1,80}$`

## The adapter

| Function | What it does |
|---|---|
| `parse_report(bytes)` | Forge's acceptance rules: a report Forge rejects is rejected here, with the same reason |
| `findings(report)` | Forge's grouping: one entry per signature in first-seen order, with occurrence count and labels |
| `test_key(report)`, `labels(finding)`, `check_run_id(id)` | Forge's keys and limits |
| `forge_event(graph, execution_id)` | the request to send for an execution already in the graph: run id = execution id, the path and sha256 of the sealed bug report, the execution's trust, and "send only if the sha256 still matches" |
| `context_for_signature(graph, sig)` | what the graph knows about the Jira issue `ava-sig-<sig>`: confirmed (failure count, executions, tests, first and last seen, commits), inferred (annotated modules, with the basis), the root-cause verdict of the latest failure, and the weakest trust |

The graph and Forge use the same signature, so a Jira issue maps to exactly
one Bug node, with no lookup table.

## How the match is proved

`tests/fixtures/forge_contract/golden.json` was produced by Forge's own
`src/core/triage.js`, run by `make_golden.mjs` with Node, over 26 reports:

- Forge's 4 test fixtures, copied unchanged
- 18 real reports from the Ibex campaign at da660a4f
- 4 bad reports written by hand (not JSON, passed with mismatches, no status,
  an array)

The Python adapter gives the same findings, labels, test keys and rejections
on all 26. A live test (`test_live_forge_code_agrees`) runs Forge's code again
and compares; it is skipped unless `node` and `AVA_FORGE_DIR` are set. I ran it
here with both and it passed.

One small difference: Forge checks the size limit on string length and Python
on bytes. They are the same for ASCII reports, which AVA writes.

Regenerate the golden file (needs Node 18 or later and a Forge checkout):

```
AVA_FORGE_DIR=/path/to/ava-triage-forge node tests/fixtures/forge_contract/make_golden.mjs tests/fixtures/forge_contract/golden.json
```

## The missing contract

Forge's webtrigger takes a bare bug report. It has no execution record, no
record digest and no commit. The graph only takes sealed execution records
(the Day 3 trust model), so a report that reaches Forge that way cannot become
an Execution in the graph. The adapter does not invent one:
`context_for_signature` answers `known: false` with "no failure with this
signature has been ingested from a sealed record".

Today the link only works one way: the graph can tell Forge what to send and
what it knows about an issue, but Forge cannot hand the graph something it
can trust.

## Proposed Forge change (not made)

If you want both directions, the smallest change on the Forge side would be:

1. accept an optional `record_digest` and `commit` in the query string, checked
   against `^[0-9a-f]{64}$` and `^[0-9a-f]{7,40}$`
2. store them in the issue property `ava` next to `sig`
3. show them on the issue panel as "from sealed record <digest>"

Forge would still not verify the record, and it should not claim to. The
digest only lets the graph find the record and check it. This needs your
decision and a change in the Forge repository, so I have not made it.
