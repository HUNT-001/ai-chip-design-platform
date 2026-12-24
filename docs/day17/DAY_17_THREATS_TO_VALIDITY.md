# Day 17 threats to validity: what is still not proven

## What Day 17 closes, and how far

| Day 16 gap | Day 17 | Still open |
|---|---|---|
| every fault synthetic, by the engine's author | 33 public bugs by other authors, 5 of them real bugs from FPGA projects | no bug from this project's own history; 5 real bugs is a handful; the Ibex round needs the laptop |
| restore from the passing baseline is close to a direct test of the answer | restore is labelled `baseline_restore`, can be switched off, and every result is reported by mode | without the baseline the engine fixed nothing, so there is no "engine-written fix" figure to report yet |
| the single-edit catalogue overlaps the injected fault classes | held-out operators chosen so that no single catalogue edit undoes them (tested); public bugs checked the same way: 2 of 33 reachable | the operators are still mine; a mechanical generator removes the hand-picking but not the author |
| no held-out split | 12 mutants frozen with a seed before any engine run; no rule changed after | the set is now spent for any rule tuned on it |

## Threats

- **Small samples.** 12 held-out mutants on one 7-file design, 33 public bugs on 13 small designs. The counts describe these sets; they are not rates.
- **Same author for the mutation operators and the engine.** The operators were chosen to be outside the catalogue, which is the point, but they are still my choice. The public set is the check on that.
- **CirFix bugs are seeded.** 28 of the 33 public bugs were written into the designs by the CirFix authors. Only the 5 FPGA-debugging bugs are real bugs from real projects, reduced to a small reproducer by the RTL-Repair authors.
- **The public testbench is mine.** Each bug's recorded trace became a testbench through `repair.csvtb`. It reproduces RTL-Repair's sampling point, and every included bug passes on the original and fails on the buggy design, but 5 bugs were excluded because the original itself fails the trace under 4-state Icarus. For `axis-fifo/d4` the cause is X from an uninitialised memory where the trace recorded 0; the other four (`axis-fifo/d12`, `axi-lite/s1b`, `axi-lite/s1r`, `axi-stream/s2`) were not investigated. RTL-Repair's own runs may count those.
- **One test per public design.** A single trace test gives the engine one failing test and no independent view; that alone explains most public abstentions. It says as much about the evidence as about the engine.
- **Equivalence starts from zero.** `repair.equiv` starts both copies with every register at zero. A fault that only changes power-up contents can read as equal. The two public patches it called NOT_EQUIVALENT were each checked to differ within 30 cycles from that state; one public restore (c4, two clocks) got no proof and is counted correct only because it is byte-identical to the original.
- **Two changes after looking at data.** The lint gate (`d508a46`), after one public pilot case, before any frozen set and any scored run; and the scratch-copy newline fix in the public harness (`3546199`), after the first public run stopped on 11 cases with an engine error. The engine itself did not change for the second; all 33 cases were rerun from scratch.
- **One refreeze.** The first held-out freeze (`8dd221b`) dropped every FIFO mutant through a filter bug (an empty Day 16 edit matched by substring). It was replaced (`297e55a`) before any engine run used it; both manifests are in the history.
- **The lifted probe is not a mode the engine has.** It raises RTL-region hypotheses to strongly_supported by editing the case files, to measure the search apart from the diagnosis. Its "2 correct, 2 wrong" is about the catalogue and validation, not about what the engine would put up for review.
- **No language model.** As on Day 16, the only patch generator is deterministic. Nothing here says anything about model-written repairs.
- **Machine.** One 4-core cloud machine; two evaluation processes ran in parallel and the kernel killed a process for lack of memory twice. Across every campaign record kept, one stage ended ERROR (a formal screen of one catalogue candidate in the lifted held-out probe; cause not checked) and counts as not passing; no other stage shows an error or timeout. Times are indicative only.
