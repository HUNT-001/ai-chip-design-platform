# Forge integration

Code: `ava_graph/forge.py`. Tests: `tests/test_graph_forge_contract.py`.
Fixtures: `tests/fixtures/forge_contract/`.

AVA Triage for Jira (the Forge app, `HUNT-001/ava-triage-forge`) is a
separate repository. I read it at commit 26ff117 for Day 4 and at 482501a
(Dec 17) for the `ci` object below, and changed nothing in it.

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
- since 53d7cd0, keeps an optional top-level `ci` object (provider `github` or
  `bitbucket`, workspace, repo_full_name, commit, branch, pr_id, pipeline_uuid,
  build_number), validated field by field and at most 2048 bytes; keys it does
  not know are dropped, and a bad value rejects the report. It shows the
  commit, with a link, on the issue and in the Confluence sign-off.

## The adapter

| Function | What it does |
|---|---|
| `parse_report(bytes)` | Forge's acceptance rules: a report Forge rejects is rejected here, with the same reason |
| `findings(report)` | Forge's grouping: one entry per signature in first-seen order, with occurrence count and labels |
| `test_key(report)`, `labels(finding)`, `check_run_id(id)` | Forge's keys and limits |
| `parse_ci(raw)` | Forge's `parseCi`: the same fields, limits and error messages |
| `forge_event(graph, execution_id)` | the request to send for an execution already in the graph: run id = execution id, the path and sha256 of the sealed bug report, the execution's trust, and the `ci` object (below) |
| `forge_body(event, report_bytes)` | the exact bytes to POST: the sealed report, refused if its sha256 changed, with the event's `ci` added |
| `context_for_signature(graph, sig)` | what the graph knows about the Jira issue `ava-sig-<sig>`: confirmed (failure count, executions, tests, first and last seen, commits), inferred (annotated modules, with the basis), the root-cause verdict of the latest failure, and the weakest trust |

The graph and Forge use the same signature, so a Jira issue maps to exactly
one Bug node, with no lookup table.

## How the match is proved

`tests/fixtures/forge_contract/golden.json` was produced by Forge's own
`src/core/triage.js` at 482501a, run by `make_golden.mjs` with Node, over 33
reports:

- Forge's 4 test fixtures, copied unchanged
- 18 real reports from the Ibex campaign at da660a4f
- 4 bad reports written by hand (not JSON, passed with mismatches, no status,
  an array)
- 7 copies of `bug_report_reg.json` with a hand-written `ci` object: kept
  fields, dropped keys, empty values, and 4 rejections

The Python adapter gives the same findings, labels, test keys, `ci` objects
and rejections on all 33. The 26 Day 4 reports gave identical answers at
26ff117 and 482501a. A live test (`test_live_forge_code_agrees`) runs Forge's code again
and compares; it is skipped unless `node` and `AVA_FORGE_DIR` are set. I ran it
here with both and it passed.

One small difference: Forge checks the size limit on string length and Python
on bytes. They are the same for ASCII reports, which AVA writes.

Regenerate the golden file (needs Node 18 or later and a Forge checkout):

```
AVA_FORGE_DIR=/path/to/ava-triage-forge node tests/fixtures/forge_contract/make_golden.mjs tests/fixtures/forge_contract/golden.json
```

## The commit, sent through `ci`

`forge_event` reads the execution's recorded source revision and builds the
`ci` object Forge accepts:

- `commit`: the revision's commit, only when the record says the tree was
  clean. A dirty or unknown tree sends no commit, because the commit alone
  would not describe what ran; `ci_note` says why.
- `provider: github` and `repo_full_name`: only when the record's remote is a
  github.com URL (https or ssh). Any other host names no repository.

`forge_body` checks the report's bytes against the sealed sha256, adds `ci`,
and checks the result against Forge's rules again. A report that already
carries a different `ci` is refused rather than overwritten.

From the command line (it writes the body and sends nothing):

```
python -m ava_graph forge-body --graph graph.json --execution <id> \
       --report runs/<id>/bug_report.json --out body.json
```

`test_forges_own_code_keeps_the_commit_we_send` runs the whole path on a
sealed record (record, graph, `forge_event`, `forge_body`) and then Forge's own
`parseReport`, `findings` and `testKey` on the exact bytes. It passed here
with Forge at 482501a and Node 22.

## What is still missing

Forge keeps no record digest: `record_digest` inside `ci` is dropped, like
any key Forge does not know. So the link is still one way. The graph can tell
Forge what ran and at which commit, but a report that reaches Forge cannot be
traced back to its sealed record from Forge alone, and a report sent without
a record still cannot become an Execution in the graph.
`context_for_signature` answers `known: false` for such a report.

## Proposed Forge change (not made)

The smallest change on the Forge side would be one more `ci` field,
`record_digest`, checked against `^[0-9a-f]{64}$` and shown on the issue as
"from sealed record <digest>". Forge would still not verify the record, and it
should not claim to. This needs your decision and a change in the Forge
repository, so I have not made it.
