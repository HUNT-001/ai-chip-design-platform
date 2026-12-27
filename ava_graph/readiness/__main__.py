"""python -m ava_graph.readiness <command>

    assess    --repo R --catalog C --requirements Q --policy P --campaigns DIR [--waivers W] [--mutation M]
              --as-of YYYY-MM-DD --out OUT          assessment.json, dossier.json, READINESS_REPORT.md
    verify    --dossier OUT/dossier.json (and the same inputs as assess)   re-derive and compare
    run-closure --assessment A --repo R --catalog C --root ROOT --engineer NAME
              run the closure plan's runnable tests as one Day 14 campaign (needs the tools)
    mutate    --repo R --catalog C --out DIR [--per-module 6] [--seed 18] [--engineer NAME]
    waiver    {request,approve,reject,revoke,list} --log W ...
    scenarios --repo R --out DIR                      the 25 controlled readiness scenarios
    compare   --old D1 --new D2                       two dossiers side by side
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import closure as CL
from . import dossier as DS
from . import mutation as MT
from . import policy as PO
from . import service as SV
from . import waivers as WV


def _p(o) -> None:
    sys.stdout.write(json.dumps(o, indent=1, sort_keys=True, default=str) + "\n")


def _inputs(ap):
    ap.add_argument("--repo", default=".")
    ap.add_argument("--catalog", default="phase18/catalog.json")
    ap.add_argument("--requirements", default="phase18/requirements.json")
    ap.add_argument("--policy", default=PO.DEFAULT_POLICY)
    ap.add_argument("--campaigns", action="append", default=[], help="a campaign root (searched for vspec.json)")
    ap.add_argument("--waivers")
    ap.add_argument("--mutation")
    ap.add_argument("--as-of", required=True)
    ap.add_argument("--budget-s", type=float)


def _run(a):
    dirs = [d for root in a.campaigns for d in SV.find_campaigns(Path(root))]
    return SV.run(Path(a.repo), a.catalog, a.requirements, a.policy, dirs, as_of=a.as_of,
                  waiver_log=Path(a.waivers) if a.waivers else None,
                  mutation_path=Path(a.mutation) if a.mutation else None, budget_s=a.budget_s)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ava_graph.readiness")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("assess"); _inputs(s); s.add_argument("--out", required=True)
    s = sub.add_parser("verify"); _inputs(s); s.add_argument("--dossier", required=True)
    s = sub.add_parser("run-closure")
    for k in ("--assessment", "--repo", "--catalog", "--root", "--engineer"):
        s.add_argument(k, required=True)
    s = sub.add_parser("mutate")
    for k in ("--repo", "--catalog", "--out"):
        s.add_argument(k, required=True)
    s.add_argument("--per-module", type=int, default=6); s.add_argument("--seed", type=int, default=18)
    s.add_argument("--engineer", default="ava-mutation"); s.add_argument("--workers", type=int, default=2)
    s.add_argument("--no-equivalence", action="store_true")
    s = sub.add_parser("waiver")
    s.add_argument("action", choices=("request", "approve", "reject", "revoke", "list"))
    s.add_argument("--log", required=True); s.add_argument("--by"); s.add_argument("--id")
    s.add_argument("--gaps", default=""); s.add_argument("--objectives", default="")
    s.add_argument("--justification", default=""); s.add_argument("--risk", default="")
    s.add_argument("--evidence", default=""); s.add_argument("--policy-version"); s.add_argument("--review-by")
    s.add_argument("--note", default=""); s.add_argument("--as-of")
    s = sub.add_parser("scenarios"); s.add_argument("--repo", default="."); s.add_argument("--out", required=True)
    s = sub.add_parser("compare"); s.add_argument("--old", required=True); s.add_argument("--new", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "assess":
        asm, d = _run(a)
        _p({"state": d["assessment"]["readiness"]["state"], "files": SV.write(Path(a.out), asm, d),
            "dossier_digest": d["dossier_digest"]})
        return 0
    if a.cmd == "verify":
        d = json.loads(Path(a.dossier).read_text(encoding="utf-8"))
        asm, _ = _run(a)
        v = DS.verify(d, asm)
        _p(v)
        return 0 if v["ok"] else 1
    if a.cmd == "run-closure":
        from ..planning import engine as PE
        asm = json.loads(Path(a.assessment).read_text(encoding="utf-8"))
        cat = json.loads((Path(a.repo) / a.catalog).read_text(encoding="utf-8"))
        plan = asm["closure_plan"]
        if not plan["run_tests"]:
            _p({"ran": False, "why": "the plan has no runnable test"})
            return 0
        spec = PE.vspec_for(plan["run_tests"], cat, f"closure {plan['plan_id']}", [])
        res = PE.day14_executor(Path(a.root), Path(a.repo), a.engineer)(spec, plan["plan_id"])
        _p({"ran": True, "campaign_id": res["campaign_id"], "vstate": res["analysis"]["vstate"],
            "tests": plan["run_tests"]})
        return 0
    if a.cmd == "mutate":
        cat = json.loads((Path(a.repo) / a.catalog).read_text(encoding="utf-8"))
        paths = list(cat["design"]["sources"])
        files = {p: (Path(a.repo) / p).read_text(encoding="utf-8") for p in paths}
        ms = MT.generate(files, paths)
        pick = MT.sample(ms, a.per_module, a.seed)
        doc = MT.run(pick, Path(a.repo), cat, Path(a.out), engineer=a.engineer, equivalence=not a.no_equivalence,
                     workers=a.workers)
        doc.update({"generated": len(ms), "sampled": len(pick), "seed": a.seed, "per_module": a.per_module})
        (Path(a.out) / "mutation.json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        _p({k: doc[k] for k in ("generated", "sampled", "valid", "killed", "survived", "score", "counts")})
        return 0
    if a.cmd == "waiver":
        log = WV.WaiverLog(Path(a.log))
        sp = lambda x: [y for y in x.split(",") if y]  # noqa: E731
        if a.action == "request":
            _p({"waiver_id": log.request(a.by, scope={"gaps": sp(a.gaps), "objectives": sp(a.objectives)},
                                         justification=a.justification, risk=a.risk, evidence=sp(a.evidence),
                                         policy_version=a.policy_version, review_by=a.review_by)})
        elif a.action == "list":
            _p(log.states(a.as_of, a.policy_version))
        else:
            _p({"waiver_id": a.id, "state": getattr(log, a.action)(a.id, a.by, a.note)})
        return 0
    if a.cmd == "scenarios":
        from . import scenarios as SC
        rows = SC.run_all(Path(a.repo), Path(a.out))
        _p({"passed": sum(r["ok"] for r in rows), "total": len(rows)})
        return 0 if all(r["ok"] for r in rows) else 1
    if a.cmd == "compare":
        ld = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))  # noqa: E731
        _p(SV.compare(ld(a.old), ld(a.new)))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
