"""Day 15 planning in the verification graph: what each test verifies, what a plan decided, what it reused.

    export_model(g, model, repo_url, catalog_path)       objectives, tests, modules and their links
    export_plan(g, plan, impact, report, repo_url)        the plan's decisions, changed modules, campaigns
    plan_trace(g, plan_id)                                every selection and exclusion with its rules

Strength follows the source: a catalog statement is ``recorded`` (in the catalog
file), a link read from an execution record is ``derived``, a historical
association or an instantiation rule is ``inferred``.  The basis is kept on the
edge, so a reader never confuses a declared link with a measured one.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .. import schema as SC
from ..store import GraphStore

STRENGTH = {"declared": SC.RECORDED, "measured_coverage": SC.RECORDED, "recorded_execution": SC.DERIVED,
            "historical_failure": SC.INFERRED, "inferred": SC.INFERRED}


def _module(g: GraphStore, repo: str, path: Optional[str], name: str) -> str:
    nid, _ = g.upsert_node("Module", {"repo": repo, "path": path or "?", "name": name})
    return nid


def export_model(g: GraphStore, model: Dict[str, Any], repo_url: str, catalog_path: str) -> Dict[str, int]:
    prov = [f"file:{catalog_path}"]
    mfile = model["index"]["module_file"]
    n = 0
    pol, _ = g.upsert_node("VerificationPolicy", {"id": f"{model['design']['name']}:{catalog_path}"})
    objs = {}
    for oid, o in model["objectives"].items():
        objs[oid], _ = g.upsert_node("VerificationObjective", {"id": oid},
                                     {"category": o["category"], "criticality": o.get("criticality", "normal"),
                                      "claim": o["claim"]})
    tests = {}
    for tid, t in model["tests"].items():
        tests[tid], _ = g.upsert_node("Test", {"id": tid}, {"kind": t.get("kind"), "tags": t.get("tags") or []})
    for r in model["relations"]:
        st = STRENGTH.get(r["basis"], SC.RECORDED)
        p = prov if r["basis"] in ("declared", "measured_coverage") else \
            [f"derived:ava_graph.planning.knowledge@{r['basis']}"]
        props = {k: v for k, v in r.items() if k not in ("type", "src", "dst") and v is not None}
        t = r["type"]
        if t == "TEST_VERIFIES_OBJECTIVE" and r["src"] in tests and r["dst"] in objs:
            g.upsert_edge(t, tests[r["src"]], objs[r["dst"]], strength=st, provenance=p, props=props)
        elif t == "TEST_EXERCISES_MODULE" and r["src"] in tests:
            g.upsert_edge(t, tests[r["src"]], _module(g, repo_url, mfile.get(r["dst"]), r["dst"]),
                          strength=st, provenance=p, props=props)
        elif t == "TEST_DEPENDS_ON_TEST" and r["dst"] in tests:
            g.upsert_edge(t, tests[r["src"]], tests[r["dst"]], strength=st, provenance=p, props=props)
        elif t == "TEST_REQUIRES_TOOL":
            tool, _ = g.upsert_node("Tool", {"name": r["dst"]})
            g.upsert_edge(t, tests[r["src"]], tool, strength=st, provenance=p, props=props)
        elif t == "TEST_COVERS_PROPERTY":
            prop, _ = g.upsert_node("Property", {"id": r["dst"]})
            g.upsert_edge(t, tests[r["src"]], prop, strength=st, provenance=p, props=props)
        elif t == "OBJECTIVE_CONCERNS_MODULE" and r["src"] in objs:
            g.upsert_edge(t, objs[r["src"]], _module(g, repo_url, mfile.get(r["dst"]), r["dst"]),
                          strength=st, provenance=p, props=props)
        elif t == "OBJECTIVE_REQUIRED_BY_POLICY" and r["src"] in objs:
            g.upsert_edge(t, objs[r["src"]], pol, strength=st, provenance=p, props=props)
        elif t == "MODULE_DEPENDS_ON_MODULE":
            g.upsert_edge(t, _module(g, repo_url, mfile.get(r["src"]), r["src"]),
                          _module(g, repo_url, mfile.get(r["dst"]), r["dst"]), strength=SC.RECORDED,
                          provenance=[f"derived:ava_graph.planning.rtl@{catalog_path}"],
                          props={"rule": r.get("rule"), "ambiguous": r.get("ambiguous")})
        else:
            continue
        n += 1
    return {"edges": n, "tests": len(tests), "objectives": len(objs)}


def export_plan(g: GraphStore, plan: Dict[str, Any], impact: Dict[str, Any], repo_url: str,
                report: Optional[Dict[str, Any]] = None, target_commit: Optional[str] = None) -> Dict[str, int]:
    pid, _ = g.upsert_node("VerificationPlan", {"id": plan["plan_id"]},
                           {"status": plan["status"], "base": plan["base"], "target": plan["target"],
                            "selected": len(plan["selected"]), "mandatory": len(plan["mandatory"])})
    prov = [f"derived:ava_graph.planning.select@{plan['plan_id']}"]
    n = 0
    mfile = {m["module"]: m.get("file") for m in impact["modules"]["direct"]}
    if target_commit:
        c, _ = g.upsert_node("Commit", {"sha": target_commit})
        g.upsert_edge("PLAN_TARGETS_COMMIT", pid, c, strength=SC.RECORDED,
                      provenance=[f"git:{target_commit}"])
        for m, f in mfile.items():
            g.upsert_edge("COMMIT_MODIFIES_MODULE", c, _module(g, repo_url, f, m), strength=SC.DERIVED,
                          provenance=[f"derived:ava_graph.planning.revdiff@{target_commit}"])
            n += 1
    for d in plan["decisions"]:
        t, _ = g.upsert_node("Test", {"id": d["test"]})
        kind = "PLAN_EXCLUDES_TEST" if d["decision"] == "excluded" else "PLAN_SELECTS_TEST"
        g.upsert_edge(kind, pid, t, strength=SC.DERIVED, provenance=prov,
                      props={"decision": d["decision"], "rules": d["rules"], "mandatory": d["mandatory"]})
        n += 1
    for r in (report or {}).get("rounds") or []:
        if r.get("campaign_id"):
            cn, _ = g.upsert_node("Campaign", {"id": r["campaign_id"]})
            g.upsert_edge("PLAN_RAN_CAMPAIGN", pid, cn, strength=SC.RECORDED,
                          provenance=[f"report:{plan['plan_id']}/round{r['round']}"])
            n += 1
    for tid, s in ((report or {}).get("settled") or {}).items():
        if not s.get("reused"):
            continue
        for eid in s.get("executions") or []:
            x = g.find("Execution", id=eid)
            if x:
                g.upsert_edge("PLAN_REUSES_EXECUTION", pid, x, strength=SC.DERIVED, provenance=prov,
                              props={"test": tid, "key": s.get("key")})
                n += 1
    return {"edges": n}


def plan_trace(g: GraphStore, plan_id: str) -> Dict[str, Any]:
    pid = g.find("VerificationPlan", id=plan_id)
    if not pid:
        return {"plan": plan_id, "found": False}
    rows: List[Dict[str, Any]] = []
    for kind in ("PLAN_SELECTS_TEST", "PLAN_EXCLUDES_TEST"):
        for e in g.out_edges(pid, kind):
            tp = g.node(e["dst"])["props"]
            objs = [g.node(x)["props"]["id"] for x in g.out(e["dst"], "TEST_VERIFIES_OBJECTIVE")]
            mods = [{"module": g.node(m["dst"])["props"]["name"], "basis": (m.get("props") or {}).get("basis"),
                     "strength": m.get("strength")} for m in g.out_edges(e["dst"], "TEST_EXERCISES_MODULE")]
            rows.append({"test": tp["id"], "edge": kind, **(e.get("props") or {}), "objectives": sorted(objs),
                         "modules": sorted(mods, key=lambda x: x["module"])})
    return {"plan": plan_id, "found": True, "props": g.node(pid)["props"],
            "tests": sorted(rows, key=lambda r: (r["edge"], r["test"])),
            "campaigns": [g.node(x)["props"]["id"] for x in g.out(pid, "PLAN_RAN_CAMPAIGN")],
            "reused_executions": [g.node(x)["props"]["id"] for x in g.out(pid, "PLAN_REUSES_EXECUTION")]}
