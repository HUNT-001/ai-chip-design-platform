#!/usr/bin/env bash
# Run each validation ELF on the Verilator simple_system built by build_ibex.sh.
# Run from the repo root.  Each program runs in its own directory, because the
# tracer always writes trace_core_00000000.log into the working directory.
#
# --rvfi runs the same programs on the simulator with the RVFI recorder bound
# in (validation/ibex/rvfi/), and writes work/ibex_val/<name>.rvfi.jsonl.  It
# writes nothing the text-trace path writes.  PROGRAMS names the programs; by
# default these are the four and trap and irq.
set -euo pipefail
OUT=${OUT:-work/ibex_val}
SIM=$(pwd)/work/ibex/build/lowrisc_ibex_ibex_simple_system_0/sim-verilator/Vibex_simple_system

if [ $# -gt 0 ]; then
  [ "$*" = --rvfi ] || { echo "run_ibex.sh: unrecognized argument: $*" >&2; exit 1; }
  HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
  RVFI_SIM=$(pwd)/work/ibex_rvfi/Vibex_simple_system
  # Rebuild when the recorder or the build it is copied from is newer.
  if ! { [ -x "$RVFI_SIM" ] && [ "$RVFI_SIM" -nt "$HERE/rvfi/ava_rvfi_tracer.sv" ] &&
         [ "$RVFI_SIM" -nt "$SIM" ]; }; then
    bash "$HERE/rvfi/build_rvfi.sh"
  fi
  for name in ${PROGRAMS:-arith_branch muldiv loadstore csr trap irq}; do
    d="$OUT/$name.rvfi"
    rm -rf "$d" "$OUT/$name.rvfi.jsonl"; mkdir -p "$d"
    elf=$(realpath "$OUT/$name.elf")
    set +e
    (cd "$d" && timeout 120 "$RVFI_SIM" --term-after-cycles=100000 --meminit=ram,"$elf" > sim.stdout 2>&1)
    rc=$?
    set -e
    [ "$rc" -eq 0 ] || { echo "run_ibex.sh: $name: the simulator exited $rc" >&2; exit 1; }
    "${PYTHON:-python3}" "$HERE/rvfi/rvfi_to_commitlog.py" "$d/rvfi_events.jsonl" -o "$OUT/$name.rvfi.jsonl"
    echo "$name rvfi rc=$rc records=$(($(wc -l < "$OUT/$name.rvfi.jsonl") - 1)) halted=$(grep -c 'Terminating simulation by software request' "$d/sim.stdout")"
  done
  exit 0
fi

for name in arith_branch muldiv loadstore csr; do
  d="$OUT/$name.ibex"
  rm -rf "$d"; mkdir -p "$d"
  elf=$(realpath "$OUT/$name.elf")
  set +e
  (cd "$d" && timeout 120 "$SIM" --term-after-cycles=100000 --meminit=ram,"$elf" > sim.stdout 2>&1)
  rc=$?
  set -e
  cp "$d/trace_core_00000000.log" "$OUT/$name.ibex.log"
  echo "$name ibex rc=$rc trace_lines=$(wc -l < "$OUT/$name.ibex.log") halted=$(grep -c 'Terminating simulation by software request' "$d/sim.stdout")"
done
