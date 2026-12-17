"""Engineering explanations, keyed the way Forge keys its issues.

An explanation answers six questions about one execution: what failed, what
changed since the test last had a verdict, what could be related, which
hypotheses the graph supports and against what, which modules are affected,
and which tests to run next.  Every item says what kind of statement it is:

``recorded``    read from a sealed record or git, as stored in the graph
``derived``     computed from recorded facts by a fixed rule (a comparison,
                a hash match, a reachability walk over recorded edges)
``inferred``    rests on a design table or a name match (the instruction to
                module annotation, an ambiguous instantiation)
``hypothesis``  a candidate explanation with its tier; never a finding

and carries ``refs``: the execution ids, signatures, commits or edge kinds it
came from, so a reader can check it.  The document is generated from the
graph; it is not a verified finding, and says so.

Keys match Forge: the execution id is the Forge run id (``?run=``), each
failure's ``signature`` is Forge's ``ava-sig-<signature>`` label, and when the
caller passes the bug report, ``test_key`` is Forge's testKey.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .. import forge as F
from .. import queries as Q
from ..store import GraphStore
from . import history as H
from . import investigate as I
from . import recommend as RE

DISCLAIMER = ("Generated from the evidence graph. Recorded and derived items can be checked against the "
              "refs given; inferred items rest on a design table; hypotheses are candidates graded by "
              "evidence tier, not verified causes.")


def _item(text: str, kind: str, refs: Optional[List[Any]] = None, **extra: Any) -> Dict[str, Any]:
    assert kind in ("recorded", "derived", "inferred", "hypothesis")
    return {"text": text, "kind": kind, "refs": [r for r in (refs or []) if r], **extra}


def _previous_verdict(g: GraphStore, cur: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    seq = [f for f in H.executions_of(g, test=cur["test"]) if f["outcome"] in H.VERDICT]
    before = [f for f in seq if H._order(f) < H._order(cur)]
    return before[-1] if before else None


def explain_execution(g: GraphStore, execution_id: str, report: Optional[Dict[str, Any]] = None
                      ) -> Dict[str, Any]:
    F.check_run_id(execution_id)
    xid = g.find("Execution", id=execution_id)
    if not xid:
        raise Q.QueryError(f"no execution {execution_id} in the graph")
    cur = H.facts(g, xid)
    fids = sorted(cur["failures"], key=lambda f: g.nodes[f]["props"].get("index", 0))

    failed = [_item(f"execution {execution_id} of test {cur['test']} has outcome {cur['outcome']} "
                    f"(exit status {cur['exit_status']}); the Day 3 trust assessment is {cur['trust']}",
                    "recorded", [execution_id, cur["trust_rule"]])]
    for f in fids:
        p = g.nodes[f]["props"]
        failed.append(_item(f"{p.get('type')} on {p.get('field')} at step {p.get('step')}, instruction "
                            f"{p.get('mnemonic')} ({p.get('disasm') or 'no disassembly'})", "recorded",
                            [f"ava-sig-{p.get('signature')}"], signature=p.get("signature")))
    if cur["not_observed"]:
        failed.append(_item("the run did not observe: " + ", ".join(cur["not_observed"][:6]), "recorded",
                            [execution_id]))

    prev = _previous_verdict(g, cur)
    changed: List[Dict[str, Any]] = []
    changed_files: List[str] = []
    if prev is None:
        changed.append(_item("no earlier execution of this test has a verdict to compare with", "derived",
                             [cur["test"]]))
    else:
        d = H.differences(prev, cur)
        rp = {**H.repo_paths(g, prev["node"]), **H.repo_paths(g, xid)}
        changed_files = sorted({rp.get(k, k) for k in (d.get("sources") or {})})
        changed.append(_item(f"previous verdict: {prev['execution']} ({prev['outcome']}, commit "
                             f"{(prev['commit'] or '?')[:12]})", "recorded", [prev["execution"]]))
        if d:
            for k in sorted(d):
                v = d[k]
                if k == "sources":
                    v = changed_files
                changed.append(_item(f"{k} differs: {v}", "derived", [prev["execution"], execution_id]))
        else:
            changed.append(_item("nothing recorded differs from the previous run", "derived",
                                 [prev["execution"], execution_id]))
        if prev["outcome"] == "pass" and cur["outcome"] == "fail":
            c = H.classify_failure(g, prev, cur)
            changed.append(_item(f"classified as {c['cause']}: " + "; ".join(c["reasons"]), "derived",
                                 [prev["execution"], execution_id], cause=c["cause"]))

    related: List[Dict[str, Any]] = []
    hyps: List[Dict[str, Any]] = []
    conclusion = None
    mods: List[Dict[str, Any]] = []
    for f in fids[:1] if fids else []:
        inv = I.investigate(g, f)
        conclusion = inv["conclusion"]
        for lvl, r in inv["related_failures"].items():
            if r["failures"]:
                kind = "derived" if lvl in ("exact", "conditions") else "inferred"
                related.append(_item(f"{len(r['failures'])} other failure(s) share the {lvl} key "
                                     f"{r['shared']} (tests {', '.join(r['tests'][:4])})", kind,
                                     r["campaigns"], level=lvl))
        for s in inv["history"]["same_signature_in_this_test"]:
            related.append(_item(f"the same signature failed this test in {s['execution']}", "derived",
                                 [s["execution"], s["commit"]]))
        for fx in inv["history"]["fixes_of_this_signature"]:
            when = "later" if fx["after_this_failure"] else "earlier"
            related.append(_item(f"{when} fix: {fx['test']} failed in {fx['failed']} then passed in "
                                 f"{fx['then_passed']}; changed sources {fx['sources_changed'] or 'none'}, "
                                 f"other differences {fx['other_differences'] or 'none'}", "derived",
                                 [fx["failed"], fx["then_passed"]]))
        for h in inv["hypotheses"]:
            hyps.append(_item(h["suspected_cause"], "hypothesis",
                              [c["sha"] for c in h["commits"]] + h["modules"], id=h["id"], tier=h["tier"],
                              tier_rationale=h["tier_rationale"],
                              for_=[s.get("fact") for s in h["supporting_evidence"]],
                              against=[c["why"] + f" ({c['execution']})" for c in h["contradicting_evidence"]],
                              missing=h["missing_evidence"], next=h["recommended_investigation"]))
        for m in g.out(f, "FAILURE_AFFECTS_MODULE"):
            mods.append(_item(f"{g.nodes[m]['props']['name']} ({g.nodes[m]['props'].get('path')}) is "
                              f"annotated to the failing instruction", "inferred",
                              ["FAILURE_AFFECTS_MODULE"]))

    next_tests: List[Dict[str, Any]] = []
    if changed_files:
        try:
            rec = RE.recommend_tests(g, files=changed_files, repo=None)
        except Q.QueryError:
            rec = None
        if rec:
            for m in rec["modules"]["direct"]:
                mods.append(_item(f"{m['module']} is in a changed file ({m['file']})", "derived",
                                  ["COMMIT_MODIFIES_FILE", "FILE_CONTAINS_MODULE"]))
            for m in rec["modules"]["transitive"]:
                mods.append(_item(f"{m['module']} instantiates a changed module ("
                                  f"{' > '.join(m['instantiation_path'])})",
                                  "inferred" if m["strength"] == "inferred" else "derived",
                                  ["MODULE_DEPENDS_ON_MODULE"]))
            for r in rec["recommendations"]:
                next_tests.append(_item(f"{r['priority']}: {r['test']} ({r['why_selected']}); diagnostic value "
                                        f"{r['diagnostic_value']}", "derived" if r["priority"] == "mandatory"
                                        else "inferred", r["rules"], test=r["test"], priority=r["priority"],
                                        status=r["status"]))
    doc = {
        "schema": "ava-intel-explanation/1.0",
        "keys": {"run": execution_id, "signatures": [g.nodes[f]["props"].get("signature") for f in fids],
                 "test_key": F.test_key(report) if report else None, "test": cur["test"],
                 "commit": cur["commit"]},
        "what_failed": failed, "what_changed": changed, "what_could_be_related": related,
        "hypotheses": hyps, "conclusion": conclusion, "affected_modules": mods,
        "next_tests": next_tests,
        "not_run": "no test was executed to produce this explanation",
        "disclaimer": DISCLAIMER,
    }
    return doc


def explain_signature(g: GraphStore, signature: str) -> Dict[str, Any]:
    """The explanation for a Forge issue: its latest execution, plus the signature's history."""
    ctx = F.context_for_signature(g, signature)
    if not ctx.get("known"):
        return {"schema": "ava-intel-explanation/1.0", "keys": {"signature": signature}, "known": False,
                "missing": ctx["missing"], "disclaimer": DISCLAIMER}
    doc = explain_execution(g, ctx["confirmed"]["last_seen"]["execution"])
    doc["signature_history"] = _item(
        f"{ctx['confirmed']['failures']} failure(s) in {ctx['confirmed']['executions']} execution(s) of "
        f"{len(ctx['confirmed']['tests'])} test(s); first seen in {ctx['confirmed']['first_seen']['execution']}",
        "derived", [f"ava-sig-{signature}"])
    doc["keys"]["signature"] = signature
    return doc


def _ascii(s: Any) -> str:
    return str(s).encode("ascii", "replace").decode("ascii")


def render_markdown(doc: Dict[str, Any]) -> str:
    """Plain ASCII markdown, for a terminal, a PR comment or a Forge panel."""
    k = doc.get("keys", {})
    out = [f"# Explanation for run {k.get('run') or k.get('signature')}", "",
           f"_{doc['disclaimer']}_", ""]
    if doc.get("known") is False:
        return _ascii("\n".join(out + ["Not known: " + "; ".join(doc.get("missing", []))]) + "\n")
    out.append(f"Test `{k.get('test')}` at commit `{(k.get('commit') or '?')[:12]}`; signatures "
               + ", ".join(f"`{s}`" for s in k.get("signatures") or []) or "none")
    out.append("")
    titles = [("what_failed", "What failed"), ("what_changed", "What changed"),
              ("what_could_be_related", "What could be related"), ("affected_modules", "Affected modules"),
              ("next_tests", "Next tests (not run)")]
    for key, title in titles[:3]:
        out += [f"## {title}", ""] + [f"- [{i['kind']}] {i['text']}" for i in doc.get(key, [])] + [""]
    out += ["## Hypotheses", ""]
    c = doc.get("conclusion")
    if c:
        out += [f"Conclusion tier: **{c['tier']}**. {c['statement']}.", ""]
    for h in doc.get("hypotheses", []):
        out.append(f"- {h['id']} [{h['tier']}] {h['text']}")
        out.append(f"  - why this tier: {h['tier_rationale']}")
        for s in h["for_"][:4]:
            out.append(f"  - for: {s}")
        for s in h["against"][:4]:
            out.append(f"  - against: {s}")
        if h["missing"]:
            out.append(f"  - missing: {'; '.join(h['missing'][:3])}")
        out.append(f"  - next: {h['next']}")
    out.append("")
    for key, title in titles[3:]:
        out += [f"## {title}", ""] + [f"- [{i['kind']}] {i['text']}" for i in doc.get(key, [])] + [""]
    return _ascii("\n".join(out)) + "\n"
