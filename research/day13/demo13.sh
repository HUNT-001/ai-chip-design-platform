#!/usr/bin/env bash
# Day 13 end-to-end demonstrations, run for real (no stand-in tools).
#
#   bash research/day13/demo13.sh <out_dir> [work_dir]
#
# A: FuseSoC resolves phase3/ava_phase3_alu.core -> AVA plans, approves and runs a
#    Verilator campaign -> normalized executions + VOE -> graph -> trace -> status
#    (the Forge service view) -> reproduce the simulation from its record.
# B: a cocotb campaign on the bug-injected ALU -> per-test results -> executions ->
#    graph -> failure trace -> reproduce the cocotb run.
# Needs verilator, fusesoc and cocotb on PATH; run from a clean checkout (the
# records note a dirty tree and reproduction refuses one).  Each command is echoed
# before it runs; its stdout goes to <out_dir>/<step>.json.
set -euo pipefail
OUT="$(mkdir -p "${1:?out_dir}" && cd "$1" && pwd)"
W="${2:-$(mktemp -d)}"; mkdir -p "$W"
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO"
PY="${PYTHON:-python3}"
step() { local name="$1"; shift; echo "\$ $*" | tee -a "$OUT/commands.txt"; set +e; "$@" > "$OUT/$name.json"; local rc=$?; set -e; echo "  exit $rc" | tee -a "$OUT/commands.txt"; return 0; }
field() { "$PY" -c "import json,sys; print(json.load(open(sys.argv[1]))$2)" "$OUT/$1.json"; }
: > "$OUT/commands.txt"
echo "# repo $(git rev-parse HEAD) dirty=$(test -z "$(git status --porcelain)" && echo no || echo yes)" | tee -a "$OUT/commands.txt"

step A0_tools "$PY" -m ava_graph.eda tools
step A1_fusesoc "$PY" -m ava_graph.eda fusesoc-spec --repo "$REPO" --core-root phase3 \
  --vlnv ava:phase3:alu_tb:1.0.0 --target sim --tool verilator --work "$W/fz" \
  --template phase3/campaigns/day13_fusesoc_template.json --out "$W/a_spec.json"
cp "$W/a_spec.json" "$OUT/A1_resolved_spec.json"; cp "$W/fz/fusesoc_record.json" "$OUT/A1_fusesoc_record.json"
step A2_plan "$PY" -m ava_graph.vcampaign plan "$W/a_spec.json" --root "$W/root"
A="$(field A2_plan '["dir"]')"
step A3_approve "$PY" -m ava_graph.vcampaign approve "$A" --engineer "Pavan (demo)"
step A4_run "$PY" -m ava_graph.vcampaign run "$A" --repo "$REPO"
step A5_executions "$PY" -m ava_graph.eda executions "$A" --repo "$REPO"
cp "$A/executions.json" "$OUT/A5_executions_full.json"
step A6_ingest "$PY" -m ava_graph.eda ingest "$A" --repo "$REPO" --graph "$W/graph.json"
SIM="$(field A5_executions '["executions"][1]["execution_id"]')"
step A7_trace "$PY" -m ava_graph.eda trace --graph "$W/graph.json" --execution "$SIM"
step A8_status "$PY" -m ava_graph.vcampaign status "$A"
step A9_reproduce "$PY" -m ava_graph.vcampaign reproduce "$A" "$SIM" --repo "$REPO" --out "$W/repro_a" --confirm

step B1_plan "$PY" -m ava_graph.vcampaign plan phase3/campaigns/day13_cocotb_buggy.json --root "$W/root"
B="$(field B1_plan '["dir"]')"
step B2_approve "$PY" -m ava_graph.vcampaign approve "$B" --engineer "Pavan (demo)"
step B3_run "$PY" -m ava_graph.vcampaign run "$B" --repo "$REPO"
step B4_executions "$PY" -m ava_graph.eda executions "$B" --repo "$REPO"
cp "$B/executions.json" "$OUT/B4_executions_full.json"
cp "$(ls "$B"/work/*cc-test*/results.canonical.json)" "$OUT/B4_results.canonical.json"
step B5_ingest "$PY" -m ava_graph.eda ingest "$B" --repo "$REPO" --graph "$W/graph.json"
FAILR="$("$PY" -c "import json,sys; a=json.load(open(sys.argv[1])); print(next(r['result_id'] for r in a['results'] if r['classification']=='FAIL'))" "$B/analysis.json")"
step B6_trace_failure "$PY" -m ava_graph.eda trace --graph "$W/graph.json" --result "$FAILR"
CC="$(field B4_executions '["executions"][1]["execution_id"]')"
step B7_reproduce "$PY" -m ava_graph.vcampaign reproduce "$B" "$CC" --repo "$REPO" --out "$W/repro_b" --confirm
echo "work dir: $W"
