# RTL failure source localization

Code: `ava_graph/repair/localize.py`. Tests: `test_regions_and_operation_decode_localise_the_sltu_case_item`, `test_x_observed_points_at_a_register_with_no_reset_value`, `test_reset_branch_ends_at_its_else`, `test_verilator_agrees_with_the_segmenter_on_module_locations`.

## Reader

The Day 15 structural reader (`planning/rtl.py`: comments and strings stripped with line numbers kept, module boundaries, instances) plus a statement segmenter for what a repair touches: `assign` statements, `always_ff` / `always_comb` blocks, the reset branch of a clocked block (ending at its `end` or `end else`), case items with their labels, single statements, and `define` lines in headers.

This is not an elaborator. When Verilator is installed, `verilator_structure` runs `verilator --xml-only` on the design and every localization reports whether Verilator's module locations agree with the segmenter (`verilator_agrees`). On the minicore they agree for every module checked.

## Cues

| Cue | Level |
|---|---|
| a tool printed this RTL file and line, at the same file hash | EXACT_SOURCE_REFERENCE |
| a case item whose label decodes (through header `define`s) to the failing operation from mismatch lines or the formal counterexample | STRONG_STRUCTURAL_MATCH |
| a region the change since the passing baseline touched (`git diff -U0`; line-for-line replacement blocks are split per line) | STRONG_STRUCTURAL_MATCH |
| X observed and a register written in the block with no reset assignment (arrays excluded) | STRONG_STRUCTURAL_MATCH |
| a changed header `define` used by an exercised module | STRONG_STRUCTURAL_MATCH (else INFERRED) |
| a declared module and nothing finer | MODULE_LEVEL |
| reached only through an instantiation rule | INFERRED |

## Revision safety

Each region carries `file_sha256` and a hash of its normalized text; each localization carries the revision. Repair generation refuses a region whose file hash differs from the text it would patch, so an old line number is never applied to newer code.

## Not handled

Generate blocks, macros that build logic (`opaque` in the Day 15 index), interfaces and packages are read at module level only.
