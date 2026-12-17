"""Consistency and safety audit of a verification graph.

Each check returns findings with a severity:

* ``error``    the graph is wrong (a broken reference, an id that does not
               match its key, an edge stronger than its kind allows, an index
               out of step with the edges)
* ``warning``  the graph is consistent but something deserves a look (a
               cycle in module instantiation, a stale assessment, a hub node
               that makes traversals expensive)
* ``info``     counts

``audit(g)`` runs them all and never changes the graph.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import schema as S
from .store import GraphStore, GraphError, clean_props

ACYCLIC = ("COMMIT_CHILD_OF", "MODULE_DEPENDS_ON_MODULE", "EXECUTION_REPRODUCES_EXECUTION",
           "EXECUTION_CITES_EXECUTION")
HUB_LIMIT = 5000


def _f(sev: str, check: str, msg: str, **kw) -> Dict[str, Any]:
    return {"severity": sev, "check": check, "message": msg, **kw}


def check_ids(g: GraphStore) -> List[Dict[str, Any]]:
    out = []
    for nid, n in g.nodes.items():
        nk = S.NODE_KINDS.get(n["kind"])
        if nk is None:
            out.append(_f("error", "ids", f"{nid}: unknown kind {n['kind']}"))
            continue
        key = {k: n["props"].get(k) for k in nk.key}
        if S.node_id(n["kind"], key) != nid:
            out.append(_f("error", "ids", f"{nid} does not match its key {key}"))
    for eid, e in g.edges.items():
        if S.edge_id(e["kind"], e["src"], e["dst"]) != eid:
            out.append(_f("error", "ids", f"edge {eid} does not match its ends"))
    return out


def check_edges(g: GraphStore) -> List[Dict[str, Any]]:
    out = []
    for eid, e in g.edges.items():
        for end in ("src", "dst"):
            if e[end] not in g.nodes:
                out.append(_f("error", "references", f"edge {eid} {end} {e[end]} does not exist"))
        try:
            S.check_edge(e["kind"], e["src"], e["dst"], e["strength"], e["provenance"])
        except S.SchemaError as exc:
            out.append(_f("error", "edge_rules", f"edge {eid}: {exc}"))
    return out


def check_index(g: GraphStore) -> List[Dict[str, Any]]:
    out = []
    seen = set()
    for idx, end in ((g._out, "src"), (g._in, "dst")):
        for nid, kinds in idx.items():
            for kind, eids in kinds.items():
                for eid in eids:
                    e = g.edges.get(eid)
                    if e is None or e[end] != nid or e["kind"] != kind:
                        out.append(_f("error", "index", f"index entry {nid}/{kind}/{eid} is stale"))
                    seen.add((end, eid))
    for eid in g.edges:
        if ("src", eid) not in seen or ("dst", eid) not in seen:
            out.append(_f("error", "index", f"edge {eid} is missing from the adjacency index"))
    return out


def check_props(g: GraphStore) -> List[Dict[str, Any]]:
    out = []
    for nid, n in g.nodes.items():
        try:
            clean_props(n["props"], nid)
        except GraphError as exc:
            out.append(_f("error", "properties", str(exc)))
        for k, v in n["props"].items():
            if isinstance(v, str) and any(ord(ch) < 32 and ch not in "\t\n\r" for ch in v):
                out.append(_f("warning", "properties", f"{nid}.{k} holds control characters"))
    return out


def find_cycles(g: GraphStore, kind: str, limit: int = 20) -> List[List[str]]:
    """Cycles along one edge kind (iterative DFS, colours)."""
    colour: Dict[str, int] = {}
    cycles: List[List[str]] = []
    for start in sorted({e["src"] for e in g.edges.values() if e["kind"] == kind}):
        if colour.get(start):
            continue
        stack = [(start, iter(g.out(start, kind)))]
        path = [start]
        colour[start] = 1
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                colour[node] = 2
                stack.pop()
                path.pop()
                continue
            c = colour.get(nxt, 0)
            if c == 1:
                cycles.append(path[path.index(nxt):] + [nxt])
                if len(cycles) >= limit:
                    return cycles
            elif c == 0:
                colour[nxt] = 1
                stack.append((nxt, iter(g.out(nxt, kind))))
                path.append(nxt)
    return cycles


def check_cycles(g: GraphStore) -> List[Dict[str, Any]]:
    out = []
    for kind in ACYCLIC:
        cyc = find_cycles(g, kind)
        if cyc:
            sev = "error" if kind == "COMMIT_CHILD_OF" else "warning"
            out.append(_f(sev, "cycles", f"{len(cyc)} cycle(s) along {kind}",
                          sample=[[g.nodes[n]["props"].get("name") or n for n in c] for c in cyc[:3]]))
    return out


def check_trust(g: GraphStore) -> List[Dict[str, Any]]:
    """An execution's trust must be its own assessment's, for its current digest."""
    out = []
    for x in g.of_kind("Execution"):
        p = g.nodes[x]["props"]
        if "record_digest" not in p:            # a stub named by another record
            continue
        asm = [e["src"] for e in g.in_edges(x, "ASSESSMENT_OF_EXECUTION")]
        cur = [a for a in asm if g.nodes[a]["props"].get("record_digest") == p["record_digest"]]
        if not cur:
            out.append(_f("error", "trust", f"execution {p['id']} has no assessment for its digest"))
            continue
        if g.nodes[cur[0]]["props"].get("overall") != p.get("trust"):
            out.append(_f("error", "trust", f"execution {p['id']}: trust {p.get('trust')} is not "
                                            f"its assessment's {g.nodes[cur[0]]['props'].get('overall')}"))
        if len(asm) > len(cur):
            out.append(_f("warning", "stale", f"execution {p['id']} has an assessment of an older digest"))
    return out


def check_stale(g: GraphStore, record_roots: Optional[List[Path]] = None) -> List[Dict[str, Any]]:
    """Records on disk whose digest no longer matches the graph's copy."""
    out = []
    if not record_roots:
        return out
    from .ingest.records import find_records
    checked = absent = 0
    for root in record_roots:
        for path in find_records(Path(root)):
            checked += 1
            try:
                rec = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                out.append(_f("warning", "stale", f"{path}: unreadable"))
                continue
            x = g.find("Execution", id=rec.get("execution_id")) \
                if isinstance(rec, dict) and isinstance(rec.get("execution_id"), str) else None
            if not x or "record_digest" not in g.nodes[x]["props"]:
                absent += 1
            elif g.nodes[x]["props"]["record_digest"] != rec.get("record_digest"):
                out.append(_f("warning", "stale", f"{path}: digest differs from the graph's copy"))
    out.append(_f("info", "stale", f"{checked} record(s) on disk checked; {absent} not in the graph",
                  checked=checked, not_in_graph=absent))
    return out


def check_hubs(g: GraphStore) -> List[Dict[str, Any]]:
    out = []
    deg: Counter = Counter()
    for idx in (g._out, g._in):
        for nid, kinds in idx.items():
            for kind, eids in kinds.items():
                deg[(nid, kind)] += len(eids)
    for (nid, kind), n in deg.most_common(5):
        if n > HUB_LIMIT:
            out.append(_f("warning", "expensive_traversal",
                          f"{g.nodes.get(nid, {}).get('kind')} {nid} has {n} {kind} edges"))
    return out


def audit(g: GraphStore, record_roots: Optional[List[Path]] = None) -> Dict[str, Any]:
    findings: List[Dict[str, Any]] = []
    for fn in (check_ids, check_edges, check_index, check_props, check_cycles, check_trust, check_hubs):
        findings += fn(g)
    findings += check_stale(g, record_roots)
    sev = Counter(f["severity"] for f in findings)
    strengths = Counter(e["strength"] for e in g.edges.values())
    shown = [f for f in findings if f["severity"] != "info"][:200] + \
        [f for f in findings if f["severity"] == "info"][:20]
    return {"ok": sev["error"] == 0, "errors": sev["error"], "warnings": sev["warning"],
            "findings": shown, "findings_total": len(findings),
            "info": {"nodes": len(g.nodes), "edges": len(g.edges), "edge_strengths": dict(strengths),
                     "revision": g.revision}}
