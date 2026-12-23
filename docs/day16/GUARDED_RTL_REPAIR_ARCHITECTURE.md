# Guarded RTL repair architecture

Code: `ava_graph/repair/repair.py`, `ava_graph/repair/service.py`. Tests: `test_weak_diagnosis_gets_no_patch`, `test_restore_region_undoes_only_the_region_and_applies`, `test_single_edit_search_finds_the_unsigned_comparison`, `test_static_check_refuses_test_weakening_and_out_of_scope_edits`.

## What generates patches here

`python -m ava_graph.repair engines` reports what this machine has. On the Day 16 machine: no API key, no local Ollama server. No code path in the repository sends RTL to a model. So the only engine is `ava-guarded-repair/1.0`, which is deterministic and is labelled that way in every candidate record (`engine`). I am not calling this LLM repair.

Strategies:

| Strategy | When | What |
|---|---|---|
| RESTORE_REGION | the top hypothesis is a region the change since the passing baseline touched | undo only the lines of that region (Day 7 reverted every hunk of the suspect commit in the files read) |
| SINGLE_EDIT | no baseline change touches the region | one edit from a fixed, generic catalogue at the localized lines: comparison and arithmetic operator swaps, removing `$signed`, a constant or slice bound moved by one, an index moved by one, another enum state as a transition target, a reset value for a register written with none |
| ENGINEER_DIFF | an engineer supplies a diff (`register_diff`) | same record, checks and validation |

All three start from the diagnosis. Nothing reads a list of known faults.

## When no patch is made

- top hypothesis below strongly_supported: `INSUFFICIENT_EVIDENCE_FOR_REPAIR`
- top hypothesis is not a source region (testbench, configuration, tool): `NO_RTL_REPAIR`
- the localized file changed since the diagnosis: `INSUFFICIENT_EVIDENCE_FOR_REPAIR`

## Flow in `service.repair_group`

request -> generate -> static checks -> screen (original failing tests on the candidate only) -> validate the first candidates that pass screening (default 2) -> VOE -> assessment -> REQUIRES_HUMAN_REVIEW for the first that passes everything. Unscreened and later candidates are SUPERSEDED with the reason recorded.
