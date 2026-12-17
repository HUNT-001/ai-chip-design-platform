"""The six benchmark questions on the in-memory graph.

Each function answers exactly what its namesake in ``relational.py`` answers,
and returns the same structure, so the harness can check the two agree before
it times either.  They use the store's indexes the way the real queries in
``ava_graph.queries`` do (adjacency by edge kind, node lookup by key hash).
"""
from __future__ import annotations

from collections import deque
from typing import Any, Dict, List, Sequence, Set, Tuple

from ..store import GraphStore


def _one(g: GraphStore, nid: str, kind: str):
    ids = g._out.get(nid, {}).get(kind)
    if not ids:
        return None
    return g.edges[next(iter(ids))]["dst"]


def _outs(g: GraphStore, nid: str, kind: str):
    return [g.edges[e]["dst"] for e in g._out.get(nid, {}).get(kind, ())]


def _ins(g: GraphStore, nid: str, kind: str):
    return [g.edges[e]["src"] for e in g._in.get(nid, {}).get(kind, ())]


def _commit_of(g: GraphStore, x: str):
    rv = _one(g, x, "EXECUTION_AT_REVISION")
    return _one(g, rv, "REVISION_OF_COMMIT") if rv else None


def _mod(g: GraphStore, m: str) -> Tuple[str, str]:
    p = g.nodes[m]["props"]
    return (p["path"], p["name"])


def b1_lookup(g: GraphStore, signature: str) -> List[Tuple[str, int]]:
    bid = g.find("Bug", signature=signature)
    if not bid:
        return []
    return sorted((g.nodes[f]["props"]["execution"], g.nodes[f]["props"]["index"])
                  for f in _outs(g, bid, "BUG_ASSOCIATED_WITH_FAILURE"))


def b2_failure_to_rtl(g: GraphStore, execution: str, idx: int) -> Dict[str, Any]:
    fid = g.find("Failure", execution=execution, index=idx)
    if not fid:
        return {}
    x = _one(g, fid, "FAILURE_OCCURS_IN_EXECUTION")
    c = _commit_of(g, x)
    changed: Set[Tuple[str, str]] = set()
    if c:
        for f in _outs(g, c, "COMMIT_MODIFIES_FILE"):
            changed.update(_mod(g, m) for m in _outs(g, f, "FILE_CONTAINS_MODULE"))
    return {"commit": g.nodes[c]["props"]["sha"] if c else None, "changed_modules": sorted(changed),
            "annotated": sorted(_mod(g, m) for m in _outs(g, fid, "FAILURE_AFFECTS_MODULE"))}


def _up(g: GraphStore, seeds, depth: int) -> Set[str]:
    seen = {m: 0 for m in seeds}
    q = deque(seeds)
    while q:
        m = q.popleft()
        d = seen[m]
        if d >= depth:
            continue
        for s in _ins(g, m, "MODULE_DEPENDS_ON_MODULE"):
            if s not in seen or seen[s] > d + 1:
                seen[s] = d + 1
                q.append(s)
    return set(seen)


def b3_correlate(g: GraphStore, keys: Sequence[Tuple[str, int]], depth: int = 3
                 ) -> List[Tuple[str, str, int]]:
    count: Dict[str, int] = {}
    for ex, i in set(map(tuple, keys)):
        fid = g.find("Failure", execution=ex, index=i)
        if not fid:
            continue
        for m in _up(g, _outs(g, fid, "FAILURE_AFFECTS_MODULE"), depth):
            count[m] = count.get(m, 0) + 1
    return sorted(_mod(g, m) + (n,) for m, n in count.items() if n >= 2)


def b4_commit_impact(g: GraphStore, sha: str, depth: int = 3) -> Dict[str, Any]:
    c = g.find("Commit", sha=sha)
    if not c:
        return {}
    files = _outs(g, c, "COMMIT_MODIFIES_FILE")
    seeds = [m for f in files for m in _outs(g, f, "FILE_CONTAINS_MODULE")]
    mods = _up(g, seeds, depth)
    failed, read = set(), set()
    for m in mods:
        for f in _ins(g, m, "FAILURE_AFFECTS_MODULE"):
            t = _one(g, _one(g, f, "FAILURE_OCCURS_IN_EXECUTION"), "EXECUTION_RUNS_TEST")
            if t:
                failed.add(g.nodes[t]["props"]["id"])
    for f in files:
        for ev in _ins(g, f, "EVIDENCE_COPY_OF_FILE"):
            for x in _ins(g, ev, "EXECUTION_READS_EVIDENCE"):
                t = _one(g, x, "EXECUTION_RUNS_TEST")
                if t:
                    read.add(g.nodes[t]["props"]["id"])
    return {"modules": sorted(_mod(g, m) for m in mods), "tests_failed": sorted(failed),
            "tests_read": sorted(read)}


def _anc(g: GraphStore, c: str) -> Set[str]:
    seen = {c}
    stack = [c]
    while stack:
        for p in _outs(g, stack.pop(), "COMMIT_CHILD_OF"):
            if p not in seen:
                seen.add(p)
                stack.append(p)
    return seen


def b5_regression(g: GraphStore, execution: str, idx: int) -> Dict[str, Any]:
    fid = g.find("Failure", execution=execution, index=idx)
    if not fid:
        return {}
    xf = _one(g, fid, "FAILURE_OCCURS_IN_EXECUTION")
    cf = _commit_of(g, xf)
    if not cf:
        return {}
    test, cfg = _one(g, xf, "EXECUTION_RUNS_TEST"), _one(g, xf, "EXECUTION_USES_CONFIGURATION")
    af = _anc(g, cf)
    best = None
    for x in _ins(g, test, "EXECUTION_RUNS_TEST"):
        p = g.nodes[x]["props"]
        if p.get("outcome") == "fail" or _one(g, x, "EXECUTION_USES_CONFIGURATION") != cfg:
            continue
        c = _commit_of(g, x)
        if not c or c == cf or c not in af:
            continue
        k = (g.nodes[c]["props"].get("committed_utc") or "", p["id"])
        if best is None or k > best[0]:
            best = (k, x, c)
    if best is None:
        return {"baseline": None, "commits": []}
    ab = _anc(g, best[2])
    files = set()
    for e in g._out.get(xf, {}).get("EXECUTION_READS_EVIDENCE", ()):
        ed = g.edges[e]
        if ed["props"].get("role") == "source":
            files.update(_outs(g, ed["dst"], "EVIDENCE_COPY_OF_FILE"))
    shas = sorted(g.nodes[c]["props"]["sha"] for c in af - ab
                  if files.intersection(_outs(g, c, "COMMIT_MODIFIES_FILE")))
    return {"baseline": g.nodes[best[1]]["props"]["id"], "commits": shas}


def b6_evidence_trace(g: GraphStore, eid: str) -> Dict[str, Any]:
    x = g.find("Execution", id=eid)
    if not x:
        return {}
    evs = set(_outs(g, x, "EXECUTION_READS_EVIDENCE")) | set(_outs(g, x, "EXECUTION_PRODUCES_EVIDENCE"))
    others = set()
    for ev in evs:
        others.update(_ins(g, ev, "EXECUTION_READS_EVIDENCE"))
        others.update(_ins(g, ev, "EXECUTION_PRODUCES_EVIDENCE"))
    others.discard(x)
    tests = {g.nodes[t]["props"]["id"] for o in others for t in [_one(g, o, "EXECUTION_RUNS_TEST")] if t}
    return {"evidence": len(evs), "executions": sorted(g.nodes[o]["props"]["id"] for o in others),
            "tests": sorted(tests)}


QUERIES = {"b1_lookup": b1_lookup, "b2_failure_to_rtl": b2_failure_to_rtl,
           "b3_correlate": b3_correlate, "b4_commit_impact": b4_commit_impact,
           "b5_regression": b5_regression, "b6_evidence_trace": b6_evidence_trace}
