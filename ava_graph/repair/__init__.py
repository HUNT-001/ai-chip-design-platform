"""Day 16: closed-loop RTL debugging and guarded repair.

    view = evidence.load_campaign(cdir, repo)                 # Day 14 analysis + Day 13 executions
    tri = triage.triage(view, catalog, model, baseline)       # what kind of failure each one is
    cor = correlate.correlate(tri["failures"], history)       # duplicates, groups, regression status
    rca = rootcause.analyse(...)                              # ranked hypotheses with evidence
    plan = experiments.plan(rca, ...)                         # experiments that separate them
    req = repair.request(...); cands = repair.generate(req)   # only when the evidence allows it
    val = validate.validate(cand_dir, ...)                    # isolated worktree, baseline vs patch
    a = assess.assess(...); assess.decide(cand_dir, "engineer", "approve")

Everything builds on earlier days: Day 14 normalisation and conflicts, Day 13
error classes, Day 15 knowledge model, revision diff, planner and adaptive
engine, Day 7 diff safety checks, worktree isolation and hash-chained audit log,
Day 6/7 evidence tiers.  Nothing here pushes, merges or edits a tracked branch.
"""
