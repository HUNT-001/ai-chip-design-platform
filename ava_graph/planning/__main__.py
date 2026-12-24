"""Day 15 planning from the command line.

    python -m ava_graph.planning plan    --repo . --base A --target B [--catalog phase15/catalog.json]
                                         [--budget 60] [--root plans/] [--probe]
    python -m ava_graph.planning approve --plan plans/VP-... --engineer "Name" [--no-expansion]
                                         [--expansion-budget 120]
    python -m ava_graph.planning run     --plan plans/VP-... --repo . [--campaigns campaigns/]
                                         [--cache cache/] [--no-cache] [--max-rounds 4]
    python -m ava_graph.planning explain --plan plans/VP-...

``plan`` reads git only.  ``run`` refuses a plan no engineer approved, runs the
selected tests through the Day 14 orchestrator, reuses verified cache entries,
expands on failures, writes report.json and appends ``history.jsonl`` next to
the plan directory.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import cache as CA
from . import engine as E
from . import explain as X
from . import knowledge as K
from . import service as SV


def _load(d: Path, n: str):
    return json.loads((Path(d) / n).read_text(encoding="utf-8"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ava_graph.planning")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--repo", default=".")
    p.add_argument("--base", required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--catalog", default="phase15/catalog.json")
    p.add_argument("--budget", type=float)
    p.add_argument("--mandatory", nargs="*", default=[])
    p.add_argument("--release", action="store_true")
    p.add_argument("--root", default="plans")
    p.add_argument("--probe", action="store_true", help="check tool availability on this machine")
    a = sub.add_parser("approve")
    a.add_argument("--plan", required=True)
    a.add_argument("--engineer", required=True)
    a.add_argument("--no-expansion", action="store_true")
    a.add_argument("--expansion-budget", type=float)
    a.add_argument("--note", default="")
    r = sub.add_parser("run")
    r.add_argument("--plan", required=True)
    r.add_argument("--repo", default=".")
    r.add_argument("--catalog", default="phase15/catalog.json")
    r.add_argument("--campaigns", default="campaigns")
    r.add_argument("--cache", default="vplan-cache")
    r.add_argument("--no-cache", action="store_true")
    r.add_argument("--max-rounds", type=int, default=4)
    r.add_argument("--workers", type=int)
    r.add_argument("--unsafe-no-sandbox", action="store_true", help="run tools without the bubblewrap sandbox; every record says so. Without it, a machine with no usable bwrap refuses to run them")
    x = sub.add_parser("explain")
    x.add_argument("--plan", required=True)
    args = ap.parse_args(argv)

    if args.cmd == "plan":
        from ..vcampaign import tools as T
        root = Path(args.root)
        cons = {"budget_s": args.budget, "mandatory": args.mandatory, "release": args.release}
        b = SV.plan_change(Path(args.repo), args.base, args.target, args.catalog, constraints=cons,
                           history=K.load_history(root / "history.jsonl"), probe=T.probe if args.probe else None)
        d = root / b["plan"]["plan_id"]
        if not d.exists():
            E.create(root, b["plan"], b["impact"], b["risk"])
        (d / "explain.md").write_text(X.report(b["plan"], b["impact"], b["risk"]), encoding="utf-8")
        pl = b["plan"]
        print(json.dumps({"plan_dir": str(d), "status": pl["status"], "selected": pl["selected"],
                          "mandatory": pl["mandatory"], "excluded": pl["excluded"],
                          "unresolved_objectives": pl["unresolved_objectives"],
                          "estimate_s": pl["estimate"]["sequential_s"],
                          "full_regression_estimate_s": pl["full_regression"]["estimate"]["sequential_s"]}, indent=1))
        return 0
    if args.cmd == "approve":
        print(E.approve(Path(args.plan), args.engineer, allow_expansion=not args.no_expansion,
                        expansion_budget_s=args.expansion_budget, note=args.note))
        return 0
    if args.cmd == "run":
        from ..vcampaign import tools as T
        d = Path(args.plan)
        st = E.state(d)
        if st["state"] not in ("APPROVED", "INTERRUPTED"):
            print(f"plan is {st['state']}; approve it first", file=sys.stderr)
            return 2
        repo = Path(args.repo).resolve()
        cat = json.loads((repo / args.catalog).read_text(encoding="utf-8"))
        files = {p.relative_to(repo).as_posix(): p.read_text(encoding="utf-8")
                 for r in cat["design"]["roots"] for p in (repo / r).rglob("*") if p.is_file()}
        hist_path = d.parent / "history.jsonl"
        model = K.build(cat, files, history=K.load_history(hist_path))
        from ..vcampaign import stages as VST
        iso = dict(VST.ISOLATION, sandbox="unsafe-no-sandbox") if args.unsafe_no_sandbox else None
        ex = E.day14_executor(Path(args.campaigns), repo, st["approval"]["engineer"], workers=args.workers,
                              isolation=iso)
        rep = E.execute(d, model, cat, repo, ex, cache=None if args.no_cache else CA.Cache(Path(args.cache)),
                        probe=T.probe, max_rounds=args.max_rounds)
        imp = _load(d, "impact.json")
        with hist_path.open("a", encoding="utf-8") as f:
            for h in E.history_entries(rep, imp, _load(d, "plan.json")["target"]):
                f.write(json.dumps(h, sort_keys=True) + "\n")
        (d / "explain.md").write_text(X.report(_load(d, "plan.json"), imp, _load(d, "risk.json"), rep),
                                      encoding="utf-8")
        print(json.dumps({"stop": rep["assessment"]["stop"], "actual": rep["actual"],
                          "added_by_expansion": rep["added_by_expansion"]}, indent=1))
        return 0 if rep["assessment"]["success"] else 1
    if args.cmd == "explain":
        d = Path(args.plan)
        rep = _load(d, "report.json") if (d / "report.json").exists() else None
        print(X.report(_load(d, "plan.json"), _load(d, "impact.json"), _load(d, "risk.json"), rep))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
