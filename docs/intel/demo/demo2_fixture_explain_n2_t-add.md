# Explanation for run fx-n2-t-add-1

_Generated from the evidence graph. Recorded and derived items can be checked against the refs given; inferred items rest on a design table; hypotheses are candidates graded by evidence tier, not verified causes._

Test `t-add` at commit `080922eaf05f`; signatures `1849fa1385e7`

## What failed

- [recorded] execution fx-n2-t-add-1 of test t-add has outcome fail (exit status 1); the Day 3 trust assessment is FAILED
- [recorded] REGMISMATCH on rd_val at step 4, instruction add (add x10,x1,x2)

## What changed

- [recorded] previous verdict: fx-n1-t-add-1 (pass, commit 209f6c217d08)
- [derived] commit differs: ['209f6c217d08fa61d41ac0051a4d65e649ac4a6e', '080922eaf05f1397f41b33bf46bb5744aab21b1d']
- [derived] sources differs: ['rtl/alu.sv']
- [derived] classified as source_change: the source bytes the runs read differ: _src/rtl/alu.sv; nothing else recorded differs

## What could be related

- [derived] 2 other failure(s) share the exact key 1849fa1385e7 (tests t-add)
- [inferred] 4 other failure(s) share the normalized key REGMISMATCH|rd_val|alu (tests t-add, t-addi)
- [inferred] 4 other failure(s) share the module key ['alu'] (tests t-add, t-addi)
- [inferred] 6 other failure(s) share the module_family key ['alu', 'mul', 'shifter'] (tests t-add, t-addi, t-mul, t-shift)
- [derived] 5 other failure(s) share the conditions key n2 @ 080922eaf05f (tests t-add, t-addi, t-lsu, t-mul)
- [derived] the same signature failed this test in fx-n2-t-add-2
- [derived] the same signature failed this test in fx-n3-t-add-1
- [derived] later fix: t-add failed in fx-n3-t-add-1 then passed in fx-n4-t-add-1; changed sources ['rtl/alu.sv'], other differences none

## Hypotheses

Conclusion tier: **confirmed**. commit 080922eaf05f changed what the run depended on between the baseline and the failure.

- H1 [weak] the failing instruction executes in alu (rtl/alu.sv) by the design annotation
  - why this tier: rests on the design annotation (an inferred link), not on a recorded dependency
  - for: annotation link
  - for: 4 other failure(s) are annotated to this module
  - missing: no traced dependency from the failing instruction to this module's logic
  - next: run the module's own directed tests and compare against the reference model at the failing instruction; the annotation is a design table, not a traced dependency
- H2 [confirmed] commit 080922eaf05f changed what the run depended on between the baseline and the failure
  - why this tier: only the source bytes differ between the baseline and the failing run, and this is the only intervening commit that changed what the test read, and the failing run was reproduced
  - for: C1 changes a source file the test read, whose content differs between the baseline and the failing run
  - for: C3 changes RTL of a module the failure is annotated to
  - missing: no run isolates this commit alone (parent vs commit, same setup)
  - next: re-run the failing setup at the commit's parent and at the commit, with nothing else changed (a two-point bisect); if the parent passes and the commit fails, revert only this commit's change to the file(s) named and re-run

## Affected modules

- [inferred] alu (rtl/alu.sv) is annotated to the failing instruction
- [derived] alu is in a changed file (rtl/alu.sv)
- [derived] top instantiates a changed module (top > alu)

## Next tests (not run)

- [derived] mandatory: t-add (R1 read_changed_file (rtl/alu.sv)); diagnostic value high
- [derived] mandatory: t-addi (R1 read_changed_file (rtl/alu.sv)); diagnostic value high
- [derived] mandatory: t-sub (R1 read_changed_file (rtl/alu.sv)); diagnostic value medium
- [derived] mandatory: t-top (R1 read_changed_file (rtl/alu.sv)); diagnostic value medium

