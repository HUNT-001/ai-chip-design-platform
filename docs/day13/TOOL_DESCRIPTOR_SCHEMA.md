# Tool descriptor schema (`ava-eda-tool/1`)

Built from `vcampaign.stages.KINDS`, so there is one table. `contract.check_descriptor` validates it.

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"ava-eda-tool/1"` | |
| `adapter` | string | `ava-vcampaign-adapter/1.0` |
| `kind` | one of verilator_build, verilator_run, icarus_build, icarus_run, cocotb_build, cocotb_test, formal | |
| `role` | build, simulation, formal | |
| `activity` | an `ava_evidence` activity | |
| `exit_semantics` | posix or ava | how the exit status maps to an outcome |
| `tools[]` | `{name, version_args, presence_only}` | executables and how their version is read |
| `consumes` | kinds | upstream stage it copies from |
| `required_args` | names | |
| `supports` | `{build_diagnostics, coverage, waveform, test_level_results, counterexample?}` | only what is implemented and tested is true; coverage is false everywhere |
| `isolation` | `{cpu_s, memory_mb, file_mb, env: allow-list, sandbox: bwrap}` | `sandbox` is what every stage requires: bubblewrap, or the run is refused unless `--unsafe-no-sandbox` (#265) |

Example: `docs/day13/raw/demo/A0_tools.json`.
