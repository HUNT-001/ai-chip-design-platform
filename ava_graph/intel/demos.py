"""The three Day 6 demonstrations, written as raw JSON and Markdown.

    python -m ava_graph.intel.demos --out DIR [--sample day4_sample_graph.json]

1. a regression detected between two executions
2. a failure traced to its RTL and evidence
3. an RTL change analysed, with the next tests recommended (none are run)

Each runs on the labelled synthetic fixture (built here, needs git) and, when
``--sample`` names a saved real graph such as the Day 4 Ibex sample, on that
too.  File names say which.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from ..store import GraphStore
from . import explain as E
from . import history as H
from . import investigate as I
from . import recommend as R
from . import scenarios as SC


def _w(out: Path, name: str, obj: Any) -> None:
    p = out / name
    if isinstance(obj, str):
        p.write_text(obj, encoding="utf-8")
    else:
        p.write_text(json.dumps(obj, indent=2, sort_keys=True, default=str), encoding="utf-8")
    sys.stdout.write(f"wrote {ascii(str(p))[1:-1]}\n")   # ASCII on any console


def fixture(out: Path) -> None:
    w = SC.build()
    try:
        g, x = w["graph"], w["executions"]
        _w(out, "demo1_fixture_compare_executions.json",
           H.compare_executions(g, x[("n1", "t-add", 1)], x[("n2", "t-add", 1)]))
        _w(out, "demo1_fixture_compare_campaigns_n1_n2.json", H.compare_campaigns(g, "n1", "n2"))
        _w(out, "demo1_fixture_regression_events.json", H.regression_events(g))
        fid = SC.failure_of(w, ("n2", "t-add", 1))
        _w(out, "demo2_fixture_investigate_n2_t-add.json", I.investigate(g, fid))
        _w(out, "demo2_fixture_explain_n2_t-add.md", E.render_markdown(E.explain_execution(g, x[("n2", "t-add", 1)])))
        _w(out, "demo2_fixture_explain_n3_t-csr.md", E.render_markdown(E.explain_execution(g, x[("n3", "t-csr", 1)])))
        _w(out, "demo3_fixture_recommend_commit_c2.json", R.recommend_tests(g, commit=w["commits"]["c2"][:12]))
        _w(out, "demo3_fixture_recommend_rtl_mul.json", R.recommend_tests(g, files=["rtl/mul.sv"]))
        _w(out, "fixture_commits.json", {k: v for k, v in w["commits"].items()})
    finally:
        SC.cleanup(w)


def real(out: Path, sample: Path) -> None:
    g = GraphStore.load(sample)
    commits = {}
    for x in g.of_kind("Execution"):
        f = H.facts(g, x)
        if f["commit_node"]:
            commits[f["commit"][:12]] = g.nodes[f["commit_node"]]["props"].get("committed_at") or ""
    order = sorted(commits, key=lambda c: commits[c])
    rows = []
    for a, b in zip(order, order[1:]):
        r = H.compare_revisions(g, a, b)
        rows.append({"base": a, "new": b, "counts": r["counts"], "behaviour_changed": r["behaviour_changed"]})
        if r["behaviour_changed"]:
            _w(out, f"demo1_real_compare_revisions_{a[:7]}_{b[:7]}.json", r)
    _w(out, "demo1_real_revision_series.json", rows)
    changed = next((r for r in rows if r["behaviour_changed"]), None)
    if changed:
        t = changed["behaviour_changed"][0]
        xs = [f for f in H.executions_of(g, test=t) if f["commit"] and f["commit"].startswith(changed["new"])]
        if xs and xs[-1]["failures"]:
            _w(out, "demo2_real_investigate.json", I.investigate(g, xs[-1]["failures"][0]))
            _w(out, "demo2_real_explain.md", E.render_markdown(E.explain_execution(g, xs[-1]["execution"])))
    _w(out, "demo3_real_recommend_ibex_load_store_unit.json",
       R.recommend_tests(g, files=["rtl/ibex_load_store_unit.sv"]))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--sample", type=Path, default=None)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    fixture(a.out)
    if a.sample:
        real(a.out, a.sample)
    return 0


if __name__ == "__main__":
    sys.exit(main())
