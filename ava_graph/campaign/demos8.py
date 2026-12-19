"""The three Day 8 demonstrations, on the tinysoc-c fixture, with real fixture runs.

    python -m ava_graph.campaign.demos8 --out demos8.json

1. an RTL change -> risk assessment
2. the planner -> a prioritized campaign under a budget (over budget: full plan,
   subset and trade-offs)
3. the campaign approved by a named engineer and executed through the scheduler,
   with adaptive decisions, sealed records and a verified audit chain

The design and simulator are synthetic (see ``bench``).  No Verilator, Spike,
Vivado or hardware is used.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any, Dict

from .. import forge
from ..intel import holdout as HO
from . import bench as B
from . import benchmark as BM
from . import planner as P
from . import risk as RK
from . import scheduler as S


def run(seed: int = 7, engineer: str = "Pavan (demo approval)") -> Dict[str, Any]:
    tmp = B.tmpdir("ava-day8-demo-")
    try:
        h = BM.history(seed, tmp)
        repo = h["repo"]
        g = B.ingest(h["runs"], repo)
        change = {"rtl/shifter.sv": HO.rtl_text("shifter", "a >> (b & 31)"),
                  "rtl/alu_and.sv": HO.rtl_text("alu_and", "a | b")}
        B.commit(repo, change, h["day"] + 1, "update")
        files = sorted(change)
        risk = RK.assess(g, files=files)
        full = P.plan(g, {"kind": "changed_module", "files": files}, catalog=B.CATALOG,
                      constraints={"max_parallel": 2})
        budget = round(full["estimated_duration"]["sequential_s"] * 0.5, 4)
        plan = P.plan(g, {"kind": "transitive_dependents", "files": files}, catalog=B.CATALOG,
                      constraints={"budget_s": budget, "max_parallel": 2})
        cdir = S.create(tmp / "campaigns", plan)
        refused = None
        try:
            S.run(cdir, B.make_runner(tmp / "exec", repo))
        except S.CampaignError as exc:
            refused = str(exc)
        S.approve(cdir, engineer, note="demo 3")
        st = S.run(cdir, B.make_runner(tmp / "exec", repo), workers=2)
        return {
            "demo1_risk": {k: risk[k] for k in ("assessment_id", "overall", "affected_modules", "interpretation",
                                                "missing_information", "recommended_actions")},
            "demo2_plan": {"campaign_id": plan["campaign_id"], "budget_s": budget,
                           "selected": [(s["test"], s["priority"], s["stage"], s["repeats"], s["estimated_s"])
                                        for s in plan["selected_tests"]],
                           "excluded": plan["excluded_tests"], "budget": plan["budget"],
                           "estimated_duration": plan["estimated_duration"]},
            "demo3_execution": {"refused_before_approval": refused, "state": st["state"],
                                "results": {k: st["results"][k] for k in (
                                    "runs", "passed", "failed", "blocked", "failing_tests", "retried",
                                    "measured_wall_s", "measured_run_sum_s", "estimated_sequential_s",
                                    "estimated_parallel_s", "parallel_efficiency")},
                                "decisions": [{k: d[k] for k in ("rule", "trigger", "modification", "explanation",
                                                                 "audit_ref")} for d in st["results"]["decisions"]],
                                "records": sorted(p.name for p in (cdir / "records").iterdir()),
                                "audit_chain": st["audit_chain"],
                                "audit_actions": [e["action"] for e in st["audit"]]},
            "forge_panel": forge.campaign_panel(plan, st),
            "artifacts": {"risk_assessment.json": risk, "campaign_manifest.json": plan,
                          "campaign_audit_jsonl.txt": (cdir / "audit.jsonl").read_bytes(),
                          "campaign_results.json": st["results"],
                          "sealed_record_sample.json": next(iter(sorted((cdir / "records").iterdir()))).read_bytes(),
                          "test_catalog.json": B.CATALOG},
            "labels": ["synthetic fixture design and simulator", "fixture runs are real processes with sealed records",
                       "the approval name is a demo value, not a real sign-off"]}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    doc = run(a.seed)
    out = Path(a.out)
    for name, body in doc.pop("artifacts").items():
        data = body if isinstance(body, bytes) else (json.dumps(body, indent=1, default=str) + "\n").encode("utf-8")
        (out.parent / name).write_bytes(data)
    out.write_text(json.dumps(doc, indent=1, default=str), encoding="utf-8")
    print(json.dumps({"risk": doc["demo1_risk"]["overall"], "plan": doc["demo2_plan"]["campaign_id"],
                      "selected": len(doc["demo2_plan"]["selected"]), "state": doc["demo3_execution"]["state"],
                      "failing": doc["demo3_execution"]["results"]["failing_tests"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
