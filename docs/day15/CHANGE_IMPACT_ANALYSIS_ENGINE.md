# Change impact analysis engine

Source: `ava_graph/planning/rtl.py` (structural reader), `revdiff.py` (two revisions), `impact.py` (bands).

## Inputs

Two trees: `GitTree(repo, rev)` (reads `git ls-tree` / `git show`), `DirTree(path)` or `MemTree({path: text})`. The diff covers the directory of the catalog (`phase15/` here).

## What the diff reports

- Files: added, removed, modified, with a category: `rtl`, `verification_only` (sim, formal, cocotb, tb_*, catalog), `build_configuration` (.core, .f, Makefile, .json, .sby ...), `documentation_only`, `unclassified`.
- Modules in changed RTL files: added, removed, modified or **cosmetic** (normalised body hash equal: whitespace or comments only).
- Change classes per modified module, from its changed lines or its structure: interface_modification, parameter_modification (port/parameter signatures), state_machine, reset_behavior (lines naming reset, or any logic change in a module that drives a reset output), memory_or_storage, handshake_interface, pipeline, instance_parameter_override, arithmetic_datapath, assertion_or_verification_only, header_or_macro_modification, unclassified. Confidence is high (structural, or one class explains every changed line), medium (several classes or unmatched lines), low (no class matched).

## Bands

| Band | Rule |
|---|---|
| direct | its text changed, or its file uses macros from a changed header (found by macro use, not only by `include) |
| indirect | instantiates a direct module at any depth; `boundary` says ports/parameters changed (high confidence) or only logic (medium) |
| potential | P1: sibling of a module whose interface or handshake changed; P2: child whose instance parameters the parent changed (low/medium) |
| unaffected | no instantiation path from a changed module and file unchanged; holds only if the reader saw every instance |
| unknown | unparsable file, name defined twice, a module whose body calls a function-like macro (instances may hide there), or any build/unclassified change in the watched tree (then every module is unknown) |

Upstream dependencies are not all treated alike: logic-only changes make parents indirect with medium confidence; sibling effects are heuristic and labelled. Unknown never shrinks: the planner's policy turns unknown impact into full regression.

Also reported: affected objectives (by module and by category of the change class), relevant tests with their link basis, previously failing and intermittent tests, history failures on the same modules (association only), tests whose earlier evidence still applies (subject to cache identity), gaps (affected module with no or only inferred links; exposed objective with no test), uncertainty.

## Evaluation

Controlled revision pairs: the 10 fault commits of `scripts/day15_eval.py` plus the unit cases in `tests/test_day15_planning.py` (direct/indirect/unaffected, interface boundary, header users, build-file unknown, unparsable file, macro-built instance). Results: `DAY_15_FAULT_INJECTION_RESULTS.md` (direct-impact precision and recall, uncertainty rate, wrongly excluded modules, runtime).
