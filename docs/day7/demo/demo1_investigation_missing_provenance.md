# Investigation of failure `Failure:69c5e1546c68ecf1fa03`

- test `t-sll`, execution `x-01c211d653`, commit `88b4fa543276`
- conclusion: **insufficient_evidence**, no hypothesis is strong enough to name a cause
- why this tier: no decisive hypothesis

## Provenance
trust FAILED (R3 the run failed), dirty=True, complete=False; problems: dirty=True: the sources read are not the commit's

## Hypotheses

| id | kind | tier | why |
|---|---|---|---|
| H1 | module | insufficient_evidence | the failing run's tree was dirty=True: its sources are not the commit's |

## Diagnostic next steps (not executed)
- H1: run the module's own directed tests and compare against the reference model at the failing instruction; the annotation is a design table, not a traced dependency
- regression tests to run: t-sll (mandatory)

## Audit trail

| step | query | found |
|---|---|---|
| 1 execution and evidence | history.facts + EXECUTION_PRODUCES_EVIDENCE | {'execution': 'x-01c211d653', 'test': 't-sll', 'outcome': 'fail'} |
| 2 provenance | provenance check | {'complete': False, 'problems': ["dirty=True: the sources read are not the commit's"]} |
| 3 RTL modules | history.repo_paths + FILE_CONTAINS_MODULE + MODULE_DEPENDS_ON_MODULE | {'files': 1, 'modules': ['decode']} |
| 4 revision changes | investigate_regression + classify_failure + history.differences | {'baseline': 'x-1f78c6a68e', 'class': 'insufficient_provenance', 'changed_files_read': ['rtl/shifter.sv'], 'commits': []} |
| 5 history | investigate.history + clusters.related_failures | {'timeline_runs': 7, 'same_signature': 1, 'fixes_seen': 2} |
| 6 ranked hypotheses | investigate.investigate | {'hypotheses': [('H1', 'module', 'insufficient_evidence')]} |
| 7 support and contradiction | investigate.investigate (evidence lists) | {'H1': {'support': 2, 'contradicting': 0, 'set_aside': 0}} |
| 8 diagnostic tests | recommend.recommend_tests | {'recommended': ['t-sll'], 'why_none': None} |
