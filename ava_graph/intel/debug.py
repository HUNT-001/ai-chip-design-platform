"""The Day 7 debugging workflow: one failure in, one traceable report out.

``debug_failure(g, failure_id)`` runs nine steps over the verification graph and
returns an ``ava-debug-report/1.0`` document.  Every step records which query it
ran, on which ids, and what it found, so each conclusion in the report can be
traced back to graph facts.

1. execution and evidence      the failing run and the evidence files it produced
2. provenance                  trust, commit, clean tree, what was and was not observed
3. RTL modules                 the source files the run read and the modules in them
4. revision changes            baseline vs failing run, and the commits between them
5. history                     the test's timeline, the same signature elsewhere, related failures
6. ranked hypotheses           ``investigate.investigate`` (tiers, paths)
7. support and contradiction   per hypothesis, including evidence set aside and why
8. diagnostic tests            the next experiment per hypothesis and ``recommend_tests``
9. report                      conclusion, tier, what is missing, and the audit trail

The tiers are those of ``investigate``: confirmed (an independent check passed:
a reproduction, and for an injected configuration fault a control run without
it), strongly_supported, weak, insufficient_evidence.  This module adds no new
grading of its own; it gathers and orders.  It reads only the graph.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional

from .. import queries as Q
from ..store import GraphStore
from . import history as H
from . import investigate as I
from . import recommend as R

SCHEMA = "ava-debug-report/1.0"
PROVENANCE_FIELDS = ("commit", "sources", "tools", "inputs", "config", "seed")


def _p(g: GraphStore, nid: str) -> Dict[str, Any]:
    return g.nodes[nid]["props"]


class _Trail:
    def __init__(self) -> None:
        self.steps: List[Dict[str, Any]] = []

    def run(self, n: int, name: str, query: str, args: Dict[str, Any], fn: Callable[[], Any],
            summary: Callable[[Any], Dict[str, Any]]) -> Any:
        t0 = time.perf_counter()
        out = fn()
        self.steps.append({"step": n, "name": name, "query": query, "args": args,
                           "found": summary(out), "ms": round((time.perf_counter() - t0) * 1000, 1)})
        return out


def _evidence(g: GraphStore, xf: str) -> List[Dict[str, Any]]:
    out = []
    for e in g.out(xf, "EXECUTION_PRODUCES_EVIDENCE"):
        p = _p(g, e)
        out.append({"node": e, "path": p.get("path") or p.get("id"), "sha256": p.get("sha256") or p.get("digest")})
    return out


def _provenance(cur: Dict[str, Any], brief: Dict[str, Any]) -> Dict[str, Any]:
    missing = [k for k in PROVENANCE_FIELDS if cur.get(k) in (None, {}, [])]
    problems = []
    if cur["trust"] not in I.STRONG:
        problems.append(f"trust {cur['trust']} ({cur['trust_rule']})")
    if cur["dirty"] is not False:
        problems.append(f"dirty={cur['dirty']}: the sources read are not the commit's")
    if brief.get("not_observed"):
        problems.append("not observed by the recorder: " + ", ".join(brief["not_observed"]))
    return {"trust": cur["trust"], "trust_rule": cur["trust_rule"], "commit": cur["commit"],
            "dirty": cur["dirty"], "missing_fields": missing, "not_observed": brief.get("not_observed") or [],
            "complete": not missing and not problems, "problems": problems,
            "note": "integrity here means the graph's recorded digests and trust rule; a SHA-256 is not a "
                    "signature and says nothing about who produced the record"}


def _file_nodes(g: GraphStore, xf: str) -> Dict[str, str]:
    """{repo path: SourceFile node} for the sources the run read that are tied to git."""
    out = {}
    for e in g.out_edges(xf, "EXECUTION_READS_EVIDENCE"):
        if e["props"].get("role") == "source":
            for f in g.out(e["dst"], "EVIDENCE_COPY_OF_FILE"):
                out[_p(g, f)["path"]] = f
    return out


def _modules(g: GraphStore, xf: str) -> Dict[str, Any]:
    files, mods = [], {}
    for path, node in sorted(_file_nodes(g, xf).items()):
        ms = g.out(node, "FILE_CONTAINS_MODULE")
        files.append({"path": path, "modules": sorted(_p(g, m).get("name") for m in ms)})
        mods.update({m: _p(g, m).get("name") for m in ms})
    deps = {name: sorted(_p(g, d).get("name") for d in g.out(m, "MODULE_DEPENDS_ON_MODULE"))
            for m, name in mods.items()}
    return {"files": files, "modules": sorted(mods.values()), "depends_on": deps}


def changed_files(g: GraphStore, cur: Dict[str, Any], baseline: Optional[str]) -> List[str]:
    """Repo paths the failing run read whose bytes differ from the baseline run's (derived)."""
    if not baseline:
        return []
    base = next((f for f in H.executions_of(g, test=cur["test"]) if f["execution"] == baseline), None)
    if not base:
        return []
    d = H.differences(base, cur).get("sources") or {}
    rp = {**H.repo_paths(g, base["node"]), **H.repo_paths(g, cur["node"])}
    return sorted({rp.get(k, k) for k in d})


def debug_failure(g: GraphStore, fid: str, budget: Optional[Q.Budget] = None) -> Dict[str, Any]:
    Q._need(g, fid, "Failure")
    tr = _Trail()
    xf, _ = Q.execution_of_failure(g, fid)

    cur = tr.run(1, "execution and evidence", "history.facts + EXECUTION_PRODUCES_EVIDENCE", {"failure": fid},
                 lambda: H.facts(g, xf), lambda f: {"execution": f["execution"], "test": f["test"],
                                                    "outcome": f["outcome"]})
    evidence = _evidence(g, xf)
    brief = Q.execution_brief(g, xf)
    prov = tr.run(2, "provenance", "provenance check", {"execution": cur["execution"]},
                  lambda: _provenance(cur, brief), lambda p: {"complete": p["complete"], "problems": p["problems"]})
    mods = tr.run(3, "RTL modules", "history.repo_paths + FILE_CONTAINS_MODULE + MODULE_DEPENDS_ON_MODULE",
                  {"execution": cur["execution"]}, lambda: _modules(g, xf),
                  lambda m: {"files": len(m["files"]), "modules": m["modules"]})
    inv = I.investigate(g, fid, budget)
    comp = inv["comparison"]
    changes = tr.run(4, "revision changes", "investigate_regression + classify_failure + history.differences",
                     {"failure": fid}, lambda: {
                         "comparison": comp,
                         "changed_files_read": changed_files(g, cur, comp.get("baseline")),
                         "candidate_commits": [{"sha": c["sha"], "subject": c.get("subject")}
                                               for h in inv["hypotheses"] if h["kind"] == "commit"
                                               for c in h["commits"]]},
                     lambda c: {"baseline": c["comparison"].get("baseline"),
                                "class": c["comparison"].get("class"),
                                "changed_files_read": c["changed_files_read"],
                                "commits": [x["sha"] for x in c["candidate_commits"]]})
    hist = tr.run(5, "history", "investigate.history + clusters.related_failures", {"failure": fid},
                  lambda: {"history": inv["history"], "related": inv["related_failures"]},
                  lambda h: {"timeline_runs": len(h["history"]["test_timeline"]),
                             "same_signature": len(h["history"]["same_signature_in_this_test"]),
                             "fixes_seen": len(h["history"]["fixes_of_this_signature"])})
    hyps = tr.run(6, "ranked hypotheses", "investigate.investigate", {"failure": fid},
                  lambda: inv["hypotheses"], lambda hs: {"hypotheses": [(h["id"], h["kind"], h["tier"]) for h in hs]})
    tr.run(7, "support and contradiction", "investigate.investigate (evidence lists)", {"failure": fid},
           lambda: None, lambda _: {h["id"]: {"support": len(h["supporting_evidence"]),
                                              "contradicting": len(h["contradicting_evidence"]),
                                              "set_aside": len(h.get("set_aside_evidence", []))} for h in hyps})
    files = changes["changed_files_read"]
    rec = tr.run(8, "diagnostic tests", "recommend.recommend_tests", {"files": files},
                 lambda: R.recommend_tests(g, files=files) if files else None,
                 lambda r: {"recommended": [x["test"] for x in r["recommendations"]] if r else [],
                            "why_none": None if r else "no changed file to select tests from"})
    con = inv["conclusion"]
    leader = next((h for h in hyps if h["id"] == con["hypothesis"]), None)
    report = {
        "schema": SCHEMA, "failure": fid, "execution": cur["execution"], "test": cur["test"],
        "campaign": cur["campaign"], "commit": inv["commit"],
        "conclusion": {**con, "tier_rationale": leader["tier_rationale"] if leader else None,
                       "missing_evidence": leader["missing_evidence"] if leader else
                       sorted({m for h in hyps for m in h["missing_evidence"]})},
        "steps": {
            "1_execution_and_evidence": {"execution": cur["execution"], "outcome": cur["outcome"],
                                         "signatures": cur["signatures"], "evidence": evidence,
                                         "reproductions": cur.get("reproductions")},
            "2_provenance": prov,
            "3_rtl_modules": mods,
            "4_revision_changes": changes,
            "5_history": hist,
            "6_hypotheses": [{k: h[k] for k in ("id", "kind", "tier", "tier_rationale", "suspected_cause",
                                                "rests_on", "commits", "modules")} for h in hyps],
            "7_evidence": [{"id": h["id"], "supporting": h["supporting_evidence"],
                            "contradicting": h["contradicting_evidence"],
                            "set_aside": h.get("set_aside_evidence", []),
                            "relationships_traversed": h["relationships_traversed"]} for h in hyps],
            "8_diagnostic_tests": {"per_hypothesis": {h["id"]: h["recommended_investigation"] for h in hyps},
                                   "regression_tests": [{"test": x["test"], "priority": x["priority"],
                                                         "why": x.get("why") or x.get("reasons")}
                                                        for x in (rec or {}).get("recommendations", [])],
                                   "executed": False,
                                   "note": "recommendations only; none of these tests was run by this report"},
        },
        "audit_trail": tr.steps,
        "is_verified_fact": False,
        "note": "every item cites graph ids; a tier grades the recorded evidence, it is not a probability",
    }
    return report


def render_markdown(r: Dict[str, Any]) -> str:
    c = r["conclusion"]
    s = r["steps"]
    out = [f"# Investigation of failure `{r['failure']}`", "",
           f"- test `{r['test']}`, execution `{r['execution']}`, commit `{r['commit']}`",
           f"- conclusion: **{c['tier']}**, {c['statement']}",
           f"- why this tier: {c.get('tier_rationale') or 'no decisive hypothesis'}", ""]
    p = s["2_provenance"]
    out += ["## Provenance", f"trust {p['trust']} ({p['trust_rule']}), dirty={p['dirty']}, "
            f"complete={p['complete']}" + (f"; problems: {'; '.join(p['problems'])}" if p["problems"] else ""), ""]
    out += ["## Hypotheses", "", "| id | kind | tier | why |", "|---|---|---|---|"]
    for h in s["6_hypotheses"]:
        out.append(f"| {h['id']} | {h['kind']} | {h['tier']} | {h['tier_rationale'][:160]} |")
    out += ["", "## Diagnostic next steps (not executed)"]
    for k, v in s["8_diagnostic_tests"]["per_hypothesis"].items():
        out.append(f"- {k}: {v}")
    if s["8_diagnostic_tests"]["regression_tests"]:
        out.append("- regression tests to run: " + ", ".join(
            f"{t['test']} ({t['priority']})" for t in s["8_diagnostic_tests"]["regression_tests"]))
    out += ["", "## Audit trail", "", "| step | query | found |", "|---|---|---|"]
    for t in r["audit_trail"]:
        out.append(f"| {t['step']} {t['name']} | {t['query']} | {str(t['found'])[:140]} |")
    return "\n".join(out) + "\n"
