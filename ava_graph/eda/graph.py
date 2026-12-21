"""External tool executions in the verification graph.

Day 14's campaign ingestion already adds the records (Execution, Test,
ToolVersion, Revision, Commit, Evidence) and the results.  This adds:

* the normalized lifecycle on each Execution (``lifecycle``, ``error_class``,
  ``eda_result``, ``adapter``), as derived properties
* ``RESULT_HAS_COUNTEREXAMPLE`` from a failing formal result to its cex.vcd
* two trace queries:
  ``trace_execution``  ToolVersion -> Execution -> Result -> Evidence -> Assessment
  ``trace_failure``    Result -> Execution -> Test -> Module -> Revision -> Commit

Every hop says how strong it is (recorded, derived or inferred), so a reader
can see which links the records state and which the analysis inferred.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .. import schema as S
from ..store import GraphStore


def annotate(g: GraphStore, executions: List[Dict[str, Any]], results: List[Dict[str, Any]]) -> Dict[str, int]:
    n_x = n_cex = 0
    for n in executions:
        if not n.get("execution_id"):
            continue
        x = g.find("Execution", id=n["execution_id"])
        if not x:
            continue
        g.upsert_node("Execution", {"id": n["execution_id"]}, {
            "lifecycle": n["lifecycle"], "error_class": n["error_class"], "eda_result": n["result"],
            "adapter": n.get("adapter"), "observed": n.get("observed")})
        n_x += 1
    for r in results:
        if r.get("kind") != "formal" or r.get("classification") != "FAIL":
            continue
        rid = g.find("Result", id=r["result_id"])
        cex = [a for a in r.get("raw") or [] if str(a.get("path", "")).endswith(".vcd") and a.get("sha256")]
        for a in cex:
            ev = g.find("Evidence", sha256=a["sha256"])
            if rid and ev:
                g.upsert_edge("RESULT_HAS_COUNTEREXAMPLE", rid, ev, strength=S.DERIVED,
                              provenance=[f"derived:ava_graph.eda.graph@{r['result_id']}"],
                              props={"path": a["path"]})
                n_cex += 1
    return {"executions": n_x, "counterexamples": n_cex}


def _hop(g: GraphStore, src: str, kind: str, direction: str = "out") -> List[Dict[str, Any]]:
    edges = g.out_edges(src, kind) if direction == "out" else g.in_edges(src, kind)
    out = []
    for e in edges:
        other = e["dst"] if direction == "out" else e["src"]
        out.append({"node": other, "edge": kind, "strength": e.get("strength"),
                    "props": (g.node(other) or {}).get("props", {})})
    return out


def _label(g: GraphStore, nid: str) -> Dict[str, Any]:
    n = g.node(nid) or {}
    return {"id": nid, "kind": n.get("kind"), "props": n.get("props", {})}


def trace_execution(g: GraphStore, execution_id: str) -> Optional[Dict[str, Any]]:
    """ToolVersion -> Execution -> Result -> Evidence -> Assessment for one execution."""
    x = g.find("Execution", id=execution_id)
    if not x:
        return None
    tools = _hop(g, x, "EXECUTION_USES_TOOL")
    results = _hop(g, x, "EXECUTION_HAS_RESULT")
    evidence = _hop(g, x, "EXECUTION_PRODUCES_EVIDENCE")
    assessments = []
    for ev in evidence:
        for a in _hop(g, ev["node"], "EVIDENCE_SUPPORTS_ASSESSMENT"):
            assessments.append({**a, "via": ev["props"].get("path")})
    for r in results:
        for a in _hop(g, r["node"], "RESULT_SUPPORTS_ASSESSMENT"):
            assessments.append({**a, "via": r["node"]})
    cex = [c for r in results for c in _hop(g, r["node"], "RESULT_HAS_COUNTEREXAMPLE")]
    return {"execution": _label(g, x), "tools": tools, "results": results, "evidence": evidence,
            "counterexamples": cex, "assessments": assessments}


def trace_failure(g: GraphStore, result_id: str) -> Optional[Dict[str, Any]]:
    """Result -> Execution -> Test, Module (inferred) -> Revision -> Commit for one result."""
    r = g.find("Result", id=result_id)
    if not r:
        return None
    xs = _hop(g, r, "EXECUTION_HAS_RESULT", "in")
    out = {"result": _label(g, r), "executions": [], "modules": _hop(g, r, "RESULT_AFFECTS_MODULE"),
           "counterexamples": _hop(g, r, "RESULT_HAS_COUNTEREXAMPLE")}
    for x in xs:
        revs = _hop(g, x["node"], "EXECUTION_AT_REVISION")
        commits = [c for rv in revs for c in _hop(g, rv["node"], "REVISION_OF_COMMIT")]
        out["executions"].append({**x, "tests": _hop(g, x["node"], "EXECUTION_RUNS_TEST"),
                                  "tools": _hop(g, x["node"], "EXECUTION_USES_TOOL"),
                                  "revisions": revs, "commits": commits})
    return out
