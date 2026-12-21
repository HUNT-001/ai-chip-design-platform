# Conflict and disagreement model

A conflict is a record (`conflict_id`, `type`, `check`, `design_digest`, `pass`, `fail` or `results`, `explanation`, `resolution`, `resolved: false`). Nothing resolves a conflict by picking the favourable side: the FAIL is kept and the objective cannot be MET while the conflict stands.

| Type | When |
|---|---|
| `SIM_PASS_FORMAL_CEX` | a simulation PASS beside a formal counterexample on the same design |
| `FORMAL_PASS_SIM_FAIL` | a formal PASS beside a simulation FAIL |
| `TESTBENCH_DISAGREEMENT` | simulation results on the same design disagree (different tests or testbenches) |
| `TOOL_VERSION_DISAGREEMENT` | one stage kind at two tool versions disagrees |
| `NONDETERMINISTIC` | same kind, version, config and test, both verdicts |
| `EVIDENCE_DISAGREES` | a tool says pass but its own output says otherwise or is missing, or VOE cannot back it |
| `NO_VERIFICATION_REACHED` (note) | a build failed before any check ran |

How the assessment uses them: an objective with a backed FAIL is VIOLATED; an objective whose results are in an open conflict but has no FAIL of its own is UNRESOLVED. In `test_s08_*` the four simulation results pass but the formal check of the same RTL finds a counterexample: the simulation objective is UNRESOLVED, not MET.
