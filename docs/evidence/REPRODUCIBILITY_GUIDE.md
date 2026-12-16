# Reproducibility guide

A run is **reproduction-ready** only when its record validates COMPLETE, it has a
recorded command, a commit with a clean tree, a version for every tool, and a hash
for every input and source. Metadata alone never makes it SUCCEEDED: that takes a
re-run whose own record matches.

| Status | Means |
|---|---|
| NOT_VERIFIED | something above is missing, or the files are not all present |
| READY | a package can be built and re-run |
| ATTEMPTED | re-runs exist but none is a valid comparison |
| SUCCEEDED | a valid re-run matched outcome and output hashes |
| FAILED | a valid re-run disagreed (the original becomes CONTRADICTORY) |

## Record a run

From the repository root. A directed Ibex program, run straight on the Verilator
model that `build_ibex.sh` builds (WSL):

```bash
SIM=work/ibex/build/lowrisc_ibex_ibex_simple_system_0/sim-verilator/Vibex_simple_system
mkdir -p work/ev/arith && cp work/ibex_val/arith_branch.elf work/ev/arith/
python3 -m ava_evidence record --activity simulation --test-id ibex:arith_branch \
  --config '{"directed": true, "program": "arith_branch"}' \
  --workdir work/ev/arith --repo . \
  --repo-input "$SIM" --repo-source validation/ibex/programs/arith_branch.S \
  --input arith_branch.elf --output trace_core_00000000.log --tool verilator \
  --out work/ev/arith.record.json -- \
  "{repo}/$SIM" --term-after-cycles=100000 --meminit=ram,arith_branch.elf
```

- `--repo-input "$SIM"` hashes the simulator binary itself, so a re-run on a
  different build is detected. `work/` is not tracked, so it does not make the tree dirty.
- `"directed": true` says the program has no seed. Random tests pass `--seed N`.
- `{python}` and `{repo}/...` keep the command portable between machines.
- Commit first: a dirty tree is recorded and blocks reproduction-ready.
- `run_ibex.sh` itself is not a good thing to record: it works out paths from the
  current directory and rebuilds into `work/`, so it cannot run in a fresh work
  directory. Record the simulator call as above.

## Build a package and re-run it

```bash
python3 -m ava_evidence package work/ev/arith.record.json work/ev/arith_pkg --run-dir work/ev/arith --repo .
python3 -m ava_evidence reproduce work/ev/arith_pkg --workdir work/ev/arith_rerun --repo . --store work/ev/store          # shows the command, refuses
python3 -m ava_evidence reproduce work/ev/arith_pkg --workdir work/ev/arith_rerun --repo . --store work/ev/store --yes    # runs it
python3 -m ava_evidence assess work/ev/arith.record.json --run-dir work/ev/arith --repo . --store work/ev/store
```

A package is code: `reproduce` runs the recorded command, so it refuses without
`--yes`. Read `package.json` first. It also refuses if the repository is at another
commit or dirty, if the work directory is not empty, or if a package input changed.

The package carries `reproduce.sh` (WSL/Linux) and `reproduce.ps1` (Windows):

```bash
./work/ev/arith_pkg/reproduce.sh /path/to/ai-chip-design-platform
```
```powershell
powershell -ExecutionPolicy Bypass -File .\replay_pkg\reproduce.ps1 -Repo C:\src\ai-chip-design-platform
```

Note: a Verilator or Spike run must be reproduced where those tools exist, which on
this project means WSL. The PowerShell launcher is for Python-only activities such as
the replay.

## Laptop: first real simulator run (WSL, Ubuntu)

1. Check tools and record their versions:
   `verilator --version`, and for Spike, which has no version flag,
   `git -C <spike source> rev-parse HEAD`.
2. `git switch feat/evidence-provenance-engine && git status` (must be clean).
3. Record an Ibex run as above. It should validate COMPLETE: the Verilator model is
   the only tool it runs. A Spike run recorded the same way records Spike with no
   version (Spike has no version flag), so it stays INCOMPLETE until the Spike build
   commit is written into the record's tools; an AVA run via the hook does the same.
4. Package, re-run with `--yes`, assess. Expect SUPPORTED with reproducibility
   SUCCEEDED if the trace is deterministic. If the trace carries anything that
   varies run to run, list it under `nondeterministic_outputs` in `--config` and say so.
5. Copy results back with `python3 -m ava_evidence export work/ev/store bundle.zip <id>`
   and `import` on any other machine; import re-checks every hash.

Time estimate on the i9-13th gen / 32 GB laptop: if Ibex is already built with
`build_ibex.sh`, recording, packaging, re-running and assessing one program takes about
10–15 minutes, almost all of it reading the output. If the Verilator model has to be
built first, add about 20–40 minutes; if Verilator or Spike themselves have to be
built from source, add 1–2 hours.

## Checked here

The Ibex replay was recorded, packaged, re-run with `--yes` and matched
(`examples/01_*`): SUPPORTED with reproducibility SUCCEEDED. No simulator was run.
