#!/usr/bin/env bash
# Local validation handoff for patch P-18b9b0360183.  Generated, NOT executed by AVA.
# Run from the repository root on a machine with the tools installed (WSL on
# Windows is fine).  Nothing here pushes, merges or touches your main worktree.
set -euo pipefail
PID=P-18b9b0360183
REV=575408168b2512f83deb8820d119caac32927a3a
WT=../ava-validate-$PID
CTL=../ava-control-$PID
PATCH="<tmp>/patches/n/P-18b9b0360183/patch.diff"
git worktree add -b ava-validate/$PID "$WT" "$REV"
git worktree add --detach "$CTL" "$REV"
git -C "$WT" apply --check "$PATCH"
git -C "$WT" apply "$PATCH"
git -C "$WT" -c user.name=ava-patch-engine -c user.email=ava-patch@localhost.invalid \
    commit -qam "ava-patch $PID (local, unreviewed)"
# 1. elaboration of the modified files
(cd "$WT" && verilator --lint-only -Wno-fatal rtl/alu_and.sv)
# 2. targeted, recommended and broader tests, patched and unpatched, same setup
#    (edit TESTS if your flow names tests differently)
# TESTS="t-and"
# run each in $WT (patched) and in $CTL (unpatched), with the failing run's seed, tools and config
# 3. ingest the sealed records of both runs into a graph copy and compare:
#    python -m ava_graph update --graph patched.json --records work/  (then compare_executions)
echo "done: inspect the outputs above; record the status with"
echo "  python -m ava_graph patch decide --dir <tmp>/patches/n/P-18b9b0360183 --decision accept|reject --engineer <you>"
# cleanup when finished:
#   git worktree remove --force "$WT"; git worktree remove --force "$CTL"; git branch -D ava-validate/$PID
