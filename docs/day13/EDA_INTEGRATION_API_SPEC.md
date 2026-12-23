# EDA integration API

## Python (`ava_graph.eda`)

| Call | Returns |
|---|---|
| `contract.descriptor(kind)`, `descriptors()` | `ava-eda-tool/1` descriptors (`TOOL_DESCRIPTOR_SCHEMA.md`) |
| `contract.discover(kind, probe=tools.probe)` | `{"state": DISCOVERED or FAILED, "error_class", "missing", "tools"}` |
| `config.check_args(kind, args)` | problems needing no checkout (also called by `spec.validate`) |
| `config.check_stage(stage, repo)` | `check_args` plus: sources exist inside the repo (symlinks resolved) |
| `classify.classify(record, work, kind)` | `(error_class, evidence lines)` |
| `contract.normalize_execution(record, work, stage, spec, repo=None, records=None, observed="real")` | `ava-eda-execution/1` |
| `contract.check_execution(result, record)` | list of problems; empty means the record backs the result |
| `contract.not_run_execution(stage, row, campaign_id)` | result for a stage with no record |
| `executions.campaign_executions(cdir, repo)` | `{"executions": [...], "refused": [...]}` |
| `executions.ingest(graph, cdir, repo)` | Day 14 ingest plus lifecycle and counterexample annotations |
| `fusesoc.resolve(repo, core_root, vlnv, target, tool, work)` | `(sealed record, EDAM path or None)` |
| `fusesoc.stage_args(edam, edam_dir, repo)` | `{"top", "sources", "defines", "map"}` or `FuseSocError` |
| `graph.trace_execution(g, execution_id)`, `graph.trace_failure(g, result_id)` | hop lists with edge strengths |

## CLI

```
python -m ava_graph.eda tools
python -m ava_graph.eda executions CDIR --repo DIR
python -m ava_graph.eda fusesoc-spec --repo DIR --core-root REL --vlnv VLNV --target T --tool verilator|icarus \
        --work DIR --template SPEC --out SPEC
python -m ava_graph.eda ingest CDIR --repo DIR --graph SNAP
python -m ava_graph.eda trace --graph SNAP (--execution ID | --result ID)
```

Exit status: 0 done; 1 something was refused (a result, a mapping); 2 usage or input error. Campaign commands stay in `python -m ava_graph.vcampaign` (plan, approve, run, status, reproduce).
