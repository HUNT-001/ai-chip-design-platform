# Day 16 evaluation protocol

Harness: `scripts/day16_eval.py`. Command used:

```
python scripts/day16_eval.py --work /tmp/d16A --out docs/day16/raw --only S01,S02,S03,S04,S05,S06,S07,S08,S10,S13
python scripts/day16_eval.py --work /tmp/d16B --out docs/day16/raw --only S09,S11,S12,S14,S15,S16,S17,S18,S19
```

(two processes on two copies of the scratch repository, to use the four cores; each builds its own baseline run.)

## Data

- One scratch git repository per process: `phase15/` and the Day 14 drivers, a baseline commit, one branch per scenario. S16 has three commits (fault, fix, reintroduction). S19 is an orphan branch whose first commit already holds the defect, so there is no passing baseline. S17 adds an eval-only cocotb test that fails on its first run and passes after (a stand-in for an intermittent fault; marker file outside the repository).
- Real tools for every campaign: the full regression at the baseline and at each failing commit (ground truth), every experiment, every screening, validation, control run and the evaluation-only full regression on each validated candidate.
- All faults are synthetic. There is no public-project or historical bug in this set (Ibex and #217 need the laptop).

## Ground truth and separation

- The expected outcome of every scenario is written in `SCENARIOS` before any run (`expect`).
- The fault edits live only in the harness. The engine gets git history, campaign records and logs. Localization is scored by `fault_lines`, which reads the scenario's own diff after the engine finishes; the neutral decoy edit in S02-S04 (`a_i ^ b_i` -> `b_i ^ a_i`) never counts as a correct answer.
- The single-edit catalogue is generic, but it does contain the operator classes I injected (signedness, slice width, operator swaps). That overlap is a threat to validity for S19 (`DAY_16_THREATS_TO_VALIDITY.md`).
- No held-out set: 19 scenarios are too few to split. Every number is reported as counts over named scenarios, not as rates with confidence claims.

## Measures

Root cause: top-1 and top-3 region localization (against the fault lines), unsupported diagnosis rate (STRONGLY_SUPPORTED/CONFIRMED on a wrong region), correct abstention (INSUFFICIENT/UNRESOLVED/MULTIPLE_PLAUSIBLE where expected), triage category accuracy.

Repair: candidates generated, compile (lint/synthesis) success, original failure resolved on the candidate, regressions introduced (against control and against the evaluation-only full regression), rejection reasons, validation completeness, VOE state. Human acceptance rate is not measured: there is no reviewer data.

Times: wall-clock seconds of diagnose, experiments and repair per scenario, measured by the harness.

Comparisons: Day 15 module-level impact (which module changed) as the baseline localizer; the Day 7 repair rule (revert every hunk of the suspect commit in the files the failing tests read) as the baseline repair, compared by changed lines and by whether it would also undo the decoy.
