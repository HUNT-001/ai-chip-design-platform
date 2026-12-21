# Day 12 prioritized backlog

The smallest set with the largest defensible effect. Each item has a red test committed before the fix.

| Order | Item | Evidence | Acceptance criteria | Status |
|---|---|---|---|---|
| 1 | Human attestation can't confirm | E1: 10/10 false VERIFIED | Attack assessed SUPPORTED with `NOT_INDEPENDENT`; a disagreeing human check still disputes | Done |
| 2 | Independent check must run a different program | E1: 10/10 false VERIFIED | Attack assessed SUPPORTED; a check by a second program still VERIFIED | Done |
| 3 | Commit must exist in the given repository | E1: 10/10 SUPPORTED | INCOMPLETE with a full checkout; unchanged with no repository, a non-git copy or a shallow clone | Done |
| 4 | Derived history computed once per graph revision | E9: 639 ms `recommend_tests`, 1.6 s `plan_campaign` at 8k | No fact recomputation on an unchanged graph; answers identical to a freshly loaded graph; writes seen at once; `recommend_tests` under 250 ms at 8k | Done |

Not taken on Day 12, with reasons, in `DAY_13_IMPLEMENTATION_BACKLOG.md`: hybrid storage, holdout generator changes, an overfitting patch case, the #217 adapter, removing `make push`.
