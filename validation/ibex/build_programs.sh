#!/usr/bin/env bash
# Assemble the Ibex validation programs.  Run from the repo root.  trap and irq
# are for the RVFI channel; their sources are in validation/ibex/rvfi/.
# Output: work/ibex_val/<name>.elf (gitignored).
set -euo pipefail
SRC=validation/ibex/programs
OUT=${OUT:-work/ibex_val}
mkdir -p "$OUT"
for name in arith_branch muldiv loadstore csr trap irq; do
  case $name in trap|irq) dir=validation/ibex/rvfi ;; *) dir=$SRC ;; esac
  riscv64-unknown-elf-gcc -march=rv32im_zicsr -mabi=ilp32 -nostdlib -static \
    -I "$SRC" -T "$SRC/link.ld" "$dir/$name.S" -o "$OUT/$name.elf"
  echo "$OUT/$name.elf"
done
