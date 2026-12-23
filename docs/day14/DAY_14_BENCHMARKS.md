# Day 14 benchmarks

Raw data: `docs/day14/raw/bench14.json`. Command, from a clean checkout at `878a309`:

```
python research/day14/bench14.py --out <dir> --repeats 3
```

Machine: cloud container, 4 CPUs, 15.7 GB, Ubuntu 24.04, Python 3.13.18; Verilator 5.020, Icarus 12.0, cocotb 1.9.2, Yosys 0.33, Z3 4.8.12. One machine, three repeats, so treat the spread as rough.

## Real campaigns

| Campaign | vstate | Assessment | Conflicts | Correlations |
|---|---|---|---|---|
| clean ALU (`CP-799bdf994acb`) | COMPLETED | OBJECTIVES_MET | none | AGREES |
| `INJECT_BUG=1` (`CP-9f190a617d12`) | COMPLETED | VIOLATED | SIM_PASS_FORMAL_CEX, TESTBENCH_DISAGREEMENT | SHARED_FAILURE_INPUT, REGRESSION_CANDIDATE, AGREES |

In the bug-injected campaign, Verilator (20,000 vectors), Icarus and cocotb's random test all pass; cocotb's corner test and the k-induction proof fail, both at `a = 0xDEADBEEF`.

## Orchestration overhead (clean campaign, 7 stages, medians of 3)

| | seconds |
|---|---|
| Same commands run directly, one after another, no records | 16.84 |
| Orchestrated, 1 worker: stages' own run time (sum) | 16.97 |
| Orchestrated, 1 worker: scheduler wall time | 18.24 |
| Orchestrated, 1 worker: run + analysis | 19.22 |
| Orchestrated, 3 workers: run + analysis | 12.48 |
| Plan (validate + tool probes) | 0.29 |
| Graph ingest | 0.52 |

So the orchestration costs about 2.4 s on a 17 s campaign (about 14%): about 1.3 s of scheduler and record work (hashing, sealing, copy checks) and about 1.0 s of analysis (VOE intake, normalization, correlation). Three workers make it 1.54 times faster; the cocotb build and test are the longest chain. Child processes over the whole benchmark: 153.6 s user CPU, 15.7 s system, peak RSS 252 MB.

## Normalized vs raw

On both real campaigns, 5 of 5 checking results matched an independent re-read of the raw file (`normalization_vs_raw`).

## VOE per execution vs campaign

Every real record is SUPPORTED (R6) or FAILED (R3), never VERIFIED. The campaign-level assessment for the bug-injected campaign is VIOLATED even though 5 of its 7 records are SUPPORTED passes, because two required objectives have backed FAILs.

## Reproduction (`ava_evidence.repro`, same commit, clean tree)

| Stage | Result |
|---|---|
| vl-build, iv-sim, fv-prove | match (same outcome and output hashes) |
| vl-sim | mismatch: the reproduction copies the testbench binary with `shutil.copyfile`, which drops the execute bit, so it could not start (`Permission denied: './Vtb'`, checked by hand) |
| cc-test | not valid: the record hashes only `sim_build/alu`, but cocotb needs the whole build directory |

Both are real gaps (Day 15 items 1 and 2). Icarus is deterministic here: 8 `iv-sim` runs, one `sim.log` hash.

## Labeled fixture scenarios vs a naive baseline

Baseline: "every process exited 0 means pass". On 9 labeled scenarios, the campaign assessment matched the label 9 times and gave OBJECTIVES_MET 0 times when the label wasn't OBJECTIVES_MET. The baseline called 3 of the 8 not-met scenarios a pass: a BMC-only proof against an exhaustive objective, exit 0 with no `results.xml`, and exit 0 with a FAIL line. I wrote these fixtures, so this shows the rules do what I meant, not their accuracy on real designs.

## API latency (50 calls, in-process)

| Operation | median ms | p95 ms |
|---|---|---|
| vcampaign_status | 1.55 (buggy), 2.28 (clean) | 1.66, 2.58 |
| vcampaign_results | 0.34, 0.56 | 0.41, 0.67 |
| vcampaign_query assessment_support | 0.06 | 0.11 |
| vcampaign_query disagreements | 0.03 | 0.04 |
