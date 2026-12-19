# Demo environment setup

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

Everything here runs from a checkout of this repository with Python 3.10–3.13 and git. No package outside the standard library is needed for the demo; the full test suite needs `pytest`.

## Install

```bash
git clone https://github.com/HUNT-001/ai-chip-design-platform.git
cd ai-chip-design-platform
python3 -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
python3 -m pip install pytest                          # only for the tests
```

Windows: run the same commands in PowerShell with `python` instead of `python3`, or in WSL. The fixture repository uses `core.autocrlf=false`, so line endings do not change digests.

## Configuration

| Item | Where | Default |
|---|---|---|
| Workspace directory | `--workspace` | `/tmp/ava-demo` in `make demo` |
| Seed | `--seed` | 7 |
| Tokens | `<workspace>/tokens.json` (`{sha256: role}`) | one reader token, printed once by `demo setup` |
| Port | `workspace --port` | 8765 on 127.0.0.1 |
| Ibex sample (optional) | `--ibex-graph` | not registered |

No secrets are needed. The token printed by `demo setup` is the only credential, and only its hash is stored.

## Initialise

```bash
python3 -m ava_graph demo setup --workspace /tmp/ava-demo
# optional genuine data: the Day 4 Ibex graph snapshot
python3 -m ava_graph demo setup --workspace /tmp/ava-demo --ibex-graph sample_graph.json.gz
```

This creates the database equivalent (files): two synthetic projects with a git repository, 91 sealed fixture runs each, and a graph built from them. Graph initialisation is part of setup. Measured: about 25 s on a 4-vCPU container.

## Run the scenarios

```bash
python3 -m ava_graph demo tour --workspace /tmp/ava-demo --out /tmp/ava-demo.tour
python3 -m ava_graph workspace --workspace /tmp/ava-demo --tokens /tmp/ava-demo/tokens.json
# open http://127.0.0.1:8765/ and paste the reader token
```

Or all of it: `bash scripts/demo10.sh /tmp/ava-demo` (`make demo`).

## Clean up

```bash
python3 -m ava_graph demo clean --workspace /tmp/ava-demo     # make demo-clean
```

`clean` deletes only a directory that holds `projects/` and nothing else beyond `tokens.json`, `audit.txt` and `README.txt`.

## What this environment does not include

Verilator, Spike, Vivado, an FPGA board, the Ibex repository, or the Atlassian Forge app. The synthetic runner stands in for a simulator and says so in every record (`tinysim-c`).
