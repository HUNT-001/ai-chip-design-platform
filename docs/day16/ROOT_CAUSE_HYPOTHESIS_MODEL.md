# Root-cause hypothesis model

Each hypothesis (`rootcause.py`):

| Field | Meaning |
|---|---|
| `hypothesis_id` | `H-` + sha256(group, kind, key)[:10] |
| `kind` | RTL_REGION, HEADER_DEFINE, RTL_MODULE, TESTBENCH_OR_REFERENCE, CONFIGURATION, TOOLCHAIN, NONDETERMINISM |
| `module`, `path`, `region` | suspected module, file, lines with the file's sha256 and the region text's hash |
| `revision` | the revision the region was read at |
| `behavior` | the faulty behaviour in words |
| `supporting`, `contradicting` | evidence items: kind, detail, provenance, weight |
| `tests_supporting`, `tests_contradicting` | failing tests that support, passing tests that contradict |
| `historical` | regression status of each member failure |
| `source_changes` | the changes since the baseline that touch the region |
| `score` | `points`, `breakdown` (every point listed), `meaning: ordinal ranking only` |
| `tier` | confirmed, strongly_supported, weak, insufficient_evidence |
| `limitations` | what the hypothesis does not establish |
| `recommended_experiment` | the experiment type that would test it |

## Points (`POINTS`)

Each kind of support counts once per hypothesis, so ten failing tests saying the same thing are one reason. Each distinct contradiction counts.

| Support | Points | Contradiction | Points |
|---|---|---|---|
| tool_location | 4 | strong | -6 |
| op_decode, changed_since_baseline, unreset_register, config_differs, tools_differ, outcome_varies | 3 | medium | -2 |
| changed_header_define, engines_disagree | 2 | weak | -1 |
| independent_failing_check, regression_confirmed | 1 | | |
| verification_changed | 4 | | |
| experiment_supports | 6 | | |

These weights are mine; they have not been fitted to labelled data and the score is not a probability.

## Tiers

- **confirmed**: an intervention experiment supported the hypothesis, the failure reproduced, no strong contradiction.
- **strongly_supported**: top-ranked, at least 2 points ahead of the next hypothesis, no strong contradiction, and at least two kinds of independent support (for TESTBENCH_OR_REFERENCE, CONFIGURATION and TOOLCHAIN one rule-level support suffices).
- **weak**: has support but fails the above.
- **insufficient_evidence**: no support, or the whole group is UNKNOWN/INCONCLUSIVE without a testbench explanation.
