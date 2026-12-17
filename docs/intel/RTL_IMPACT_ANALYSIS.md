# RTL change impact

`ava_graph/intel/impact.py`: `change_impact(files=..., commit=..., modules=...)`
reports which modules and tests a change reaches, and through what. A test is
listed as affected only when one of four rules holds, and the answer carries
the path that satisfies it. Every other test is listed as not affected, with
the reason.

## Modules

* `direct`: modules in a changed file (`SourceFile -FILE_CONTAINS_MODULE-> Module`).
* `transitive`: modules that instantiate a direct module at any depth, through
  `MODULE_DEPENDS_ON_MODULE` (src instantiates dst), with the instantiation path
  and the weakest edge strength on it (an ambiguous module name gives an
  inferred edge).

A module a changed module instantiates is not listed: changing a parent does
not change its children.

## Tests

| Rule | Name | Strength | Impact | Path |
|---|---|---|---|---|
| R1 | read_changed_file | derived | direct | Execution -READS_EVIDENCE-> Evidence -COPY_OF_FILE-> changed SourceFile |
| R2 | known_defect_target | recorded | direct | KnownDefect -IN_FILE-> changed SourceFile; KnownDefect -TARGETS_TEST-> Test |
| R3 | read_instantiating_module | inferred | inferred | the test read a file whose module instantiates a changed module, and no record shows it read the changed file |
| R4 | failure_annotated_to_changed_module | inferred | inferred | a failure of the test is annotated to a module in a changed file |

R1 depends on sources being tied to git (`gitin.link_sources`). A run whose
record lists no sources cannot reach a test through R1; it can still be
reached by R2 or R4. The answer's `missing` says when the change names a file
the graph does not know.

## History attached

* `previous_failures`: every failure of each affected test, with signature,
  trust and the modules it is annotated to.
* `historical_regressions_on_these_files`: earlier pass-to-fail steps
  (`history.regression_events`) whose changed sources include a changed file.

## Results

On the fixture, all four labelled changes give exactly the labelled direct
tests and no inferred ones (`DAY_6_VALIDATION_REPORT.md`). A commit that only
edits the README has no affected module or test. On the real Ibex sample, a
change to `rtl/ibex_load_store_unit.sv` reaches `ibex-rtl:loadstore` directly
through R2 (the recorded defect table) and 22 trace-mutation tests through R4
(the store and extra-write mutants, whose failures are annotated to the
load-store unit), with `ibex_core`,
`ibex_lockstep`, `ibex_top` and `ibex_top_tracing` as transitive modules. No
sample run records Ibex sources, so R1 cannot fire there; that is stated, not
papered over.

## Use

```
python -m ava_graph query --graph g.json change_impact --args '{"files": ["rtl/alu.sv"]}'
python -m ava_graph query --graph g.json change_impact --args '{"commit": "080922ea"}'
```
