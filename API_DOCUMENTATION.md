# API documentation

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

The full reference is [`docs/day10/FINAL_API_REFERENCE.md`](docs/day10/FINAL_API_REFERENCE.md). The graph schema is printed by `python3 -m ava_graph schema --markdown`.

| Surface | Start | Auth | Writes |
|---|---|---|---|
| Graph API | `python3 -m ava_graph serve --graph G --tokens T --audit-log A` | bearer token; reader/ingester/admin | ingest (ingester); patch and campaign decisions, save (admin) |
| Workspace | `python3 -m ava_graph workspace --workspace W --tokens T` | bearer token | none |
| CLI | `python3 -m ava_graph <command>` | local user | workflow state, campaigns, patches |

Example:

```bash
curl -s -X POST http://127.0.0.1:8765/api/workspace \
  -H "Authorization: Bearer $TOKEN" -d '{"op":"view","args":{"project":"tinysoc-c"}}'
```

Every answer has `ok`, `op`, `request_id`, and either `result` or `error` (`code`, `message`, `error_class`). Nothing returns a traceback.
