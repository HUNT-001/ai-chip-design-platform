# Day 17 laptop runbook: what needs your machine

Two rounds cannot run in the cloud machine: they need Spike (its source build was blocked here on Day 13) and a full Ibex build. Both run in WSL Ubuntu on the laptop.

## 1. #217: Ibex RTL bug detection (ready now)

This round checks that the RVFI comparators catch each of the seven one-line Ibex bugs in `validation/ibex/rtl_bugs/`. It detects; it does not repair.

```bash
# once (PROVENANCE.md has the versions it was recorded with)
bash validation/ibex/build_ibex.sh        # work/ibex at 041098fe, fusesoc venv, Verilator build (about 7 min)
bash validation/ibex/build_programs.sh    # work/ibex_val/<program>.elf
bash validation/ibex/run_spike_rvfi.sh    # then convert each log to .spike_rvfi.jsonl, as PROVENANCE.md says
# the round: one Verilator build per bug plus a clean control (about 8 x 7 min)
bash validation/ibex/run_rtl_bugs.sh
python3 validation/ibex/rtl_bugs.py summarise --dir work/ibex_bugs --spike-dir work/ibex_val -o work/ibex_bugs/summary.json
```

Exit 0 means every bug was caught by both comparators and the clean build raised no alarm. Please send `work/ibex_bugs/summary.json`; nothing in it is a path or a timestamp.

## 2. What Day 17 already knows about those seven bugs

`docs/day17/ibex/catalogue_reach.json` applies each patch to Ibex at the pinned commit and asks whether one edit from the Day 16 repair catalogue restores the original anywhere in the module. For all seven the answer is no: the SRA/SRL compare target, the signed-compare list, `~x & y` against `x | y`, a `'1`/`'0` result, a sign-extension concat, a byte-lane concat and `+ 32'd4` are all outside it. So even with a perfect diagnosis, Day 16's single-edit search could not write these fixes.

## 3. An Ibex repair round (not ready: Day 18)

The repair engine reads Day 14 campaign records driven by a catalogue (stages, objectives, independence groups). Ibex has no such catalogue yet: the RVFI round is a shell pipeline with its own verdict files. Before a repair round can run on the laptop, it needs:

1. an Ibex catalogue for `ava_graph/vcampaign` (one Verilator build stage, one run stage per program, a Spike-RVFI comparison stage as the check), so a bug's run produces Day 14 records;
2. a localisation hint from the RVFI mismatch (first diverging retired instruction, its opcode, the unit it belongs to) to feed the Day 16 evidence, since one failing program per unit is too little for spectrum ranking;
3. then the same three modes as Day 17 on the seven bugs.

That is Day 18 backlog item 1. Nothing here needs your yes except running the scripts.
