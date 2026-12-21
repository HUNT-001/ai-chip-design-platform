"""Verification campaigns over real EDA tools (Day 14).

A verification campaign is one controlled objective (for example "the ALU at
this revision matches its reference") checked by one or more tool stages.  It
reuses what is already here instead of adding a second framework:

    spec.py        the campaign document, its validation and its state machine
    tools.py       probes: is a tool on PATH, and which version
    stages.py      stage kinds -> commands run through ava_evidence.run_and_record
    planner.py     spec -> a plan in the Day 8 scheduler's format (a DAG of stages)
    normalize.py   sealed record + its files -> normalized results (raw kept)
    correlate.py   deterministic cross-tool correlation and conflict records
    assess.py      campaign-level assessment, many dimensions, no single score
    graphx.py      results, conflicts and the assessment in the verification graph
    orchestrate.py the lifecycle: create -> ... -> COMPLETED / PARTIALLY_COMPLETED / ...

Execution, dependencies, retries, resource limits, cancellation and recovery
are the Day 8/9 scheduler's (ava_graph.campaign.scheduler); each stage's
record is an ava-evidence/1.0 record sealed by ava_evidence.manifest.
"""
