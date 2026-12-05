#!/usr/bin/env bash
# Build simple_system again with ava_rvfi_tracer.sv bound in.  Run from the
# repo root, after build_ibex.sh.  Ibex's RTL and the original build are not
# touched: the fusesoc-generated sources and file list are copied to
# work/ibex_rvfi and one file is appended to the copy.
set -euo pipefail
WORK=${WORK:-work}
SRC=$WORK/ibex/build/lowrisc_ibex_ibex_simple_system_0/sim-verilator
DST=$WORK/ibex_rvfi
TRACER=$(pwd)/validation/ibex/rvfi/ava_rvfi_tracer.sv

[ -f "$SRC/lowrisc_ibex_ibex_simple_system_0.vc" ] || {
  echo "build_rvfi.sh: no build at $SRC; run validation/ibex/build_ibex.sh first" >&2
  exit 1
}
rm -rf "$DST"; mkdir -p "$DST"
cp -r "$SRC/src" "$SRC/util" "$SRC/Makefile" "$SRC/config.mk" \
  "$SRC/lowrisc_ibex_ibex_simple_system_0.vc" "$DST/"
cp "$TRACER" "$DST/ava_rvfi_tracer.sv"
echo "ava_rvfi_tracer.sv" >> "$DST/lowrisc_ibex_ibex_simple_system_0.vc"
make -C "$DST" > "$DST/build.out" 2>&1 || { tail -40 "$DST/build.out" >&2; exit 1; }
ls -l "$DST/Vibex_simple_system"
