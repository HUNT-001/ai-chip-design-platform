# Investigation of failure `Failure:2fcad08693f72bcbd74f`

- test `ibex-mut:csr:store_address`, execution `20261216T162604Z-af7ac96fc1834100`, commit `da660a4fa71f`
- conclusion: **strongly_supported**, the configuration records an injected trace fault (store_address); the failure is the comparator detecting it, not a defect observed in RTL
- why this tier: the run's configuration records an injected fault, but that record is the expected answer, not a verification: no control run without the fault passed at the same setup; the failing run has not been reproduced, so the isolation rests on one run

## Provenance
trust FAILED (R3 the run failed), dirty=False, complete=False; problems: not observed by the recorder: field_not_reported:csrs:rtl, field_not_reported:privilege:rtl, field_not_reported:trap:rtl

## Hypotheses

| id | kind | tier | why |
|---|---|---|---|
| H1 | configuration | strongly_supported | the run's configuration records an injected fault, but that record is the expected answer, not a verification: no control run without the fault passed at the sa |
| H2 | module | weak | rests on the design annotation (an inferred link), not on a recorded dependency |

## Diagnostic next steps (not executed)
- H1: re-run with the configured fault removed; the failure should disappear
- H2: run the module's own directed tests and compare against the reference model at the failing instruction; the annotation is a design table, not a traced dependency

## Audit trail

| step | query | found |
|---|---|---|
| 1 execution and evidence | history.facts + EXECUTION_PRODUCES_EVIDENCE | {'execution': '20261216T162604Z-af7ac96fc1834100', 'test': 'ibex-mut:csr:store_address', 'outcome': 'fail'} |
| 2 provenance | provenance check | {'complete': False, 'problems': ['not observed by the recorder: field_not_reported:csrs:rtl, field_not_reported:privilege:rtl, field_not_rep |
| 3 RTL modules | history.repo_paths + FILE_CONTAINS_MODULE + MODULE_DEPENDS_ON_MODULE | {'files': 1, 'modules': []} |
| 4 revision changes | investigate_regression + classify_failure + history.differences | {'baseline': None, 'class': None, 'changed_files_read': [], 'commits': []} |
| 5 history | investigate.history + clusters.related_failures | {'timeline_runs': 6, 'same_signature': 5, 'fixes_seen': 0} |
| 6 ranked hypotheses | investigate.investigate | {'hypotheses': [('H1', 'configuration', 'strongly_supported'), ('H2', 'module', 'weak')]} |
| 7 support and contradiction | investigate.investigate (evidence lists) | {'H1': {'support': 1, 'contradicting': 0, 'set_aside': 0}, 'H2': {'support': 2, 'contradicting': 0, 'set_aside': 0}} |
| 8 diagnostic tests | recommend.recommend_tests | {'recommended': [], 'why_none': 'no changed file to select tests from'} |
