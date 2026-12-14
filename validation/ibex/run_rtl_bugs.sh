#!/usr/bin/env bash
# Build Ibex once per real RTL bug in rtl_bugs/, and once unpatched as the
# control, run the programs on each build over the RVFI channel, and compare
# each with Spike's RVFI log (compare.py).  rtl_bugs.py then says which bugs
# each comparator caught.  Run from the repo root in WSL, after:
#
#   bash validation/ibex/build_ibex.sh        # work/ibex at the pinned commit
#   bash validation/ibex/build_programs.sh    # $OUT/<program>.elf
#   bash validation/ibex/run_spike_rvfi.sh    # then convert each to .spike_rvfi.jsonl
#
# Ibex's own tree and build are never touched: each variant copies the
# fusesoc-generated sources (as rvfi/build_rvfi.sh does), patches the copy and
# builds it.  A patch that does not apply, a build that fails, or a program
# with no RVFI log is recorded as an error for rtl_bugs.py; the script goes on
# to the next variant.
#
# Each build is a full Verilator compile.  JOBS (default: cores, capped at one
# per 2 GB of free RAM) sets make -j.  Builds are deleted after their programs
# run unless KEEP_BUILDS=1, so disk use stays at one build at a time.
#
# Exit: rtl_bugs.py's (0 all caught, 1 a miss or false alarm, 3 an error);
# 1 if the prerequisites above are missing, before anything is written.
set -euo pipefail
IBEX_COMMIT=041098fe2380124dea536a0985cb85469fb206c4
WORK=${WORK:-work}
OUT=${OUT:-work/ibex_val}
BUGS_OUT=${BUGS_OUT:-work/ibex_bugs}
PROGRAMS=${PROGRAMS:-arith_branch muldiv loadstore csr trap}
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PY=${PYTHON:-python3}
SRC=$WORK/ibex/build/lowrisc_ibex_ibex_simple_system_0/sim-verilator
TRACER=$HERE/rvfi/ava_rvfi_tracer.sv

die() { echo "run_rtl_bugs.sh: $*" >&2; exit 1; }

[ -f "$SRC/lowrisc_ibex_ibex_simple_system_0.vc" ] || die "no build at $SRC; run validation/ibex/build_ibex.sh first"
[ "$(git -C "$WORK/ibex" rev-parse HEAD)" = "$IBEX_COMMIT" ] || die "$WORK/ibex is not at $IBEX_COMMIT"
for p in $PROGRAMS; do
  [ -f "$OUT/$p.elf" ] || die "no $OUT/$p.elf; run validation/ibex/build_programs.sh"
  [ -f "$OUT/$p.spike_rvfi.jsonl" ] || die "no $OUT/$p.spike_rvfi.jsonl; run run_spike_rvfi.sh and convert (PROVENANCE.md)"
done
command -v patch > /dev/null || die "needs patch(1)"

if [ -z "${JOBS:-}" ]; then
  cores=$(nproc)
  free_gb=$(awk '/MemAvailable/ {print int($2 / 1048576)}' /proc/meminfo)
  JOBS=$(( free_gb / 2 )); [ "$JOBS" -ge 1 ] || JOBS=1; [ "$JOBS" -le "$cores" ] || JOBS=$cores
fi

mkdir -p "$BUGS_OUT"
for v in clean $("$PY" "$HERE/rtl_bugs.py" list); do
  vdir=${BUGS_OUT:?}/$v
  rm -rf "$vdir"; mkdir -p "$vdir/build"
  b=$vdir/build
  cp -r "$SRC/src" "$SRC/util" "$SRC/Makefile" "$SRC/config.mk" "$SRC/lowrisc_ibex_ibex_simple_system_0.vc" "$b/"
  cp "$TRACER" "$b/ava_rvfi_tracer.sv"
  echo "ava_rvfi_tracer.sv" >> "$b/lowrisc_ibex_ibex_simple_system_0.vc"

  if [ "$v" != clean ]; then
    # Patch the copy of the file the build compiles: the one the file list
    # names (a file can sit under more than one core in src/).
    target=$(sed -n 's#^diff --git a/\(rtl/[^ ]*\) b/.*#\1#p' "$HERE/rtl_bugs/$v.patch")
    mapfile -t hits < <(grep -E "(^|/)${target}\$" "$b/lowrisc_ibex_ibex_simple_system_0.vc" || true)
    if [ "${#hits[@]}" -ne 1 ]; then
      echo "the file list names $target ${#hits[@]} times, not once" > "$vdir/patch_failed"
      echo "$v: patch_failed" >&2; continue
    fi
    if ! patch --forward --batch "$b/${hits[0]}" < "$HERE/rtl_bugs/$v.patch" > "$vdir/patch.out" 2>&1; then
      head -1 "$vdir/patch.out" > "$vdir/patch_failed"; echo "$v: patch_failed" >&2; continue
    fi
  fi

  start=$SECONDS
  if ! make -C "$b" -j"$JOBS" > "$vdir/build.out" 2>&1; then
    tail -1 "$vdir/build.out" > "$vdir/build_failed"; echo "$v: build_failed" >&2; continue
  fi
  for p in $PROGRAMS; do
    d=$vdir/$p.run; mkdir -p "$d"
    elf=$(realpath "$OUT/$p.elf")
    # A buggy core may never reach the halt store: the cycle cap ends the run,
    # and the comparators judge what was retired.
    set +e
    (cd "$d" && timeout 300 "$(realpath "$b")/Vibex_simple_system" --term-after-cycles=100000 \
       --meminit=ram,"$elf" > sim.stdout 2>&1)
    rc=$?
    set -e
    if [ ! -s "$d/rvfi_events.jsonl" ]; then
      echo "simulator exit $rc, no rvfi_events.jsonl" > "$vdir/$p.error"; continue
    fi
    if ! "$PY" "$HERE/rvfi/rvfi_to_commitlog.py" "$d/rvfi_events.jsonl" -o "$vdir/$p.rvfi.jsonl" 2> "$d/convert.err"; then
      echo "rvfi_to_commitlog.py failed (simulator exit $rc)" > "$vdir/$p.error"; continue
    fi
    "$PY" "$HERE/compare.py" "$vdir/$p.rvfi.jsonl" "$OUT/$p.spike_rvfi.jsonl" \
      -o "$vdir/$p.rvfi.verdict.json" > "$d/compare.stdout" 2>&1 || echo "compare.py failed" > "$vdir/$p.error"
  done
  echo "$v: built and ran in $(( SECONDS - start ))s" >&2
  [ "${KEEP_BUILDS:-0}" = 1 ] || rm -rf "${vdir:?}/build"
done

set +e
"$PY" "$HERE/rtl_bugs.py" summarise --dir "$BUGS_OUT" --spike-dir "$OUT" -o "$BUGS_OUT/rtl_bugs.json"
exit $?
