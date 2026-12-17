"""Root-cause report for one failure, built only from what the graph holds.

The report has the twelve parts the Day 4 brief asks for.  Its candidate
causes are hypotheses of four kinds, each tied to the graph facts behind it:

* ``configuration``  the run's own configuration records why it should fail
                     (an injected fault).  Rests on a recorded edge.
* ``commit``         a commit between the last non-failing run of the same
                     test and this one changed something the run depended on
                     (criteria C1 to C3 of ``queries.investigate_regression``).
* ``environment``    the configuration, inputs or tool versions differ
                     between that baseline run and this one.
* ``module``         the design module the failing instruction executes in,
                     by the annotation.  Always inferred.

The four kinds answer two different questions, and each question gets its
own ranking and verdict:

* ``why_it_fails``     configuration and module hypotheses: why this run fails
* ``why_it_changed``   commit and environment hypotheses: why this test's
                       outcome differs from its last non-failing run

Ranking is ordinal and the rule is printed with the report:

1. a hypothesis whose support is all recorded or derived comes before one
   that rests on an inferred link
2. then fewer contradictions first
3. then more independent supporting facts first
4. then, for commits, the one closest to the failure first

Two hypotheses equal on all four share a rank.  No percentages are given:
the graph has no basis for one.

When no hypothesis is left without a contradiction, or the only ones rest on
inferred links, or the failing execution's own record is not trustworthy
enough to stand on, the report says the root cause cannot yet be established.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

from . import queries as Q
from . import schema as S
from .store import GraphStore

STRONG_ENOUGH = ("VERIFIED", "SUPPORTED", "FAILED")


def _same_setup(g: GraphStore, a: str, b: str) -> bool:
    return (g.out(a, "EXECUTION_USES_CONFIGURATION") == g.out(b, "EXECUTION_USES_CONFIGURATION")
            and Q._inputs(g, a) == Q._inputs(g, b))


def _sources(g: GraphStore, xid: str) -> Dict[str, str]:
    return {e["props"].get("path"): g.nodes[e["dst"]]["props"]["sha256"]
            for e in g.out_edges(xid, "EXECUTION_READS_EVIDENCE") if e["props"].get("role") == "source"}


def _history(g: GraphStore, fid: str, xf: str, budget: Q.Budget) -> Dict[str, Any]:
    p = g.nodes[fid]["props"]
    out: Dict[str, Any] = {}
    bugs = g.inn(fid, "BUG_ASSOCIATED_WITH_FAILURE")
    if bugs:
        same = [f for f in g.out(bugs[0], "BUG_ASSOCIATED_WITH_FAILURE") if f != fid]
        budget.tick(len(same))
        tests = sorted({g.nodes[t]["props"]["id"] for f in same
                        for t in g.out(Q.execution_of_failure(g, f)[0], "EXECUTION_RUNS_TEST")})
        out["same_signature"] = {"signature": p.get("signature"), "other_failures": len(same),
                                 "tests": tests[:20], "tests_total": len(tests),
                                 "strength": S.DERIVED}
    tests = g.out(xf, "EXECUTION_RUNS_TEST")
    if tests:
        runs = []
        for x in g.inn(tests[0], "EXECUTION_RUNS_TEST"):
            budget.tick()
            c, _, _ = Q.revision_of(g, x)
            runs.append({"execution": g.nodes[x]["props"]["id"],
                         "commit": g.nodes[c]["props"]["sha"][:12] if c else None,
                         "committed_at": g.nodes[c]["props"].get("committed_at") if c else None,
                         "outcome": g.nodes[x]["props"].get("outcome"),
                         "failures": len(Q.failures_of_execution(g, x)),
                         "this_one": x == xf})
        runs.sort(key=lambda r: (r["committed_at"] or "", r["execution"]))
        out["same_test"] = runs
    return out


def _commit_contradictions(g: GraphStore, cid: str, xf: str, sig: Optional[str],
                           budget: Q.Budget) -> List[Dict[str, Any]]:
    """Runs of the same test and setup that disagree with 'commit cid changed the outcome'."""
    out = []
    test = (g.out(xf, "EXECUTION_RUNS_TEST") or [None])[0]
    if not test:
        return out
    cf, _, _ = Q.revision_of(g, xf)
    for x in g.inn(test, "EXECUTION_RUNS_TEST"):
        if x == xf or not _same_setup(g, x, xf):
            continue
        cx, _, _ = Q.revision_of(g, x)
        if not cx:
            continue
        budget.tick()
        includes = cid in Q.ancestors(g, cx, budget)
        sigs = {g.nodes[f]["props"].get("signature") for f in Q.failures_of_execution(g, x)}
        outcome = g.nodes[x]["props"].get("outcome")
        if includes and outcome == "pass" and (cx == cf or _sources(g, x) == _sources(g, xf)):
            # a pass at the failure's own commit always speaks against it; a pass
            # at a later commit that read other source bytes may come from a
            # later change (a fix), so it counts only if the bytes are the same
            out.append({"execution": g.nodes[x]["props"]["id"], "commit": g.nodes[cx]["props"]["sha"][:12],
                        "why": "this run includes the commit and passed"})
        elif not includes and sig and sig in sigs:
            out.append({"execution": g.nodes[x]["props"]["id"], "commit": g.nodes[cx]["props"]["sha"][:12],
                        "why": "this run does not include the commit and already failed the same way"})
    return out


def _rank(hyps: List[Dict[str, Any]]) -> None:
    def key(h):
        return (1 if h["rests_on"] == S.INFERRED else 0, len(h["contradictions"]),
                -len(h["support"]), h.get("distance", 0))
    hyps.sort(key=key)
    rank, prev = 0, None
    for i, h in enumerate(hyps):
        k = key(h)
        if k != prev:
            rank, prev = i + 1, k
        h["rank"] = rank


def report(g: GraphStore, fid: str, baseline_outcomes: Sequence[str] = ("pass",),
           budget: Optional[Q.Budget] = None) -> Dict[str, Any]:
    Q._need(g, fid, "Failure")
    b = budget or Q.Budget()
    trace = Q.trace_failure_to_rtl(g, fid, b)
    reg = Q.investigate_regression(g, fid, baseline_outcomes, b)
    xf, _ = Q.execution_of_failure(g, fid)
    ex = trace["confirmed"]["execution"]
    sig = g.nodes[fid]["props"].get("signature")
    authority = Q.weakest_authority([ex["trust"]] + ([reg["baseline"]["trust"]]
                                                     if reg.get("status") == "compared" else []))
    hyps: List[Dict[str, Any]] = []

    # configuration: an injected fault the run's own configuration records
    org = Q.origin(ex)
    if org:
        cfg_e = next(iter(g.out_edges(xf, "EXECUTION_USES_CONFIGURATION")), None)
        hyps.append({"kind": "configuration", "explains": "why_it_fails", "statement": org, "rests_on": S.RECORDED,
                     "support": [{"fact": f"config.mutation = {ex['config'].get('mutation')}",
                                  "path": [Q.step(cfg_e)] if cfg_e else []}],
                     "contradictions": []})

    # commit and environment: only when a baseline run exists to compare with
    if reg.get("status") == "compared":
        for c in reg["candidate_causes"]:
            cid = c["commit"]["id"]
            support = [{"fact": k["criterion"], "detail": k.get("files") or k.get("modules"),
                        "strength": k["strength"]} for k in c["criteria"]]
            rests = S.weakest([k["strength"] for k in c["criteria"]]) if not any(
                k["strength"] != S.INFERRED for k in c["criteria"]) else S.DERIVED
            hyps.append({"kind": "commit", "explains": "why_it_changed", "commit": c["commit"],
                         "statement": f"commit {c['commit']['sha'][:12]} changed what the run "
                                      f"depended on between the baseline and the failure",
                         "rests_on": rests, "support": support,
                         "contradictions": _commit_contradictions(g, cid, xf, sig, b),
                         "distance": c["distance_from_failure"]})
        for env in reg["environment_changes"]:
            hyps.append({"kind": "environment", "explains": "why_it_changed", "statement": env, "rests_on": S.RECORDED,
                         "support": [{"fact": env}], "contradictions": []})

    # module: inferred from the annotation
    for m in trace["inferred"].get("affected_modules", []):
        other = [e["src"] for e in g.in_edges(m["id"], "FAILURE_AFFECTS_MODULE") if e["src"] != fid]
        b.tick(len(other))
        hyps.append({"kind": "module", "explains": "why_it_fails", "module": m["module"], "file": m["file"],
                     "statement": f"the failing instruction executes in {m['module']} "
                                  f"({m['file']}) by the design annotation",
                     "rests_on": S.INFERRED,
                     "support": [{"fact": "annotation link", "path": m["path"]},
                                 {"fact": f"{len(other)} other failure(s) are annotated to this module"}],
                     "contradictions": []})
    for q in ("why_it_fails", "why_it_changed"):
        _rank([h for h in hyps if h["explains"] == q])
    hyps.sort(key=lambda h: (h["explains"] != "why_it_fails", h["rank"]))

    missing = list(dict.fromkeys(trace["missing"] + reg.get("missing", [])))
    if reg.get("status") != "compared":
        missing.append("no baseline run to compare: commits cannot be narrowed")
    if not g.inn(xf, "EXECUTION_REPRODUCES_EXECUTION"):
        missing.append("the failing execution has not been reproduced")
    if ex.get("not_observed"):
        missing.append("the run did not observe: " + ", ".join(ex["not_observed"][:6]))

    contradictory = []
    if ex["trust"] == "CONTRADICTORY":
        contradictory.append({"fact": "the failing execution's own evidence contradicts itself",
                              "source": "Day 3 trust assessment"})
    for r in g.inn(xf, "EXECUTION_REPRODUCES_EXECUTION"):
        if g.nodes[r]["props"].get("outcome") != g.nodes[xf]["props"].get("outcome"):
            contradictory.append({"fact": f"reproduction {g.nodes[r]['props']['id']} has outcome "
                                          f"{g.nodes[r]['props'].get('outcome')}"})
    for h in hyps:
        for c in h["contradictions"]:
            contradictory.append({"fact": c["why"], "execution": c["execution"],
                                  "against": h.get("commit", {}).get("sha", "")[:12] or h["kind"]})

    auth_fail = Q.weakest_authority([ex["trust"]])
    verdicts = {
        "why_it_fails": _verdict([h for h in hyps if h["explains"] == "why_it_fails"], auth_fail),
        "why_it_changed": (_verdict([h for h in hyps if h["explains"] == "why_it_changed"], authority)
                           if reg.get("status") == "compared" else
                           {"established": False,
                            "why": "no earlier non-failing run of this test to compare with"}),
    }

    steps = _next_steps(trace, reg, hyps, missing)
    return {
        "report": "root_cause", "schema": "ava-graph-rootcause/1.0",
        "1_failure_summary": trace["failure"],
        "2_test_and_execution": ex,
        "3_source_revision": trace["confirmed"].get("revision"),
        "4_potentially_affected_modules": {
            "changed_in_head_commit": trace["confirmed"].get("modules_in_changed_files", []),
            "annotated": trace["inferred"].get("affected_modules", [])},
        "5_relevant_commits": ({"baseline": reg["baseline_commit"], "failing": reg["failing_commit"],
                                "commits_between": reg["commits_between"],
                                "that_changed_what_the_run_depended_on":
                                    [c["commit"] for c in reg["candidate_causes"]]}
                               if reg.get("status") == "compared" else
                               {"status": reg.get("status"), "why": reg.get("missing")}),
        "6_related_historical_failures": _history(g, fid, xf, b),
        "7_supporting_evidence": trace["confirmed"]["evidence"],
        "8_contradictory_evidence": contradictory,
        "9_missing_information": missing,
        "10_candidate_root_causes": hyps,
        "11_ranking_method": {
            "rule": ["support all recorded or derived before support that needs an inferred link",
                     "fewer contradictions first", "more supporting facts first",
                     "for commits, closer to the failure first"],
            "ties": "equal on every rule means equal rank",
            "no_percentages": "the graph holds no basis for a probability",
            "authority": {"why_it_fails": auth_fail, "why_it_changed": authority},
            "verdict": verdicts},
        "12_next_diagnostic_steps": steps,
        "visited": b.visited, "truncated": b.truncated,
    }


def _verdict(hyps: List[Dict[str, Any]], authority: str) -> Dict[str, Any]:
    clean = [h for h in hyps if not h["contradictions"] and h["rests_on"] != S.INFERRED]
    if authority not in STRONG_ENOUGH:
        return {"established": False,
                "why": f"the records this rests on are only {authority}: a cause cannot be "
                       f"established on them"}
    if not clean:
        return {"established": False,
                "why": ("no hypothesis is supported by recorded or derived facts without a "
                        "contradiction") if hyps else "the graph holds no hypothesis for this"}
    # closeness to the failure orders commits for reading, but it is not
    # evidence: hypotheses equal on everything else are not separated by it
    def ev(h):
        return (h["rests_on"] == S.INFERRED, len(h["contradictions"]), -len(h["support"]))
    top = [h for h in clean if ev(h) == ev(clean[0])]
    if len(top) > 1:
        return {"established": False, "leading": [h["statement"] for h in top],
                "why": f"{len(top)} hypotheses are equal on the evidence (closest listed first); "
                       f"the graph cannot separate them"}
    return {"established": True, "leading": [top[0]["statement"]],
            "why": "one hypothesis leads on recorded or derived facts, with no contradiction in the "
                   "graph; it is the best-supported explanation, not a proof"}


def _next_steps(trace, reg, hyps, missing) -> List[str]:
    out = []
    if reg.get("status") == "compared" and reg["commits_between"] > 1:
        n = reg["commits_between"]
        out.append(f"bisect the {n} commits between {reg['baseline_commit']['sha'][:12]} and "
                   f"{reg['failing_commit']['sha'][:12]} with the same test and configuration: "
                   f"at most {math.ceil(math.log2(n + 1))} runs")
    elif reg.get("status") == "no_baseline":
        out.append("run the same test and configuration at an earlier commit to get a baseline")
    if any(h["kind"] == "configuration" for h in hyps):
        out.append("run the same program without the injected fault to confirm the comparator "
                   "stays quiet on a clean trace")
    if any(h["kind"] == "module" for h in hyps):
        out.append("check the module link with a directed RTL test of that instruction; the link "
                   "is an annotation, not a trace through the RTL")
    if "the failing execution has not been reproduced" in missing:
        out.append("reproduce the execution from its record (ava_evidence repro) and compare outcomes")
    if any(m.startswith("the run did not observe") for m in missing):
        out.append("collect the fields the run did not observe so the comparison can complete")
    if any(h["kind"] == "commit" and h["contradictions"] for h in hyps):
        out.append("read the contradicting runs before acting on a commit hypothesis")
    return out
