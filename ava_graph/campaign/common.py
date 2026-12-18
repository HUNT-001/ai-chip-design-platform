"""Measured facts the Day 8 engines share: what each test read, how long it took,
what coverage it reported.  Everything here is read from recorded executions."""
from __future__ import annotations

import hashlib
import json
import statistics
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

from ..store import GraphStore
from ..intel import history as H


def _p(g: GraphStore, n: str) -> Dict[str, Any]:
    return g.nodes[n]["props"]


def digest(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def all_tests(g: GraphStore) -> List[str]:
    return sorted({_p(g, t)["id"] for t in g.of_kind("Test")})


def runs(g: GraphStore, test: str) -> List[Dict[str, Any]]:
    try:
        return H.executions_of(g, test=test)
    except Exception:  # noqa: BLE001 - a test the graph does not know has no runs
        return []


def latest(g: GraphStore, test: str) -> Optional[Dict[str, Any]]:
    rs = runs(g, test)
    return rs[-1] if rs else None


def reads(g: GraphStore, test: str) -> List[str]:
    """Repo paths the test's latest recorded run read (recorded, derived through git)."""
    f = latest(g, test)
    return sorted(set(H.repo_paths(g, f["node"]).values())) if f else []


def module_files(g: GraphStore) -> Dict[str, str]:
    out = {}
    for f in g.of_kind("SourceFile"):
        for mid in g.out(f, "FILE_CONTAINS_MODULE"):
            out[_p(g, mid)["name"]] = _p(g, f)["path"]
    return out


def readers(g: GraphStore) -> Dict[str, List[str]]:
    """module -> tests whose latest run read the module's file."""
    files = module_files(g)
    by_file: Dict[str, List[str]] = {}
    for t in all_tests(g):
        for path in reads(g, t):
            by_file.setdefault(path, []).append(t)
    return {mod: sorted(by_file.get(path, [])) for mod, path in files.items()}


def _secs(a: Optional[str], b: Optional[str]) -> Optional[float]:
    if not a or not b:
        return None
    try:
        return (datetime.fromisoformat(b.replace("Z", "+00:00")) -
                datetime.fromisoformat(a.replace("Z", "+00:00"))).total_seconds()
    except ValueError:
        return None


def durations(g: GraphStore, test: str) -> List[float]:
    """Measured wall-clock seconds of each recorded run (ended_at - started_at)."""
    out = []
    for f in runs(g, test):
        p = _p(g, f["node"])
        d = _secs(p.get("started_at"), p.get("ended_at"))
        if d is not None and d >= 0:
            out.append(d)
    return out


def cost(g: GraphStore, test: str) -> Dict[str, Any]:
    """The measured cost of one run of ``test``: the median of its recorded durations.
    ``seconds`` is None when no run was measured; nothing is estimated in its place."""
    ds = durations(g, test)
    if not ds:
        return {"seconds": None, "basis": "unmeasured: no recorded run with start and end times", "runs": 0}
    return {"seconds": round(statistics.median(ds), 4), "basis": f"median of {len(ds)} measured run(s)",
            "runs": len(ds), "min": round(min(ds), 4), "max": round(max(ds), 4)}


def coverage(g: GraphStore, test: str) -> Optional[Dict[str, Any]]:
    """Functional coverage the test's latest run reported, or None when it reported none."""
    f = latest(g, test)
    if not f:
        return None
    for c in g.out(f["node"], "EXECUTION_REPORTS_COVERAGE"):
        p = _p(g, c)
        if p.get("total"):
            return {"execution": f["execution"], "covered": p["covered"], "total": p["total"],
                    "metric": p.get("metric", "functional_bins")}
    return None


def failures_annotated(g: GraphStore) -> Dict[str, List[Dict[str, Any]]]:
    """module -> recorded failures annotated to it by the design annotation (inferred link)."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for fid in g.of_kind("Failure"):
        xs = g.out(fid, "FAILURE_OCCURS_IN_EXECUTION")
        ex = _p(g, xs[0])["id"] if xs else None
        for mid in g.out(fid, "FAILURE_AFFECTS_MODULE"):
            out.setdefault(_p(g, mid)["name"], []).append({"failure": fid, "execution": ex})
    return out


def reliable(f: Optional[Dict[str, Any]]) -> bool:
    return bool(f) and f["outcome"] in H.VERDICT and f["dirty"] is False and f["trust"] in H.STRONG


def fingerprint(g: GraphStore) -> str:
    return digest(sorted(_p(g, x)["id"] for x in g.of_kind("Execution")))[:12]


def ids(xs: Iterable[str]) -> List[str]:
    return sorted(set(xs))
