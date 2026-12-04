#!/usr/bin/env bash
# Run each validation ELF on Spike with the memory map of Ibex simple_system.
# Run from the repo root after build_programs.sh.  Spike writes the commit log
# to stderr; stdout is kept separately so a non-empty one is noticed.
#
# Spike is pinned by sha256 (#206): a binary at $SPIKE that doesn't match
# PINNED_SPIKE_SHA256 is refused before anything runs.  To run a different,
# verified build, pass --spike-sha <its own sha256> -- the override is
# recorded in $OUT/spike.sha256 next to the actual and pinned hashes.
set -euo pipefail

# sha256 of /usr/local/bin/spike (Spike RISC-V ISA Simulator 1.1.1-dev),
# recorded 2026-12-05. See validation/ibex/PROVENANCE.md.
PINNED_SPIKE_SHA256=e2c2f472585620acae0915a1925e8daa8f68470edba71c0de544efb43b45c478

OUT=${OUT:-work/ibex_val}
SPIKE=${SPIKE:-spike}
OVERRIDE_SHA256=""

while [ $# -gt 0 ]; do
  case "$1" in
    --spike-sha)
      OVERRIDE_SHA256=${2:-}
      [ -n "$OVERRIDE_SHA256" ] || { echo "run_spike.sh: --spike-sha needs a value" >&2; exit 1; }
      shift 2
      ;;
    --spike-sha=*)
      OVERRIDE_SHA256=${1#--spike-sha=}
      shift
      ;;
    *)
      echo "run_spike.sh: unrecognized argument: $1" >&2
      exit 1
      ;;
  esac
done

if [[ "$SPIKE" == */* ]]; then
  SPIKE_PATH=$SPIKE
else
  SPIKE_PATH=$(command -v -- "$SPIKE" 2>/dev/null) || {
    echo "run_spike.sh: cannot find '$SPIKE' on PATH" >&2
    exit 1
  }
fi
if [ ! -r "$SPIKE_PATH" ]; then
  echo "run_spike.sh: cannot read Spike binary at $SPIKE_PATH" >&2
  exit 1
fi

# GNU sha256sum prefixes the line with "\" when the path needs escaping (e.g.
# a Windows path with backslashes under Git Bash); strip that marker, not
# just whitespace, so the comparison below isn't comparing against a hash
# with a stray leading backslash.
ACTUAL_SHA256=$(sha256sum "$SPIKE_PATH" | cut -d' ' -f1)
ACTUAL_SHA256=${ACTUAL_SHA256#\\}
EXPECTED_SHA256=$PINNED_SPIKE_SHA256
[ -n "$OVERRIDE_SHA256" ] && EXPECTED_SHA256=$OVERRIDE_SHA256

if [ "$ACTUAL_SHA256" != "$EXPECTED_SHA256" ]; then
  if [ -n "$OVERRIDE_SHA256" ]; then
    echo "run_spike.sh: refusing to run $SPIKE_PATH: its sha256 $ACTUAL_SHA256 does not match" \
         "the --spike-sha override $OVERRIDE_SHA256." >&2
  else
    echo "run_spike.sh: refusing to run $SPIKE_PATH: its sha256 $ACTUAL_SHA256 does not match" \
         "the pinned $PINNED_SPIKE_SHA256 (validation/ibex/PROVENANCE.md)." \
         "Pass --spike-sha $ACTUAL_SHA256 to run this exact binary anyway." >&2
  fi
  exit 1
fi

mkdir -p "$OUT"
{
  echo "spike_path=$SPIKE_PATH"
  echo "spike_sha256=$ACTUAL_SHA256"
  echo "pinned_sha256=$PINNED_SPIKE_SHA256"
  echo "override_sha256=$OVERRIDE_SHA256"
} > "$OUT/spike.sha256"

for name in arith_branch muldiv loadstore csr; do
  set +e
  timeout 60 "$SPIKE" --isa=rv32imc --priv=m -m0x20000:0x1000,0x100000:0x100000 \
    --pc=0x100080 --log-commits "$OUT/$name.elf" \
    2> "$OUT/$name.spike.log" > "$OUT/$name.spike.stdout"
  rc=$?
  set -e
  echo "$name spike rc=$rc lines=$(wc -l < "$OUT/$name.spike.log") stdout_bytes=$(wc -c < "$OUT/$name.spike.stdout")"
done
