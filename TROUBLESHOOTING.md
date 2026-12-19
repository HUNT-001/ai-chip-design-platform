# Troubleshooting

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

| Symptom | Cause | Fix |
|---|---|---|
| `refused: project tinysoc-c already exists` | the workspace was set up before | `python3 -m ava_graph demo clean --workspace W`, then set up again |
| `refused: ... is not a workspace` or `holds other files` on clean | `clean` deletes only a workspace directory | remove the extra files yourself, or pick the right directory |
| Workflow stops with `approval: awaiting_approval` | expected: a named engineer must approve | `workflow approve --by "name"`, then `workflow run` |
| `patch_validate: awaiting_approval` | expected | `workflow approve --what patch --by "name"`, then `workflow run` |
| `risk: blocked (no change ...)` | HEAD equals the verified revision | commit a change (`workflow change --scenario ...` on the demo) |
| `revision: blocked (no repository ...)` | an analysis-only project (for example the Ibex sample) | expected; it has no runner or repository here |
| `execute: unavailable` | no runner for this design here | only the synthetic fixture runs in this environment; Verilator/Spike runs belong on the laptop |
| A stage is `failed` with an `error_class` | the stage raised | read `workflow show --stage <name>`; fix, then `workflow reset --stage <name>` and `workflow run` |
| `a workflow run is already in progress` | another `workflow run` holds the lock | wait, or remove `workflow.lock` if that process is gone (stale locks expire after 10 minutes) |
| Workspace page says "Could not load projects" | wrong token, or the server's tokens file differs | use the token printed by `demo setup` for that workspace |
| `429 rate_limited` | 20 failed sign-ins a minute from one client | wait a minute |
| `run_tests.sh` refuses to run | pytest-asyncio or httpx missing | `bash scripts/release_check.sh`, or install them |
| CI fails on `test_cli_encoding_invariant` or `test_text_io_encoding` after adding a script | new file not listed, or a read without `encoding=` | add the `EXCLUDED` entry or the encoding; stage the file before running locally |
| Digest mismatch on Windows | a file written in text mode got CRLF | write bytes (`write_bytes`) for anything that is hashed |
