"""Day 18 end to end on real tools: partial regression -> assessment -> closure campaign -> re-assessment ->
mutation result -> dossier; then an RTL edit and a re-assessment of the edited revision.

    python scripts/day18_end_to_end.py --repo <checkout or worktree> --out <dir> [--mutation mutation.json]

Every campaign runs through the Day 14 orchestrator in <dir>/campaigns.  The checkout must be clean;
round 4 edits phase15/rtl/mc_ctrl.sv in it and restores it afterwards.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ava_graph.planning import engine as PE  # noqa: E402
from ava_graph.readiness import closure as CL, dossier as DS, service as RS  # noqa: E402
from ava_graph.readiness.policy import DEFAULT_POLICY  # noqa: E402

CAT, REQ, POL = "phase18/catalog.json", "phase18/requirements.json", DEFAULT_POLICY
AS_OF = "2026-12-24"
PARTIAL = ["t_top_smoke", "t_rst_sim", "t_alu_sim", "t_fifo_sim"]     # a reduced first round, as a quick check would


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--mutation")
    ap.add_argument("--engineer", default="PAVAN (Day 18 end-to-end)")
    a = ap.parse_args(argv)
    repo, out = Path(a.repo).resolve(), Path(a.out).resolve()
    camp = out / "campaigns"
    out.mkdir(parents=True, exist_ok=True)
    cat = json.loads((repo / CAT).read_text(encoding="utf-8"))
    log = {"rounds": []}

    def campaign(tests, nonce):
        t0 = time.time()
        spec = PE.vspec_for(tests, cat, nonce, [])
        res = PE.day14_executor(camp, repo, a.engineer, workers=2)(spec, nonce)
        return {"campaign_id": res["campaign_id"], "vstate": res["analysis"]["vstate"], "tests": tests,
                "wall_s": round(time.time() - t0, 1),
                "outcomes": {k: v["outcome"] for k, v in PE.test_outcomes(cat, tests, res["analysis"]).items()}}

    def assess(name, mutation=None):
        asm, d = RS.run(repo, CAT, REQ, POL, RS.find_campaigns(camp), as_of=AS_OF,
                        mutation_path=Path(mutation) if mutation else None)
        RS.write(out / name, asm, d)
        return asm, d

    # round 1: a reduced regression, then the assessment of what it left
    log["rounds"].append({"round": 1, **campaign(PARTIAL, "e2e-partial")})
    a1, d1 = assess("assessment-1-partial")
    # round 2: the closure plan's runnable tests, as one campaign
    plan = a1["closure_plan"]
    log["closure_plan"] = {k: plan[k] for k in ("plan_id", "run_tests", "estimated_s", "protected_actions",
                                                "manual_actions", "expected_closures")}
    log["rounds"].append({"round": 2, **campaign(plan["run_tests"], "e2e-closure")})
    a2, d2 = assess("assessment-2-after-closure")
    log["closure_evaluation"] = CL.evaluate(plan, a1["gaps"], a2["gaps"])
    # round 3: the same evidence plus the mutation run
    a3, d3 = assess("assessment-3-with-mutation", a.mutation) if a.mutation else (a2, d2)
    # round 4: edit mc_ctrl.sv (a comment-only edit; the bytes change, the behaviour does not)
    p = repo / "phase15/rtl/mc_ctrl.sv"
    orig = p.read_bytes()
    try:
        p.write_bytes(orig + b"// Day 18 end-to-end: a byte change to the controller source\n")
        a4, d4 = RS.run(repo, CAT, REQ, POL, RS.find_campaigns(camp), as_of=AS_OF,
                        mutation_path=Path(a.mutation) if a.mutation else None)
        RS.write(out / "assessment-4-after-rtl-edit", a4, d4)
        log["after_edit"] = {"state": d4["assessment"]["readiness"]["state"],
                             "stale_tests": sorted(t for t, v in a4["tests"].items() if v["state"] == "STALE"),
                             "fresh_tests": sorted(t for t, v in a4["tests"].items() if v["state"] == "PASS"),
                             "verify_old_dossier": DS.verify(d3, a4)}
    finally:
        p.write_bytes(orig)
    a5, d5 = RS.run(repo, CAT, REQ, POL, RS.find_campaigns(camp), as_of=AS_OF,
                    mutation_path=Path(a.mutation) if a.mutation else None)
    log["verify_after_restore"] = DS.verify(d3, a5)
    log["states"] = {n: d["assessment"]["readiness"]["state"] for n, d in
                     (("partial", d1), ("after_closure", d2), ("with_mutation", d3), ("after_edit", d4))}
    log["compare_3_4"] = RS.compare(d3, d4)
    (out / "end_to_end.json").write_text(json.dumps(log, indent=1, sort_keys=True, default=str) + "\n",
                                         encoding="utf-8")
    print(json.dumps({k: log[k] for k in ("states", "closure_plan")}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
