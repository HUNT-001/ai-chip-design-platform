"""Conventional baselines for regression detection and root cause, on the same inputs as the engine.

    python -m research.day11.baselines_rca --graph g.json --requests req.json --out pred.json --method M

Like ``ava_graph/intel/infer.py`` this runs as its own process and is given
only the graph file and the requests file (opaque campaign pairs and failing
execution ids).  It never sees ground truth.  It reads the graph only through
``GraphStore`` lookups that a short SQL query could do just as well: no
dependency edges, no clustering, no trust rules beyond what is named below.

Methods (an engineer's scripts, written to be reasonable, not weak):

naive          regression = the test passed in the base campaign and failed in
               the new one.  Cause = the failing run's own commit, always.
careful        regression = every new run of the test failed, some base run
               passed, the source commit differs, and tool and configuration
               are unchanged; a failure with the same commit but a different
               tool or configuration is an environment change.  Cause = diff
               the failing run against the latest earlier passing run of the
               same test: different commit -> that commit; same commit but
               different tool or configuration -> environment; nothing differs
               or no earlier pass -> abstain.
careful_trust_rtl  (added after the first results, so post hoc) careful_trust,
               plus: a commit counts as a source change only if it modified an
               RTL file (.sv/.v/.svh/.vh); a README-only commit does not.
careful_trust  careful, plus: ignore runs whose recorded trust is not
               FAILED (for failures) or SUPPORTED/VERIFIED (for passes), and
               abstain when the failing run's trust is CONTRADICTORY,
               INCOMPLETE or UNVERIFIED or its tree was not clean.  This uses
               the trust labels already in the graph; it adds no reasoning.
"""
from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from ava_graph.store import GraphStore

PASS_OK = {"SUPPORTED", "VERIFIED"}
FAIL_OK = {"FAILED"}


RTL_EXT = (".sv", ".v", ".svh", ".vh")


PARENTS: Dict[str, List[str]] = {}


def rtl_commits(g: GraphStore) -> set:
    out = set()
    PARENTS.clear()
    for c in g.of_kind("Commit"):
        p = g.node(c)["props"]
        PARENTS[p["sha"]] = list(p.get("parents") or [])
    for c in g.of_kind("Commit"):
        paths = [g.node(f)["props"].get("path", "") for f in g.out(c, "COMMIT_MODIFIES_FILE")]
        if any(p.endswith(RTL_EXT) for p in paths):
            out.add(g.node(c)["props"]["sha"])
    return out


def facts(g: GraphStore) -> Dict[str, Dict[str, Any]]:
    out = {}
    for x in g.of_kind("Execution"):
        p = g.node(x)["props"]
        test = next(iter(g.out(x, "EXECUTION_RUNS_TEST")), None)
        camp = next(iter(g.out(x, "EXECUTION_IN_CAMPAIGN")), None)
        rev = next(iter(g.out(x, "EXECUTION_AT_REVISION")), None)
        rp = g.node(rev)["props"] if rev else {}
        tools = sorted((g.node(t)["props"]["name"], g.node(t)["props"]["version"])
                       for t in g.out(x, "EXECUTION_USES_TOOL"))
        out[p["id"]] = {
            "node": x, "test": g.node(test)["props"]["id"] if test else None,
            "campaign": g.node(camp)["props"]["id"] if camp else None,
            "outcome": p.get("outcome"), "trust": p.get("trust"), "started": p.get("started_at") or "",
            "commit": rp.get("commit"), "dirty": rp.get("dirty"), "tools": tools,
            "config": tuple(sorted(g.out(x, "EXECUTION_USES_CONFIGURATION"))),
            "activity": p.get("activity"),
        }
    return out


def _env_same(a, b) -> bool:
    return a["tools"] == b["tools"] and a["config"] == b["config"]


def _path(new: str, old: str, limit: int = 500) -> List[str]:
    """Commits after ``old`` up to ``new`` (newest first), following first parents."""
    out, cur = [], new
    while cur and cur != old and len(out) < limit:
        out.append(cur)
        ps = PARENTS.get(cur) or []
        cur = ps[0] if ps else None
    return out if cur == old else [new]


def _blame(a, b, method: str, rtl: set) -> Optional[str]:
    """The commit to blame between passing run ``a`` and failing run ``b``, or None."""
    if a["commit"] == b["commit"]:
        return None
    if method != "careful_trust_rtl":
        return b["commit"]
    return next((c for c in _path(b["commit"], a["commit"]) if c in rtl), None)


def _src_changed(a, b, method: str, rtl: set) -> bool:
    return _blame(a, b, method, rtl) is not None


def compare(F, base: str, new: str, method: str, rtl: set = frozenset()) -> Dict[str, Any]:
    by = collections.defaultdict(lambda: {"b": [], "n": []})
    for f in F.values():
        if f["campaign"] == base:
            by[f["test"]]["b"].append(f)
        elif f["campaign"] == new:
            by[f["test"]]["n"].append(f)
    tests = []
    for test, s in sorted(by.items()):
        b, n = s["b"], s["n"]
        if method.startswith("careful_trust"):
            b = [f for f in b if f["outcome"] != "pass" or f["trust"] in PASS_OK]
            n = [f for f in n if f["outcome"] == "pass" or f["trust"] in FAIL_OK]
        bp = [f for f in b if f["outcome"] == "pass"]
        nf = [f for f in n if f["outcome"] == "fail"]
        status, reg, cause = "stable", False, None
        if method == "naive":
            if bp and nf:
                status, reg, cause = "new_failure", True, "source_change"
        else:
            if bp and n and len(nf) == len(n):
                status = "new_failure"
                if any(_src_changed(x, y, method, rtl) for x in bp for y in nf) and \
                        all(_env_same(bp[-1], y) for y in nf):
                    reg, cause = True, "source_change"
                else:
                    cause = "environment"
            elif bp and nf:
                status, cause = "intermittent", "unknown"
        tests.append({"test": test, "status": status, "regression": reg, "cause": cause})
    return {"base": base, "new": new, "tests": tests}


def investigate(F, eid: str, method: str, rtl: set = frozenset()) -> Dict[str, Any]:
    cur = F.get(eid)
    out = {"execution": eid, "tier": "insufficient_evidence", "kind": None, "commit": None,
           "method": method}
    if cur is None:
        return out
    if method == "naive":
        return {**out, "tier": "strongly_supported", "kind": "commit", "commit": cur["commit"]}
    if method.startswith("careful_trust") and (cur["trust"] not in FAIL_OK or cur["dirty"] is not False):
        return {**out, "gate": f"failing run trust {cur['trust']}, dirty={cur['dirty']}"}
    prev = [f for f in F.values() if f["test"] == cur["test"] and f["outcome"] == "pass"
            and f["started"] < cur["started"]]
    if method.startswith("careful_trust"):
        prev = [f for f in prev if f["trust"] in PASS_OK and f["dirty"] is False]
    if not prev:
        return {**out, "gate": "no earlier passing run"}
    base = max(prev, key=lambda f: f["started"])
    blame = _blame(base, cur, method, rtl)
    if blame:
        return {**out, "tier": "strongly_supported", "kind": "commit", "commit": blame}
    if not _env_same(base, cur):
        return {**out, "tier": "strongly_supported", "kind": "environment"}
    return {**out, "gate": "nothing differs from the last passing run"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--graph", required=True)
    ap.add_argument("--requests", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--method", choices=["naive", "careful", "careful_trust", "careful_trust_rtl"], required=True)
    a = ap.parse_args(argv)
    g = GraphStore.load(Path(a.graph))
    req = json.loads(Path(a.requests).read_text(encoding="utf-8"))
    F = facts(g)
    rtl = rtl_commits(g)
    pred = {"method": a.method,
            "compare": [compare(F, b, n, a.method, rtl) for b, n in req.get("compare", [])],
            "investigate": [investigate(F, e, a.method, rtl) for e in req.get("investigate", [])]}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(pred, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
