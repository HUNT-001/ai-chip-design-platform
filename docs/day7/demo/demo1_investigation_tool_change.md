# Investigation of failure `Failure:d37e722ff4a9a8d86cf9`

- test `t-sll`, execution `x-2a64871fcb`, commit `8c1f25f792ad`
- conclusion: **strongly_supported**, the recorded environment changed between the baseline and the failing run
- why this tier: only the recorded environment differs between the baseline and the failing run; the source bytes read are identical; but the failing run has not been reproduced, so the isolation rests on one run

## Provenance
trust FAILED (R3 the run failed), dirty=False, complete=True

## Hypotheses

| id | kind | tier | why |
|---|---|---|---|
| H1 | module | weak | rests on the design annotation (an inferred link), not on a recorded dependency |
| H2 | environment | strongly_supported | only the recorded environment differs between the baseline and the failing run; the source bytes read are identical; but the failing run has not been reproduced |

## Diagnostic next steps (not executed)
- H1: run the module's own directed tests and compare against the reference model at the failing instruction; the annotation is a design table, not a traced dependency
- H2: re-run the failing commit with the baseline's tools and inputs, and the baseline commit with the failing run's tools and inputs, to isolate the environment factor

## Audit trail

| step | query | found |
|---|---|---|
| 1 execution and evidence | history.facts + EXECUTION_PRODUCES_EVIDENCE | {'execution': 'x-2a64871fcb', 'test': 't-sll', 'outcome': 'fail'} |
| 2 provenance | provenance check | {'complete': True, 'problems': []} |
| 3 RTL modules | history.repo_paths + FILE_CONTAINS_MODULE + MODULE_DEPENDS_ON_MODULE | {'files': 2, 'modules': ['decode', 'shifter']} |
| 4 revision changes | investigate_regression + classify_failure + history.differences | {'baseline': 'x-f2453e472f', 'class': 'environment_or_configuration', 'changed_files_read': [], 'commits': []} |
| 5 history | investigate.history + clusters.related_failures | {'timeline_runs': 7, 'same_signature': 1, 'fixes_seen': 2} |
| 6 ranked hypotheses | investigate.investigate | {'hypotheses': [('H1', 'module', 'weak'), ('H2', 'environment', 'strongly_supported')]} |
| 7 support and contradiction | investigate.investigate (evidence lists) | {'H1': {'support': 2, 'contradicting': 0, 'set_aside': 0}, 'H2': {'support': 2, 'contradicting': 0, 'set_aside': 0}} |
| 8 diagnostic tests | recommend.recommend_tests | {'recommended': [], 'why_none': 'no changed file to select tests from'} |
