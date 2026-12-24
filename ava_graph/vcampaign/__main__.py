"""python -m ava_graph.vcampaign <command>

    validate SPEC                              check a spec; exit 0 valid, 2 invalid
    plan SPEC --root DIR                       validate, plan and store (CREATED -> PLANNED); prints the id
    approve CDIR --engineer NAME               the Day 8 approval
    cancel CDIR --actor NAME [--reason TEXT]
    run CDIR --repo DIR [--workers N]          execute the approved campaign, then analyse it
    analyze CDIR --repo DIR                    re-analyse kept records (no tool runs)
    status CDIR                                stage states and the assessment
    ingest CDIR --repo DIR --graph SNAP        add the campaign to a graph snapshot
    query --graph SNAP QUESTION [--campaign ID] [--commit SHA]
    reproduce CDIR EXECUTION_ID --repo DIR --out DIR [--confirm]
    demo --root DIR --repo DIR --engineer NAME run the clean and the bug-injected ALU campaigns

Output is json.dumps (ASCII-escaped) on stdout; messages go to stderr.
Exit status: 0 done, 1 the campaign assessment is not OBJECTIVES_MET, 2 usage or input error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..campaign import scheduler as S
from . import forgeview as VF
from . import graphx as GX
from . import orchestrate as O
from . import spec as SP


def _out(obj) -> None:
    print(json.dumps(obj, indent=1, sort_keys=True, default=str))


def _iso(a) -> dict:
    """The stages' isolation; ``--unsafe-no-sandbox`` drops only the sandbox, and the records say so."""
    from . import stages as ST
    return dict(ST.ISOLATION, sandbox="unsafe-no-sandbox") if a.unsafe_no_sandbox else dict(ST.ISOLATION)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ava_graph.vcampaign")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("validate"); p.add_argument("spec")
    p = sub.add_parser("plan"); p.add_argument("spec"); p.add_argument("--root", required=True)
    p = sub.add_parser("approve"); p.add_argument("cdir"); p.add_argument("--engineer", required=True)
    p = sub.add_parser("cancel"); p.add_argument("cdir"); p.add_argument("--actor", required=True)
    p.add_argument("--reason", default="")
    p = sub.add_parser("run"); p.add_argument("cdir"); p.add_argument("--repo", required=True)
    p.add_argument("--workers", type=int)
    p.add_argument("--unsafe-no-sandbox", action="store_true", help="run tool stages without the bubblewrap sandbox; every record says so. Without it, a machine with no usable bwrap refuses to run them")
    p = sub.add_parser("analyze"); p.add_argument("cdir"); p.add_argument("--repo", required=True)
    p = sub.add_parser("status"); p.add_argument("cdir")
    p = sub.add_parser("ingest"); p.add_argument("cdir"); p.add_argument("--repo", required=True)
    p.add_argument("--graph", required=True)
    p = sub.add_parser("query"); p.add_argument("--graph", required=True); p.add_argument("question")
    p.add_argument("--campaign"); p.add_argument("--commit")
    p = sub.add_parser("reproduce"); p.add_argument("cdir"); p.add_argument("execution_id")
    p.add_argument("--repo", required=True); p.add_argument("--out", required=True)
    p.add_argument("--confirm", action="store_true")
    p = sub.add_parser("demo"); p.add_argument("--root", required=True); p.add_argument("--repo", required=True)
    p.add_argument("--engineer", required=True); p.add_argument("--graph")
    p.add_argument("--unsafe-no-sandbox", action="store_true", help="run tool stages without the bubblewrap sandbox; every record says so. Without it, a machine with no usable bwrap refuses to run them")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "validate":
            errs = SP.validate(O.spec_from_file(Path(a.spec)))
            _out({"valid": not errs, "errors": errs})
            return 0 if not errs else 2
        if a.cmd == "plan":
            cdir = O.create(Path(a.root), O.spec_from_file(Path(a.spec)))
            _out({"campaign_id": cdir.name, "dir": str(cdir), "vstate": O.vstate(cdir)})
            return 0
        if a.cmd == "approve":
            _out({"state": O.approve(Path(a.cdir), a.engineer)})
            return 0
        if a.cmd == "cancel":
            _out({"state": O.cancel(Path(a.cdir), a.actor, a.reason)})
            return 0
        if a.cmd in ("run", "analyze"):
            cdir = Path(a.cdir)
            an = (O.run(cdir, Path(a.repo), workers=a.workers, history_root=cdir.parent, isolation=_iso(a))
                  if a.cmd == "run"
                  else O.analyze(cdir, Path(a.repo), history_root=cdir.parent))
            s = O.summary(an)
            _out(s)
            return 0 if s["overall"] == "OBJECTIVES_MET" else 1
        if a.cmd == "status":
            _out(VF.status(Path(a.cdir)))
            return 0
        if a.cmd == "ingest":
            from ..store import GraphStore
            snap = Path(a.graph)
            g = GraphStore.load(snap) if snap.exists() else GraphStore()
            res = O.ingest(g, Path(a.cdir), Path(a.repo))
            g.save(snap)
            _out(res)
            return 0
        if a.cmd == "query":
            from ..store import GraphStore
            g = GraphStore.load(Path(a.graph))
            q = a.question
            if q == "tools_for_revision":
                _out(GX.tools_for_revision(g, a.commit))
            elif q in ("recurring_failures", "regression_candidates"):
                _out(getattr(GX, q)(g))
            elif q in ("objectives", "weak_evidence", "assessment_support", "disagreements"):
                _out(getattr(GX, q)(g, a.campaign))
            else:
                print(f"unknown question {q!r}", file=sys.stderr)
                return 2
            return 0
        if a.cmd == "reproduce":
            _out(O.reproduce(Path(a.cdir), a.execution_id, Path(a.repo), Path(a.out), confirm=a.confirm))
            return 0
        if a.cmd == "demo":
            from ..store import GraphStore
            repo, root = Path(a.repo), Path(a.root)
            g = GraphStore()
            rows = []
            for name in ("alu_good.json", "alu_buggy.json"):
                cdir = O.create(root, O.spec_from_file(repo / "phase3" / "campaigns" / name))
                O.approve(cdir, a.engineer)
                an = O.run(cdir, repo, history_root=root, isolation=_iso(a))
                rows.append(O.summary(an))
            for cdir in O.find(root):
                O.analyze(cdir, repo, history_root=root)
                O.ingest(g, cdir, repo)
            if a.graph:
                g.save(Path(a.graph))
            _out(rows)
            return 0
    except (SP.SpecError, O.CampaignError, S.CampaignError, OSError, ValueError) as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
