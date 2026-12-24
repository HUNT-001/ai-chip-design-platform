# Coverage regression detection

`coverage.compare(old, new)` pairs observations by (module, type) and returns per pair:

- NEWLY_MEASURED / NO_LONGER_MEASURED
- IMPROVED / REGRESSED / UNCHANGED with the change in hit points, only when tool version, unit, adapter and **denominator** match
- NOT_COMPARABLE with the reason otherwise (a changed denominator means the design or instrumentation changed; the two numbers are not put side by side)

`service.compare(dossier_a, dossier_b)` adds gate, test and gap differences between two dossiers (two revisions or two policy versions). Point-level regressions (a point hit before and not now) are available from the two assessments' `uncovered` lists; the comparison does not yet diff them (Day 19 backlog).

Tested: `test_coverage_compare_refuses_different_denominators`.
