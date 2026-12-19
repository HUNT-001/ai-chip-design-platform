# Known limitations

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

What the platform does not do yet, stated plainly. Details and evidence are in `docs/day10/RELEASE_CANDIDATE_ASSESSMENT.md`.

## Results

- **No real RTL bug has been caught end to end.** The Ibex RTL bug harness (`run_rtl_bugs.sh`, #217) has never run on Verilator and Spike.
- **No real regression has been shown.** The Ibex sample has no passing execution, so there is no baseline; every regression shown is on the synthetic tinysoc-c design.
- **The demonstration design and simulator are synthetic.** Runs are real processes with sealed records, but they say nothing about silicon, Verilator, Spike, Vivado or an FPGA.
- **The comparator misses most single-field divergences** in a differential test (#159, #160).

## Security

- Untrusted RTL, testbenches and patches run with the engineer's file and network access (process limits only; `sandbox: false`).
- No project isolation inside one service or workspace.
- Approvals record a typed name, not a verified identity.
- Evidence digests are integrity checks, not signatures.
- HTTP only; the servers are for 127.0.0.1.

## Engineering

- The workspace is read-only; runs and approvals happen in the CLI.
- The Atlassian Forge app is a separate repository and does not yet show the Day 6–10 panels.
- Teamwork Graph is not implemented.
- Patch generation proposes reverts of a suspect commit's hunks; it does not write new logic.
- One API process with one lock: readers wait behind a long plan (about 1.8 s at 8,000 executions).
- RTL module relationships come from a source scan, not elaboration.
- A change to a module that no test records as an input (on the demo design, the top module `core.sv`) produces an empty campaign plan; the risk assessment reports the gap but nothing is scheduled.
- The planner's `high` and `optional` priority tiers were not exercised by any Day 10 scenario.
- The VOE research track is on hold (#149) and is not part of the workflow.
- `ava_graph` and `ava_evidence` are run from the checkout; they are not packaged.
