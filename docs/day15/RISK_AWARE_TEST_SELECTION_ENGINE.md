# Risk-aware test selection engine

Source: `ava_graph/planning/select.py` (`select`), schema `ava-vplan/1.0`. It extends Day 8 rather than replacing it: the budget fit is Day 8's `campaign.optimize.select`, which keeps every mandatory test and reports the cut it would need instead of applying it.

## Steps

1. Mandatory set (rules M1-M9, see `MANDATORY_AND_OPTIONAL_VERIFICATION_POLICY.md`), closed over prerequisites.
2. Risk-prioritised optional tests (S1, S2): candidates are tests linked to an affected module or exposed objective. Greedy order by band weight x basis weight + test risk + 2 x new (objective, module) pairs + failure history, cheapest first on ties. A candidate that adds nothing the campaign lacks is excluded as redundant (X2) unless it adds an independent engine (formal next to simulation) for a high-risk module (S2). Inferred-only links to potential modules below the risk threshold are excluded (X5).
3. Budget (Day 8 select). Mandatory tests over budget: plan `BLOCKED`, cut shown. Mandatory tests whose tools are missing: plan `BLOCKED`, the tests listed with X4.
4. Decision record for every catalog test.

## Output

selected, mandatory, optional, excluded, decisions (rule ids, reasons, input facts, alternatives considered, evidence refs), objective_coverage (addressed / inferred_only / unresolved), module_coverage (targeted / inferred_only / untested), coverage_semantics, estimate (kind `estimate`, `actual_s` null), budget, tools_unavailable, expected_risk_reduction (share of risk points with a non-inferred selected test; a heuristic), full_regression (always), reduction, expansion_triggers.

## Full-regression fallback

Every plan carries `full_regression` (all runnable tests, its estimate and objective coverage). The unknown-impact policy selects it outright.
