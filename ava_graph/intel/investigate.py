"""Evidence-backed investigation of one failure.

This wraps the Day 4 root-cause report (``ava_graph.rootcause.report``) and adds
what that report does not hold: hypothesis ids, an evidence tier per hypothesis,
the graph relationships each hypothesis was reached through, the evidence it is
missing, the next investigation that would settle it, and the history of the
test and of the failure's signature (repeats, related failures, earlier fixes).

Tiers, strongest first.  They grade the evidence, not a probability:

``confirmed``
    The failing run and its baseline are both on strong records (trust VERIFIED,
    SUPPORTED or FAILED, clean trees), the comparison isolates one class of
    recorded difference, this hypothesis names that difference, and nothing in
    the graph contradicts it.  For a commit: the source bytes differ, nothing
    else recorded differs, and this is the only commit between the two runs that
    changed what the test read.  For the environment: config, seed, tools or
    inputs differ and the source bytes read are identical.  In every case the
    failing run must also have been reproduced with the same outcome.  For an
    injected fault the configuration naming it is the expected answer, not a
    verification: a passing control run without the fault (same commit,
    sources, tools and seed) and a reproduction are both required.  Without the
    reproduction, or the control, the hypothesis is at most
    ``strongly_supported``.  ``confirmed`` means the records leave no other
    recorded candidate; it is not proof of mechanism.
``strongly_supported``
    Rests on recorded or derived facts, has no contradiction, and is the only
    such hypothesis for its question, but the comparison did not isolate it
    (for example the environment changed too).
``weak``
    Needs an inferred link (the design annotation), is contradicted, or ties
    with another hypothesis; also any hypothesis that only says the outcome
    varies (intermittency), because it names no cause.  A commit or
    environment hypothesis is also capped here when the passing baseline it
    is compared against is not strong and clean (``baseline_gate``).
``insufficient_evidence``
    The failing record is not strong (contradictory, dirty tree, unknown
    commit, weak trust).  Hypotheses are still listed, all at this tier, so the
    reader sees what would be examined once the record is fixed.

A commit is never ranked as a cause because it came before the failure: it
must have changed a file the test read (criterion C1/C2), or RTL of a module the
failure is annotated to (C3, inferred, so at most ``weak``).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .. import queries as Q
from .. import rootcause as RC
from .. import schema as S
from ..store import GraphStore
from . import clusters as CL
from . import history as H

TIERS = ("confirmed", "strongly_supported", "weak", "insufficient_evidence")
STRONG = H.STRONG


def _p(g: GraphStore, nid: str) -> Dict[str, Any]:
    return g.nodes[nid]["props"]


def _step(g: GraphStore, src: str, kind: str, dst: str) -> Dict[str, str]:
    return {"from": _label(g, src), "edge": kind, "to": _label(g, dst)}


def _label(g: GraphStore, nid: str) -> str:
    n = g.nodes[nid]
    p = n["props"]
    name = p.get("id") or p.get("sha", "")[:12] or p.get("path") or p.get("name") or p.get("signature") or nid
    return f"{n['kind']}:{name}"


def _revision_path(g: GraphStore, fid: str, xf: str) -> List[Dict[str, str]]:
    path = [_step(g, fid, "FAILURE_OCCURS_IN_EXECUTION", xf)]
    for t in g.out(xf, "EXECUTION_RUNS_TEST"):
        path.append(_step(g, xf, "EXECUTION_RUNS_TEST", t))
    for r in g.out(xf, "EXECUTION_AT_REVISION"):
        path.append(_step(g, xf, "EXECUTION_AT_REVISION", r))
        for c in g.out(r, "REVISION_OF_COMMIT"):
            path.append(_step(g, r, "REVISION_OF_COMMIT", c))
    return path


def _file_paths(g: GraphStore, xf: str, cid: str, files: List[str]) -> List[Dict[str, str]]:
    """Execution -> evidence it read -> git file <- commit that modified it."""
    out = []
    want = set(files)
    for e in g.out_edges(xf, "EXECUTION_READS_EVIDENCE"):
        for f in g.out(e["dst"], "EVIDENCE_COPY_OF_FILE"):
            if _p(g, f).get("path") in want and f in g.out(cid, "COMMIT_MODIFIES_FILE"):
                out += [_step(g, xf, "EXECUTION_READS_EVIDENCE", e["dst"]),
                        _step(g, e["dst"], "EVIDENCE_COPY_OF_FILE", f),
                        _step(g, cid, "COMMIT_MODIFIES_FILE", f)]
    return out


def _module_path(g: GraphStore, fid: str, module: str) -> List[Dict[str, str]]:
    out = []
    for m in g.out(fid, "FAILURE_AFFECTS_MODULE"):
        if _p(g, m)["name"] == module:
            out.append(_step(g, fid, "FAILURE_AFFECTS_MODULE", m))
            for f in g.inn(m, "FILE_CONTAINS_MODULE"):
                out.append(_step(g, f, "FILE_CONTAINS_MODULE", m))
    return out


def _env_of(f: Dict[str, Any]) -> tuple:
    return (f["config"], f["seed"], tuple(sorted((f["tools"] or {}).items())),
            tuple(sorted((f["inputs"] or {}).items())))


def _signature_history(g: GraphStore, cur: Dict[str, Any], sig: Optional[str]) -> Dict[str, Any]:
    """Earlier and later runs of the same test, the same signature elsewhere, and
    fail-to-pass steps (fixes) for this signature."""
    runs = H.executions_of(g, test=cur["test"])
    same_sig_runs = [f for f in runs if sig and sig in f["signatures"] and f["execution"] != cur["execution"]]
    fixes = []
    for t in sorted({_p(g, x)["id"] for x in g.of_kind("Test")}):
        seq = [f for f in H.executions_of(g, test=t) if f["outcome"] in H.VERDICT]
        for a, b in zip(seq, seq[1:]):
            if sig and sig in a["signatures"] and b["outcome"] == "pass":
                d = H.differences(a, b)
                rp = {**H.repo_paths(g, a["node"]), **H.repo_paths(g, b["node"])}
                fixes.append({"test": t, "failed": a["execution"], "then_passed": b["execution"],
                              "commit": (b["commit"] or "")[:12],
                              "sources_changed": sorted({rp.get(k, k) for k in (d.get("sources") or {})}),
                              "after_this_failure": H._order(a) >= H._order(cur),
                              "other_differences": sorted(k for k in d if k not in ("sources", "commit"))})
    return {"test_timeline": H.timeline(g, cur["test"]),
            "same_signature_in_this_test": [{"execution": f["execution"], "campaign": f["campaign"],
                                             "commit": (f["commit"] or "")[:12]} for f in same_sig_runs],
            "fixes_of_this_signature": fixes}


def _separated(runs: List[Dict[str, Any]], eid: str, cur: Dict[str, Any]) -> bool:
    """True when run ``eid`` and the failing run belong to different failure episodes:
    a strong, clean pass of the test lies between them in time, with the same
    configuration, seed, tools and inputs as either of them.  The current failure's
    episode starts after the last such pass, so a run before it (or after the next one)
    neither supports nor contradicts a cause for this failure."""
    ids = [f["execution"] for f in runs]
    if eid not in ids or cur["execution"] not in ids:
        return False
    i, j = sorted((ids.index(eid), ids.index(cur["execution"])))
    envs = {_env_of(runs[ids.index(eid)]), _env_of(cur)}
    return any(f["outcome"] == "pass" and f["trust"] in STRONG and f["dirty"] is False
               and _env_of(f) in envs for f in runs[i + 1:j])


def _history_contradictions(g: GraphStore, h: Dict[str, Any], cur: Dict[str, Any],
                            base: Optional[Dict[str, Any]], sig: Optional[str],
                            cls: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    runs = H.executions_of(g, test=cur["test"])
    if h["kind"] == "commit":
        cid = h["commit"]["id"]
        for f in runs:
            if f["execution"] == cur["execution"] or not sig or sig not in f["signatures"] or not f["commit_node"]:
                continue
            if _separated(runs, f["execution"], cur):
                continue
            if cid not in Q.ancestors(g, f["commit_node"], Q.Budget()) and f["commit_node"] != cid:
                out.append({"execution": f["execution"], "commit": (f["commit"] or "")[:12],
                            "why": "the same failure occurs at a commit that does not include this one "
                                   "(in another setup)"})
    if h["kind"] == "environment" and base:
        for f in runs:
            if (f["execution"] != cur["execution"] and sig and sig in f["signatures"]
                    and _env_of(f) == _env_of(base) and not _separated(runs, f["execution"], cur)):
                out.append({"execution": f["execution"], "commit": (f["commit"] or "")[:12],
                            "why": "the same failure already occurred with the baseline's configuration, "
                                   "seed, tools and inputs, so the environment change is not needed to "
                                   "explain it"})
    if h["kind"] in ("commit", "environment") and cls and cls["cause"] == "intermittent":
        out.append({"execution": cur["execution"], "commit": (cur["commit"] or "")[:12],
                    "why": cls["reasons"][0]})
    # keep the report's own contradictions too, without repeating an execution
    seen = {(c["execution"], c["why"]) for c in h.get("contradictions", [])}
    return [c for c in out if (c["execution"], c["why"]) not in seen]


def _control_runs(g: GraphStore, cur: Dict[str, Any]) -> List[str]:
    """Passing runs of the same test, strong and clean, at the failing run's commit, sources,
    tools, inputs and seed, whose configuration records no injected fault: a control that
    shows the fault, not something else, separates pass from fail."""
    out = []
    for f in H.executions_of(g, test=cur["test"]):
        if f["execution"] == cur["execution"] or f["outcome"] != "pass":
            continue
        if f["trust"] not in STRONG or f["dirty"] is not False:
            continue
        if any(f[k] != cur[k] for k in ("commit", "sources", "tools", "seed")):
            continue
        if Q.origin(Q.execution_brief(g, f["node"])) is None:
            out.append(f["execution"])
    return out


def _reproduced(cur: Dict[str, Any]) -> bool:
    reps = cur.get("reproductions") or []
    return bool(reps) and all(r["outcome"] == cur["outcome"] for r in reps)


_NOT_REPRODUCED = "the failing run has not been reproduced, so the isolation rests on one run"


def _tier(h: Dict[str, Any], gate: Optional[str], cls: Optional[Dict[str, Any]],
          n_commit: int, clean_unique: bool, reproduced: bool = False,
          controls: Optional[List[str]] = None) -> tuple:
    if gate:
        return "insufficient_evidence", gate
    if h["kind"] == "intermittency":
        return "weak", ("the outcome varies at an identical recorded setup; this names no cause, only "
                        "that something the record does not capture influences the run")
    if h["contradictions"]:
        return "weak", f"{len(h['contradictions'])} contradicting fact(s) in the graph"
    if h["rests_on"] == S.INFERRED:
        return "weak", "rests on the design annotation (an inferred link), not on a recorded dependency"
    c = cls["cause"] if cls else None
    if h["kind"] == "configuration":
        # the configuration naming the fault is the expected answer, not a verification of it
        if controls and reproduced:
            return "confirmed", ("a control run without the injected fault passed at the same commit, "
                                 f"sources, tools and seed ({', '.join(controls[:3])}), and the failing "
                                 "run was reproduced")
        missing = [m for m, ok in (("no control run without the fault passed at the same setup", controls),
                                   (_NOT_REPRODUCED, reproduced)) if not ok]
        return "strongly_supported", ("the run's configuration records an injected fault, but that "
                                      "record is the expected answer, not a verification: "
                                      + "; ".join(missing))
    if h["kind"] == "commit" and c == "source_change" and n_commit == 1:
        why = ("only the source bytes differ between the baseline and the failing run, "
               "and this is the only intervening commit that changed what the test read")
        return ("confirmed", why + ", and the failing run was reproduced") if reproduced else \
            ("strongly_supported", why + "; but " + _NOT_REPRODUCED)
    if h["kind"] == "environment" and c == "environment_or_configuration":
        why = ("only the recorded environment differs between the baseline and the "
               "failing run; the source bytes read are identical")
        return ("confirmed", why + ", and the failing run was reproduced") if reproduced else \
            ("strongly_supported", why + "; but " + _NOT_REPRODUCED)
    if clean_unique:
        return "strongly_supported", (
            "recorded or derived support, no contradiction, and no rival without a contradiction; "
            f"not isolated by the comparison (it found: {c or 'no comparison'})")
    return "weak", "another hypothesis has equal standing"


_NEXT = {
    "commit": "re-run the failing setup at the commit's parent and at the commit, with nothing else changed "
              "(a two-point bisect); if the parent passes and the commit fails, revert only this commit's "
              "change to the file(s) named and re-run",
    "environment": "re-run the failing commit with the baseline's tools and inputs, and the baseline commit "
                   "with the failing run's tools and inputs, to isolate the environment factor",
    "configuration": "re-run with the configured fault removed; the failure should disappear",
    "module": "run the module's own directed tests and compare against the reference model at the failing "
              "instruction; the annotation is a design table, not a traced dependency",
    "intermittency": "re-run the identical setup several times and record every input the simulator reads "
                     "(including files outside the declared inputs) until the varying influence is found",
}


def investigate(g: GraphStore, fid: str, budget: Optional[Q.Budget] = None) -> Dict[str, Any]:
    """The Day 4 root-cause report, extended with ids, tiers, paths, history and next steps."""
    b = budget or Q.Budget()
    rc = RC.report(g, fid, budget=b)
    xf, _ = Q.execution_of_failure(g, fid)
    cur = H.facts(g, xf)
    sig = _p(g, fid).get("signature")
    reg_base = None
    rel = rc["5_relevant_commits"]
    if isinstance(rel, dict) and rel.get("baseline"):
        reg_base = rel["baseline"]
    base = None
    reg = Q.investigate_regression(g, fid, budget=Q.Budget())
    if reg.get("status") == "compared":
        base = H.facts(g, reg["baseline"]["id"])
    flaky = H.intermittency(g, [cur["test"]])
    cls = H.classify_failure(g, base, cur, flaky) if base else None

    gate = None
    if cur["trust"] not in STRONG:
        gate = f"the failing record's trust is {cur['trust']} ({cur['trust_rule']})"
    elif cur["dirty"] is not False:
        gate = f"the failing run's tree was dirty={cur['dirty']}: its sources are not the commit's"
    elif not cur["commit"]:
        gate = "the failing run records no commit"
    # the comparison a commit or environment hypothesis rests on is only as good as its baseline
    baseline_gate = None
    if base and (base["trust"] not in STRONG or base["dirty"] is not False or not base["commit"]):
        baseline_gate = (f"the baseline {base['execution']} is not strong and clean (trust {base['trust']}, "
                         f"dirty={base['dirty']}), so the comparison cannot isolate a cause")

    hyps: List[Dict[str, Any]] = []
    env_merged = None
    for h in rc["10_candidate_root_causes"]:
        if h["kind"] == "environment":
            if env_merged is None:
                env_merged = {**h, "statement": "the recorded environment changed between the baseline and "
                                                "the failing run", "support": []}
                hyps.append(env_merged)
            env_merged["support"].append({"fact": h["statement"]})
        else:
            hyps.append(dict(h))
    if cls and cls["cause"] == "intermittent":
        same = [s for s in flaky.get(cur["test"], []) if s["setup"] == H.setup_key(cur)]
        hyps.append({"kind": "intermittency", "explains": "why_it_changed", "rests_on": S.DERIVED,
                     "statement": "the outcome varies at this exact recorded setup",
                     "support": [{"fact": "passed at the same setup", "executions": same[0]["passed"]},
                                 {"fact": "failed at the same setup", "executions": same[0]["failed"]}],
                     "contradictions": []})

    runs = H.executions_of(g, test=cur["test"])
    for h in hyps:
        # a contradiction from a separate, already-ended failure episode is set aside, visibly
        own = list(h.get("contradictions", []))
        h["set_aside"] = [dict(c, reason="separate failure episode: a pass at the same setup lies between "
                                         "it and this failure") for c in own
                          if _separated(runs, c["execution"], cur)]
        kept = [c for c in own if not _separated(runs, c["execution"], cur)]
        h["contradictions"] = kept + _history_contradictions(g, h, cur, base, sig, cls)

    n_commit = sum(1 for h in hyps if h["kind"] == "commit")
    reproduced = _reproduced(cur)
    controls = _control_runs(g, cur) if any(h["kind"] == "configuration" for h in hyps) else []
    out_h = []
    for i, h in enumerate(sorted(hyps, key=lambda h: (h["explains"] != "why_it_fails", h.get("rank", 99))), 1):
        rivals = [o for o in hyps if o is not h and o["explains"] == h["explains"]
                  and not o["contradictions"] and o["rests_on"] != S.INFERRED and o["kind"] != "intermittency"]
        clean_unique = not rivals
        tier, why = _tier(h, gate, cls, n_commit, clean_unique, reproduced, controls)
        if baseline_gate and h["kind"] in ("commit", "environment") and \
                TIERS.index(tier) < TIERS.index("weak"):
            tier, why = "weak", baseline_gate
        path = _revision_path(g, fid, xf)
        commits, modules = [], []
        if h["kind"] == "commit":
            files = sorted({f for s in h["support"] for f in (s.get("detail") or []) if "/" in str(f)})
            path += _file_paths(g, xf, h["commit"]["id"], files)
            commits = [{"sha": h["commit"]["sha"][:12], "subject": h["commit"].get("subject")}]
            modules = sorted({m for s in h["support"] for m in (s.get("detail") or []) if "/" not in str(m)})
        if h["kind"] == "module":
            path += _module_path(g, fid, h["module"])
            modules = [h["module"]]
        missing = []
        if not g.inn(xf, "EXECUTION_REPRODUCES_EXECUTION"):
            missing.append("the failing execution has not been reproduced")
        if h["kind"] == "commit":
            missing.append("no run isolates this commit alone (parent vs commit, same setup)")
        if h["kind"] == "environment":
            missing.append("no run of the failing commit with the baseline's environment")
        if h["kind"] == "module":
            missing.append("no traced dependency from the failing instruction to this module's logic")
        if gate:
            missing.append(gate)
        if baseline_gate and h["kind"] in ("commit", "environment"):
            missing.append(baseline_gate)
        out_h.append({"id": f"H{i}", "kind": h["kind"], "question": h["explains"],
                      "suspected_cause": h["statement"], "tier": tier, "tier_rationale": why,
                      "rests_on": h["rests_on"],
                      "supporting_evidence": h["support"], "contradicting_evidence": h["contradictions"],
                      "set_aside_evidence": h.get("set_aside", []),
                      "relationships_traversed": path, "commits": commits, "modules": modules,
                      "missing_evidence": missing, "recommended_investigation": _NEXT[h["kind"]]})

    best = min(out_h, key=lambda h: TIERS.index(h["tier"]), default=None)
    tier = best["tier"] if best else "insufficient_evidence"
    leaders = [h for h in out_h if best and h["tier"] == tier]
    decisive = tier in ("confirmed", "strongly_supported") and len(leaders) == 1
    conclusion = {
        "tier": tier,
        "hypothesis": leaders[0]["id"] if decisive else None,
        "kind": leaders[0]["kind"] if decisive else None,
        "commit": (leaders[0]["commits"][0]["sha"] if decisive and leaders[0]["commits"] else None),
        "statement": (leaders[0]["suspected_cause"] if decisive else
                      "no hypothesis is strong enough to name a cause" if out_h else
                      "the graph holds no hypothesis for this failure"),
        "is_verified_fact": False,
        "note": "a tier grades the evidence in the graph; it is not a probability and not a proof",
    }
    return {
        "query": "investigate_failure", "schema": "ava-intel-investigation/1.0",
        "failure": rc["1_failure_summary"], "execution": cur["execution"], "test": cur["test"],
        "campaign": cur["campaign"], "commit": (cur["commit"] or "")[:12] or None,
        "trust": cur["trust"], "gate": gate, "baseline_gate": baseline_gate,
        "comparison": ({"baseline": base["execution"], "baseline_commit": (base["commit"] or "")[:12],
                        "class": cls["cause"], "reasons": cls["reasons"],
                        "differences": sorted(cls["differences"])} if cls else
                       {"status": reg.get("status"), "why": reg.get("missing")}),
        "conclusion": conclusion, "hypotheses": out_h,
        "history": _signature_history(g, cur, sig),
        "related_failures": CL.related_failures(g, fid),
        "missing_information": rc["9_missing_information"],
        "day4_report": {"verdict": rc["11_ranking_method"]["verdict"],
                        "next_steps": rc["12_next_diagnostic_steps"]},
        "baseline_from_day4": reg_base,
        "visited": b.visited, "truncated": b.truncated,
    }
