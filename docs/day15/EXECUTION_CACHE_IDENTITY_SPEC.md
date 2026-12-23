# Execution cache identity

Schema `ava-vplan-identity/1.0`; key = sha256 of `ava_evidence.manifest.canonical_json(inputs)`.

| Input | Included | Why |
|---|---|---|
| Stage kind, args, seed, check, requires, exact command (`vcampaign.stages.command_for`), written config files | yes | define what runs |
| sha256 of every repository file the stages read (RTL, header, testbench, harness, cocotb module, drivers) | yes | RTL, testbench and driver changes |
| Tool version per tool (`vcampaign.tools.probe`) | yes | tool upgrades |
| Adapter version (`ava-vcampaign-adapter/1.0`) | yes | runner semantics |
| Design parameters | yes | build configuration |
| Python version and implementation, OS, machine | yes | environment |
| Stage timeouts, resource limits | no | cannot change a verdict that was reached; a run without a verdict is never cached |
| Environment variables | no (the runner passes only an allow-list; tool paths are covered by tool versions) | |

Equivalence rules: none. Any differing input misses.

Example (unit test `test_identity_changes_with_every_correctness_input`): changing the RTL, the testbench, the tool version, the seed, a define or a design parameter each gives a distinct key; restoring the testbench restores the original key.
