"""Day 16 command line (run on the machine that has the tools; the API never runs anything).

    python -m ava_graph.repair diagnose --repo R --catalog phase15/catalog.json --failing CP_DIR
                                        [--baseline CP_DIR] --cases DIR
    python -m ava_graph.repair experiments --case DIR --repo R --engineer NAME [--budget-s 120]
    python -m ava_graph.repair repair --case DIR --group G-... --repo R --engineer NAME --approved-by NAME
    python -m ava_graph.repair decide --case DIR --candidate RP-... --repo R --engineer NAME --decision approve|reject
    python -m ava_graph.repair panel --case DIR
    python -m ava_graph.repair engines

Output is ASCII-escaped JSON on stdout; messages go to stderr.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import assess as AS
from . import repair as RP
from . import service as SV


def _out(obj) -> None:
    print(json.dumps(obj, indent=1, sort_keys=True, default=str, ensure_ascii=True))


def _unsafe_factory(a):
    """None (the default executor, sandbox required) unless ``--unsafe-no-sandbox`` was given."""
    if not a.unsafe_no_sandbox:
        return None
    from ..planning import engine as E
    from ..vcampaign import stages as VST
    iso = dict(VST.ISOLATION, sandbox="unsafe-no-sandbox")
    return lambda r, w, e: E.day14_executor(r, w, e, isolation=iso)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ava_graph.repair")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("diagnose")
    d.add_argument("--repo", required=True)
    d.add_argument("--catalog", required=True)
    d.add_argument("--failing", required=True)
    d.add_argument("--baseline")
    d.add_argument("--cases", required=True)
    e = sub.add_parser("experiments")
    e.add_argument("--case", required=True)
    e.add_argument("--repo", required=True)
    e.add_argument("--engineer", required=True)
    e.add_argument("--budget-s", type=float, default=120.0)
    e.add_argument("--unsafe-no-sandbox", action="store_true", help="run tools without the bubblewrap sandbox; every record says so. Without it, a machine with no usable bwrap refuses to run them")
    r = sub.add_parser("repair")
    r.add_argument("--case", required=True)
    r.add_argument("--group", required=True)
    r.add_argument("--repo", required=True)
    r.add_argument("--engineer", required=True)
    r.add_argument("--approved-by", required=True)
    r.add_argument("--unsafe-no-sandbox", action="store_true", help="run tools without the bubblewrap sandbox; every record says so. Without it, a machine with no usable bwrap refuses to run them")
    k = sub.add_parser("decide")
    k.add_argument("--case", required=True)
    k.add_argument("--candidate", required=True)
    k.add_argument("--repo", required=True)
    k.add_argument("--engineer", required=True)
    k.add_argument("--decision", required=True, choices=("approve", "reject"))
    k.add_argument("--note", default="")
    p = sub.add_parser("panel")
    p.add_argument("--case", required=True)
    sub.add_parser("engines")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "diagnose":
            c = SV.diagnose(Path(a.repo), a.catalog, Path(a.failing), Path(a.cases),
                            baseline_cdir=Path(a.baseline) if a.baseline else None)
            _out({"case": str(c), **{k: v for k, v in SV.forge_panel(c).items() if k in ("case_id", "groups")}})
        elif a.cmd == "experiments":
            _out(SV.run_experiments(Path(a.case), Path(a.repo), a.engineer, budget_s=a.budget_s,
                                    executor_factory=_unsafe_factory(a)))
        elif a.cmd == "repair":
            _out(SV.repair_group(Path(a.case), a.group, Path(a.repo), a.engineer, approved_by=a.approved_by,
                                 executor_factory=_unsafe_factory(a),
                                 sandbox="unsafe-no-sandbox" if a.unsafe_no_sandbox else "bwrap"))
        elif a.cmd == "decide":
            _out(AS.decide(Path(a.case) / "candidates" / a.candidate, a.engineer, a.decision, a.note,
                           repo=Path(a.repo), case_dir=Path(a.case)))
        elif a.cmd == "panel":
            _out(SV.forge_panel(Path(a.case)))
        else:
            _out(RP.available_engines())
    except (RP.RepairError, ValueError, KeyError, OSError) as exc:
        print(f"error: {type(exc).__name__}: {exc}".encode("ascii", "backslashreplace").decode(), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
