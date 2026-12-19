#!/usr/bin/env bash
# Fresh Day 10 demonstration: set up a workspace, run the four scenarios, print how to open the workspace.
#   bash scripts/demo10.sh [workspace_dir] [ibex_sample_graph(.json|.json.gz)]
# Synthetic tinysoc-c design; no Verilator, Spike, Vivado or hardware is used.
set -eu
PY="${PYTHON:-python3}"
WS="${1:-${TMPDIR:-/tmp}/ava-demo}"
IBEX="${2:-}"
if [ -d "$WS/projects" ]; then $PY -m ava_graph demo clean --workspace "$WS"; fi
if [ -n "$IBEX" ]; then
  $PY -m ava_graph demo setup --workspace "$WS" --ibex-graph "$IBEX" | tee "$WS.setup.json"
else
  $PY -m ava_graph demo setup --workspace "$WS" | tee "$WS.setup.json"
fi
$PY -m ava_graph demo tour --workspace "$WS" --out "$WS.tour"
echo
echo "Open the workspace (the reader token is in the setup output above, shown once):"
echo "  $PY -m ava_graph workspace --workspace $WS --tokens $WS/tokens.json   # then http://127.0.0.1:8765/"
echo "Remove it:  $PY -m ava_graph demo clean --workspace $WS"
