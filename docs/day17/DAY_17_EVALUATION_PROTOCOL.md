# Day 17 evaluation protocol

Day 16's honest limits were: every fault synthetic and written by the engine's author, repair mostly "restore the region from the passing baseline", a single-edit catalogue that overlaps the injected fault classes, and no held-out split. Day 17 measures each of those separately. Nothing here is a claim that the engine fixes real bugs; the point is to know how far it gets when the easy routes are taken away.

## Three modes, same engine

| Mode | Passing baseline | Region-revert experiments | Restore candidates | What it measures |
|---|---|---|---|---|
| `history` | given | allowed | allowed (labelled `baseline_restore`) | Day 16 as it was |
| `norestore` | given, for localisation only | off (`run_experiments(allow_revert=False)`) | off (`repair_group(allow_restore=False)`) | what the engine writes itself when it knows where the change was |
| `blind` | none: the faulty design is the first commit of its own history | n/a | n/a | a pre-existing bug, nothing to diff against |
| `lifted` (probe) | as `norestore` | off | off; the harness raises each RTL-region top hypothesis to strongly_supported | whether the catalogue and validation can write a fix at all, apart from the diagnosis |

Every candidate now records its `basis` (`baseline_restore`, `catalogue_edit`, `engineer`). A `baseline_restore` that validates is the baseline's own text passing the baseline's tests; it is reported apart and never counted as the engine writing a fix.

## Two fault sets

**Held-out mutants** (`heldout/manifest.json`, script `scripts/day17_heldout.py`). Made by a mechanical generator (`ava_graph/repair/mutate.py`) with eleven structural operators that are not in the repair catalogue: operand swap, dropped or added negation, dropped term, signal substitution, port swap, ternary swap, deleted clocked assignment, swapped case bodies, concat swap, enum compare. A mutant is kept only if no single catalogue edit anywhere in its module restores the original (`catalogue_reaches`, tested). Mutants that repeat a Day 16 fault line are dropped. Selection: shuffle with `random.Random(17)`, walk in that order, build each and run the full phase15 regression; select a mutant if it compiles, no stage hits its timeout, and a test fails; at most 2 per operator and 4 per file; stop at 12. Hangs and survivors are counted in the manifest, not scored (Day 16 triage files a timeout under infrastructure).

**Public bugs** (`public/cases.json`, script `scripts/day17_public.py`). The RTL-Repair benchmark set at commit `846e584` (github.com/ekiwi/rtl-repair), read from a checkout and never copied into this repository. `cirfix/` holds defects the CirFix authors wrote into small designs (another author's faults, not real bugs). `fpga-debugging/` holds bugs collected from open-source FPGA projects (Ma et al., ASPLOS'22), reduced by the RTL-Repair authors: these are real bugs from public projects. Each bug's recorded I/O table becomes a self-checking Icarus testbench (`ava_graph/repair/csvtb.py`); a bug is kept only if the original passes it and the buggy design fails it. 33 of 48 qualify; the other 15 are listed with the reason.

## Freezing

- The public case list was committed (`d640c45`) before any scored public run.
- The held-out manifest was committed before any scored held-out run; it records the engine commit it was frozen against.
- After those commits no engine rule, threshold or catalogue entry changed.
- One engine change was made after looking at data: the lint gate (`d508a46`), after a single public pilot case showed the original CirFix design itself rejected for `#1` delays. It was made, with a red test, before the public list was frozen and before any held-out run. Phase15 is lint-clean, so it cannot change a held-out result.

## Scoring

The scorer alone reads the fault: the changed lines (localisation truth: top-1 / top-3 among RTL hypotheses) and the reference design. For every candidate validated for review, `ava_graph/repair/equiv.py` asks yosys whether the patched module equals the reference: a proof by `equiv_make`/`equiv_simple`/`equiv_induct` (registers matched by name), otherwise a bounded miter search (`sat -seq 30` from all-zero registers).

| Outcome | Meaning |
|---|---|
| `CORRECT_FIX_FROM_BASELINE` | validated, equal to the reference, basis `baseline_restore` |
| `CORRECT_FIX_WRITTEN` | validated, equal to the reference, basis `catalogue_edit` |
| `PLAUSIBLE_BUT_WRONG` | validated, passes the tests, not equal to the reference |
| `VALIDATED_EQUIVALENCE_UNKNOWN` | validated, yosys gave neither proof nor counterexample |
| `NO_VALIDATED_PATCH` | candidates were made, none validated |
| `ABSTAINED` | the engine declined: evidence too weak, or not an RTL cause |
| `NO_CANDIDATE` | a repairable diagnosis but no edit to try |

Equivalence starts both copies from all-zero registers, so a fault that only changes power-up contents can read as equal; no selected fault is of that kind.

## Re-run

```bash
python scripts/day17_heldout.py freeze --work /tmp/d17 --out docs/day17/heldout      # only to rebuild the set
for m in history norestore blind lifted; do python scripts/day17_heldout.py run --mode $m --work /tmp/d17; done
git clone https://github.com/ekiwi/rtl-repair /tmp/rtl-repair && git -C /tmp/rtl-repair checkout 846e58473d61111af5b8d626e2246be920567c39
for m in history norestore blind lifted; do python scripts/day17_public.py run --mode $m --bench /tmp/rtl-repair --work /tmp/d17pub; done
python scripts/day17_heldout.py summary --out docs/day17/heldout; python scripts/day17_heldout.py summary --out docs/day17/public
python scripts/day17_ibex_reach.py --ibex <ibex checkout at 041098fe>
```
