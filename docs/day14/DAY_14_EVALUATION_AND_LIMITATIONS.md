# Day 14 evaluation and limitations

## Regression

| Suite (CI's Linux command, run here) | Passed | Skipped | xfailed | Failed |
|---|---|---|---|---|
| Base `feat/day12-evidence-driven` `146ee13` | 3,845 | 13 | 8 | 0 |
| Day 14 branch `dde9a7f` | 3,868 | 13 | 8 | 0 |

The 23 new tests account for the difference. On CI the real-tool test will be skipped (no Verilator or cocotb there), so CI should report one fewer pass than this machine. The first branch run had one failure: my new test and harness files broke the repository's explicit-encoding rule (`tests/test_text_io_encoding.py`); fixed in `85c934b`. No existing test changed except the CLI-encoding invariant, which lists the five new scripts.

## What is measured and what is not

- Real-tool results are from two campaigns on one 50-line ALU with one injected defect. That shows the workflow runs and the rules fire on real tool output. It says nothing about scale, other designs, or how often real bugs look like this one.
- The labeled scenarios are my fixtures; 9 of 9 right shows the rules do what I meant.
- Timings are one machine, three repeats.
- No hardware was run. No FPGA, no silicon.

## Limitations

1. Cancel takes effect at the next launch; a running stage finishes or times out.
2. Reproduction of the Verilator run stage fails (execute bit lost in `ava_evidence.repro`) and of the cocotb test stage is not valid (build directory not fully recorded). Backlog items 1 and 2.
3. Per-execution trust never reaches VERIFIED in a campaign: no stage is reproduced automatically and cross-simulator agreement is not used as an independent check (it shares the testbench).
4. Formal runs through yosys-smtbmc directly; SymbiYosys itself is not installed here. Proofs are of what `alu_fv.sv` asserts, nothing more.
5. Process limits are not a sandbox: a stage can read the file system and use the network.
6. A failure is located no finer than the design's top module.
7. Spike, Ibex, FuseSoC and Edalize are not integrated.
8. Forge: the service side only; the Forge app is unchanged.
9. The graph queries were checked against expected answers, not against SQL.

## Risks

- **Tool exit codes.** Every tool here exits 0 on a failing verdict; the drivers and the normalizer cover the four tools I wrapped, and a new tool needs the same treatment or it will read as passing.
- **Design digest.** Results are grouped by the design's own RTL bytes and parameters. A spec that lists the wrong sources groups unrelated results, or misses a conflict.
- **Base branch.** Day 14 sits on PR #240; if that PR changes, I rebase.
