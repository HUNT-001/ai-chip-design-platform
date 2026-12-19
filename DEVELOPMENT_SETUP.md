# Development setup

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

## Requirements

| Need | For | Notes |
|---|---|---|
| Python 3.10–3.13, git | everything | the graph, intelligence, campaign, workflow and workspace code uses the standard library only |
| pytest | tests | `python3 -m pip install pytest` |
| pytest-asyncio, httpx | `tests/test_agents.py`, `tests/test_llm_handler_narrow.py` | optional; reported as not run without them |
| `requirements.txt` | the AVA orchestrator and agents | heavier; not needed for the platform demo |
| Verilator, Spike (WSL on Windows) | real tandem runs, `run_rtl_bugs.sh` | see `install_toolchain.sh` and `validation/ibex/` |

## First-time setup

```bash
git clone https://github.com/HUNT-001/ai-chip-design-platform.git
cd ai-chip-design-platform
python3 -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
python3 -m pip install pytest
make demo                                           # or: bash scripts/demo10.sh /tmp/ava-demo
```

Run every command from the repository root: `ava_graph` and `ava_evidence` are imported from the checkout (they are not installed as packages).

## Commands

| Task | Command |
|---|---|
| Demo workspace (fresh) | `make demo` (`DEMO_WS=/path` to choose where) |
| Serve the workspace | `make workspace`, then http://127.0.0.1:8765/ |
| Remove the demo workspace | `make demo-clean` |
| Run the workflow by hand | `python3 -m ava_graph workflow --help` |
| Graph API service | `python3 -m ava_graph serve --graph graph.json --tokens tokens.json --audit-log audit.txt` |
| One component: evidence | `python3 -m ava_evidence --help` |
| One component: campaigns | `python3 -m ava_graph campaign --help` |
| One component: debugging | `python3 -m ava_graph debug --help`, `patch --help` |
| Platform tests | `make test-platform` |
| Unit tests for one file | `python3 -m pytest tests/test_day10.py -q -p no:cacheprovider` |
| Supported suite with raw output | `make release-check` |
| Example reports | `python3 -m ava_graph demo tour --workspace /tmp/ava-demo --out /tmp/reports` |
| Day 9 performance run | `python3 -m ava_graph.bench.perf9 --out perf9.json` |
| Day 10 performance run | `python3 -m ava_graph.bench.perf10 --workspace /tmp/ava-perf --out perf10.json` |
| Clean caches | `make clean` |

## Tokens

```bash
python3 - <<'PY'
import secrets; print(secrets.token_urlsafe(24))
PY
echo '<token>' | python3 -m ava_graph token-hash        # put the hash in tokens.json: {"<hash>": "reader"}
```

Roles: `reader` < `ingester` < `admin`. Never commit a tokens file with real tokens' hashes for shared services.
