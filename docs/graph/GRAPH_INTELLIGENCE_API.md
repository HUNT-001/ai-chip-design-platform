# Graph intelligence API

Code: `ava_graph/api.py` (service and WSGI app), `ava_graph/__main__.py`
(command line). Tests: `tests/test_graph_api.py`, `tests/test_graph_cli.py`.

The repository has no web framework (`requirements.txt` lists FastAPI as not
yet implemented), so the API is a plain service,
`GraphService.handle(token, request) -> response`, with two adapters that add
no dependency: the `python -m ava_graph` command line and a standard-library
WSGI app.

## Operations

There is no endpoint that runs a query string, a traversal pattern or code.
Every operation has a fixed argument schema.

| Operation | Role | Arguments | Paged list |
|---|---|---|---|
| `stats` | reader | none | |
| `execution_relationships` | reader | `execution_id` | `failures` |
| `failures` | reader | `signature` (12 hex) or `test` | `failures` |
| `trace_failure` | reader | `failure` (node id) or `execution_id` + `index` | |
| `correlate_failures` | reader | `failures` (2 to 50 node ids), `depth` 1 to 6 | |
| `investigate_regression` | reader | failure, `baseline_outcomes`, `max_commits` 1 to 2000 | `candidate_causes` |
| `module_impact` | reader | `module`, optional `repo`, `path`, `depth` 1 to 8 | `dependents` |
| `commit_impact` | reader | `commit` (7 to 40 hex, unique prefix), `depth` 1 to 6 | `modules` |
| `root_cause_report` | reader | failure, `baseline_outcomes` | |
| `forge_context` | reader | `signature` (12 hex), `baseline_outcomes` | |
| `ingest_execution` | ingester | `record` (a sealed AVA execution record), `run_dir` under the ingest root | |
| `save` | admin | none | |

`baseline_outcomes` is a list drawn from `pass`, `incomplete`, `error`; the
default is `["pass"]`. Roles are ordered: an admin can do anything an
ingester can, and an ingester anything a reader can.

## Request and response

HTTP: `POST /` with `Authorization: Bearer <token>` and a JSON body.

```json
{"op": "root_cause_report",
 "args": {"execution_id": "20261216T162507Z-a9a98a56759a42d4", "index": 0,
          "baseline_outcomes": ["pass", "incomplete"]}}
```

Success:

```json
{"ok": true, "op": "...", "result": {...},
 "meta": {"revision": 7, "visited": 412, "page": 1, "page_size": 50, "total": 3, "next_page": null}}
```

Error, with the HTTP status:

```json
{"ok": false, "op": "...", "error": {"code": "not_found", "message": "no such failure"}, "status": 404}
```

| Code | HTTP | When |
|---|---|---|
| `bad_request` | 400 | unknown operation, wrong argument type, form or range, ambiguous commit prefix, quarantined record |
| `unauthorized` | 401 | no token, or a token the service does not know |
| `forbidden` | 403 | the role is too low, or the service has no ingest root or snapshot path |
| `not_found` | 404 | the failure, execution, commit, module or run directory does not exist |
| `too_large` | 413 | the request is over 4,000,000 bytes |
| `limit` | 422 | the question would visit more of the graph than the budget allows |
| `rate_limited` | 429 | more than the per-token rate (default 120 a minute) |
| `conflict` | 409 | a record with the same execution id but a different digest |
| `internal` | 500 | anything unexpected; the message names the exception type only, never a traceback |

All arguments are checked before anything is looked up, so a bad argument
gives `bad_request` even when the subject does not exist either.

## Limits

- request body: 4,000,000 bytes
- strings: 1 to 256 characters; ids and hashes checked against their form
- lists: at most 50 items
- page size: 1 to 100, default 50
- traversal budget per request: 20,000 nodes visited, depth 8, 500 results.
  Passing the node limit stops the query with `limit`; passing the result
  limit truncates the list and says so
- rate: 120 requests per token per minute, set with `--rate`

## Access control

Tokens are never stored. The service holds a map from the sha256 of each
token to its role, and compares hashes in constant time. Make the hash with:

```
python -m ava_graph token-hash      # reads the token from stdin, at least 16 characters
```

and put it in a tokens file: `{"<sha256>": "reader"}`.

## Audit log

One JSON line per request, accepted or refused:

| Field | Content |
|---|---|
| `time` | UTC |
| `token` | first 12 hex characters of the token's hash, never the token |
| `role`, `op` | as resolved |
| `args_sha256` | hash of the arguments, without any record body |
| `ids` | short scalar arguments (ids, shas, page numbers) |
| `record_digest` | for an ingest, the record's digest; the record itself is never logged |
| `outcome` | `ok` or the error code |
| `ms`, `visited`, `revision` | duration, nodes visited, graph revision |

## Ingest through the API

`ingest_execution` only works if the service was started with an ingest root.
`run_dir` must resolve inside it (`../` is refused), and the artifacts are
re-hashed from that directory, so a caller cannot point the service at files
elsewhere. The record goes through the same Day 3 validation as the command
line: an invalid record is quarantined, a known record with the same digest is
`unchanged`, and the same id with a different digest is a `conflict`. Each
change is appended to the snapshot's journal.

## Running it

```
python -m ava_graph serve --graph sample_graph.json --tokens tokens.json --audit-log audit.jsonl
```

It listens on 127.0.0.1:8765. It refuses a non-loopback host such as
0.0.0.0 unless `--allow-remote` is given, because the built-in server has no
TLS. For anything beyond your own machine, put it behind a proxy with TLS.

One question without a server:

```
python -m ava_graph query --graph sample_graph.json trace_failure --args '{"execution_id": "...", "index": 0}'
```

On Windows, quoting JSON on the command line is awkward, so put the
arguments in a file and pass `--args @args.json`.

## What is tested

`tests/test_graph_api.py` (23 tests): missing and unknown tokens, each role,
argument validation (including an SQL-injection-shaped commit), not found,
pagination, the budget limit, the per-token rate, the size limit, internal
errors without leaks, audit lines with no token or record body, the WSGI app,
ingest confined to the ingest root, unchanged, conflict, quarantine, journal
and reload. `tests/test_graph_cli.py` covers `query`, `audit`, `schema` and
the refusal to serve on 0.0.0.0.
