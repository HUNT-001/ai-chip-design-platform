"""Regression intelligence: compare executions of the same test over time.

The unit is a test's executions, each described by what its record holds:

* outcome and trust (Day 3 assessment)
* setup: commit and dirty state, configuration hash, seed, tool versions,
  input file hashes, and source file hashes (the bytes the run read)
* behaviour: the bug signatures it reported, its exit status, what it did
  not observe

Two executions have the **same setup** when every one of those setup facts is
equal.  A test whose executions at one setup have both passed and failed is
**intermittent** at that setup: the record holds no difference to blame.

A test's change between two campaigns gets one status:

    stable_pass, still_failing, behaviour_changed, new_failure, fixed,
    intermittent, added, removed, not_comparable

A ``new_failure`` gets one cause class, by the first rule that holds:

1. ``contradictory_evidence``   the failing record's trust is CONTRADICTORY,
                                or a reproduction of it has another outcome
2. ``insufficient_provenance``  either run's tree is dirty or unknown, either
                                has no commit, or a trust is too weak to stand on
3. ``intermittent``             the failing setup has also passed (rule 1 of
                                the intermittency test above)
4. ``source_change``            the source bytes the runs read differ and
                                nothing else recorded does: a regression candidate
5. ``environment_or_configuration``  configuration, seed, tools or inputs
                                differ and the sources do not
6. ``confounded``               sources and environment both differ
7. ``unexplained``              nothing the record holds differs

Only ``source_change`` is called a regression.  The commits it names are those
that changed a file the run read, between the baseline and the failure
(``queries.investigate_regression``, criteria C1 to C3).  A commit is never
named because it came before the failure.
"""
from __future__ import annotations

import copy
import hashlib
import json
import threading
import weakref
from contextlib import contextmanager
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .. import queries as Q
from ..store import GraphStore

STRONG = ("VERIFIED", "SUPPORTED", "FAILED")
VERDICT = ("pass", "fail")


def _p(g: GraphStore, nid: str) -> Dict[str, Any]:
    return g.nodes[nid]["props"]


def _one_id(g: GraphStore, xid: str, kind: str, prop: str) -> Optional[str]:
    ids = g.out(xid, kind)
    return _p(g, ids[0]).get(prop) if ids else None


def sources(g: GraphStore, xid: str) -> Dict[str, str]:
    """{path as recorded: sha256} for every source the record hashed, linked to git or not."""
    return {e["props"].get("path"): _p(g, e["dst"])["sha256"]
            for e in g.out_edges(xid, "EXECUTION_READS_EVIDENCE") if e["props"].get("role") == "source"}


def repo_paths(g: GraphStore, xid: str) -> Dict[str, str]:
    """{recorded source path: repo path} for sources tied to a git file (derived)."""
    out = {}
    for e in g.out_edges(xid, "EXECUTION_READS_EVIDENCE"):
        if e["props"].get("role") == "source":
            for f in g.out(e["dst"], "EVIDENCE_COPY_OF_FILE"):
                out[e["props"].get("path")] = _p(g, f)["path"]
    return out


# ── derived history, computed once per graph revision ─────────────────────────
#
# Day 9 memoised facts inside one request.  Day 11 (E9) showed that is not
# enough: every request still recomputed every execution's facts, the
# intermittency map and every regression event, so a warm recommend_tests took
# 639 ms at 8k executions and 3.3 s at 32k.  Since Day 12 these are kept per
# graph and dropped as soon as the graph changes.  The key is the store's
# revision (bumped by every write through its API) plus its node and edge
# counts; the store is the only writer of nodes and edges.  Cached values are
# copied on the way out, so a caller can't alter the next caller's answer.

_LOCK = threading.RLock()
_DERIVED: "weakref.WeakKeyDictionary[GraphStore, Tuple[Tuple[int, int, int], Dict[str, Any]]]" = \
    weakref.WeakKeyDictionary()


def _stamp(g: GraphStore) -> Tuple[int, int, int]:
    return (g.revision, len(g.nodes), len(g.edges))


def derived(g: GraphStore) -> Dict[str, Any]:
    """This graph's cache of derived history, emptied whenever the graph changed."""
    stamp = _stamp(g)
    with _LOCK:
        hit = _DERIVED.get(g)
        if hit is None or hit[0] != stamp:
            hit = (stamp, {"facts": {}})
            _DERIVED[g] = hit
        return hit[1]


def _clone(x: Any) -> Any:
    """A deep copy of JSON-like data (dicts, lists, tuples, sets, scalars).
    About three times faster than copy.deepcopy, which keeps a memo we don't need."""
    t = type(x)
    if t is dict:
        return {k: _clone(v) for k, v in x.items()}
    if t is list:
        return [_clone(v) for v in x]
    if t is tuple:
        return tuple(_clone(v) for v in x)
    if t is set:
        return {_clone(v) for v in x}
    if t in (str, int, float, bool) or x is None:
        return x
    return copy.deepcopy(x)


def invalidate(g: GraphStore) -> None:
    """Drop this graph's derived history.  Only needed after editing node or edge
    dicts in place, which bypasses the store's revision; nothing in the platform
    does that, and writes through GraphStore's API are seen without it."""
    with _LOCK:
        _DERIVED.pop(g, None)


def cached(g: GraphStore, name: str, compute):
    """``compute()`` once per graph revision; every caller gets its own copy."""
    d = derived(g)
    if name not in d:
        d[name] = compute()
    return _clone(d[name])


@contextmanager
def memoized(g: GraphStore):
    """Kept for callers written for Day 9's per-request memo.  Facts are now
    cached per graph revision everywhere, so the block adds nothing."""
    yield


def facts(g: GraphStore, xid: str) -> Dict[str, Any]:
    """What the graph holds about one execution, flattened for comparison."""
    cache = derived(g)["facts"]
    hit = cache.get(xid)
    if hit is None:
        hit = cache[xid] = _facts(g, xid)
    return dict(hit)    # a shallow copy, as Day 9's memo returned


def _facts(g: GraphStore, xid: str) -> Dict[str, Any]:
    p = _p(g, xid)
    cid, rid, _ = Q.revision_of(g, xid)
    rev = _p(g, rid) if rid else {}
    fails = sorted(Q.failures_of_execution(g, xid), key=lambda f: _p(g, f).get("index") or 0)
    reps = [{"execution": _p(g, r)["id"], "outcome": _p(g, r).get("outcome")}
            for r in g.inn(xid, "EXECUTION_REPRODUCES_EXECUTION")]
    return {
        "node": xid, "execution": p.get("id"), "outcome": p.get("outcome"),
        "trust": p.get("trust") or "UNKNOWN", "trust_rule": p.get("trust_rule"),
        "started_at": p.get("started_at"), "exit_status": p.get("exit_status"),
        "test": _one_id(g, xid, "EXECUTION_RUNS_TEST", "id"),
        "campaign": _one_id(g, xid, "EXECUTION_IN_CAMPAIGN", "id"),
        "commit": _p(g, cid)["sha"] if cid else None, "commit_node": cid,
        "dirty": rev.get("dirty"),
        "config": _one_id(g, xid, "EXECUTION_USES_CONFIGURATION", "sha256"),
        "seed": _one_id(g, xid, "EXECUTION_USES_SEED", "value"),
        "tools": Q._tools(g, xid), "inputs": Q._inputs(g, xid), "sources": sources(g, xid),
        "signatures": sorted({_p(g, f).get("signature") for f in fails}),
        "failures": fails, "not_observed": p.get("not_observed") or [],
        "reproductions": reps,
    }


def setup_key(f: Dict[str, Any]) -> str:
    """A digest of every setup fact; equal keys mean the record holds no difference."""
    doc = {k: f[k] for k in ("commit", "dirty", "config", "seed", "tools", "inputs", "sources")}
    return hashlib.sha256(json.dumps(doc, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def differences(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Which recorded setup facts differ between two executions, and how."""
    out: Dict[str, Any] = {}
    for k in ("config", "seed"):
        if a[k] != b[k]:
            out[k] = [a[k], b[k]]
    for k in ("tools", "inputs", "sources"):
        keys = sorted(set(a[k]) | set(b[k]), key=str)
        ch = {kk: [a[k].get(kk), b[k].get(kk)] for kk in keys if a[k].get(kk) != b[k].get(kk)}
        if ch:
            out[k] = ch
    if a["commit"] != b["commit"]:
        out["commit"] = [a["commit"], b["commit"]]
    if a["dirty"] != b["dirty"]:
        out["dirty"] = [a["dirty"], b["dirty"]]
    return out


def _order(f: Dict[str, Any]) -> Tuple[str, str]:
    return (f.get("started_at") or "", f["execution"] or "")


def executions_of(g: GraphStore, test: Optional[str] = None, campaign: Optional[str] = None
                  ) -> List[Dict[str, Any]]:
    """Facts of the executions of a test and/or campaign, oldest first."""
    d = derived(g)
    key = ("executions_of", test, campaign)
    hit = d.get(key)
    if hit is None:
        hit = d[key] = _executions_of(g, test, campaign)
    return [dict(f) for f in hit]


def _executions_of(g: GraphStore, test: Optional[str], campaign: Optional[str]) -> List[Dict[str, Any]]:
    if campaign is not None:
        cid = g.find("Campaign", id=campaign)
        if not cid:
            raise Q.QueryError(f"no campaign {campaign}")
        xs = g.inn(cid, "EXECUTION_IN_CAMPAIGN")
    elif test is not None:
        tid = g.find("Test", id=test)
        if not tid:
            raise Q.QueryError(f"no test {test}")
        xs = g.inn(tid, "EXECUTION_RUNS_TEST")
    else:
        xs = sorted(g.of_kind("Execution"))
    out = [facts(g, x) for x in xs if not _p(g, x).get("stub")]
    if test is not None:
        out = [f for f in out if f["test"] == test]
    return sorted(out, key=_order)


def intermittency(g: GraphStore, tests: Optional[Iterable[str]] = None) -> Dict[str, List[Dict[str, Any]]]:
    """test -> setups at which it has both passed and failed (recorded outcomes only)."""
    full = cached(g, "intermittency", lambda: _intermittency(g))
    if tests is None:
        return full
    keep = set(tests)
    return {t: v for t, v in full.items() if t in keep}


def _intermittency(g: GraphStore) -> Dict[str, List[Dict[str, Any]]]:
    by: Dict[Tuple[str, str], Dict[str, List[str]]] = {}
    for f in executions_of(g):
        if f["outcome"] not in VERDICT:
            continue
        by.setdefault((f["test"], setup_key(f)), {}).setdefault(f["outcome"], []).append(f["execution"])
    out: Dict[str, List[Dict[str, Any]]] = {}
    for (t, key), oc in sorted(by.items()):
        if len(oc) > 1:
            out.setdefault(t, []).append({"setup": key, "passed": sorted(oc["pass"]),
                                          "failed": sorted(oc["fail"]), "strength": "recorded"})
    return out


def classify_failure(g: GraphStore, base: Dict[str, Any], cur: Dict[str, Any],
                     flaky: Optional[Dict[str, List[Dict[str, Any]]]] = None) -> Dict[str, Any]:
    """Why ``cur`` (failing) differs from ``base`` (passing): one cause class, with its reasons."""
    flaky = intermittency(g, [cur["test"]]) if flaky is None else flaky
    diff = differences(base, cur)
    reasons: List[str] = []
    cls = None
    if cur["trust"] == "CONTRADICTORY" or any(r["outcome"] != cur["outcome"] for r in cur["reproductions"]):
        cls = "contradictory_evidence"
        reasons.append(f"the failing record's trust is {cur['trust']} ({cur['trust_rule']})"
                       if cur["trust"] == "CONTRADICTORY" else
                       "a reproduction of the failing execution has another outcome")
    elif (cur["dirty"] is not False or base["dirty"] is not False or not cur["commit"]
          or not base["commit"] or cur["trust"] not in STRONG or base["trust"] not in STRONG):
        cls = "insufficient_provenance"
        for side, f in (("failing", cur), ("baseline", base)):
            if not f["commit"]:
                reasons.append(f"the {side} run has no commit")
            elif f["dirty"] is not False:
                reasons.append(f"the {side} run's tree was dirty={f['dirty']}: its sources are "
                               f"not the commit's")
            if f["trust"] not in STRONG:
                reasons.append(f"the {side} run's trust is {f['trust']}")
    else:
        key = setup_key(cur)
        same = [s for s in flaky.get(cur["test"], []) if s["setup"] == key]
        if same:
            cls = "intermittent"
            reasons.append(f"at the failing run's exact setup the test also passed "
                           f"({', '.join(same[0]['passed'][:3])})")
        else:
            src = "sources" in diff
            env = sorted(k for k in ("config", "seed", "tools", "inputs") if k in diff)
            if src and not env:
                cls = "source_change"
                reasons.append("the source bytes the runs read differ: "
                               + ", ".join(sorted(diff["sources"])) + "; nothing else recorded differs")
            elif env and not src:
                cls = "environment_or_configuration"
                reasons.append("recorded " + ", ".join(env) + " differ; the source bytes read are identical")
            elif env and src:
                cls = "confounded"
                reasons.append("both the sources read and the recorded " + ", ".join(env) +
                               " differ: the change cannot be pinned on either")
            else:
                cls = "unexplained"
                reasons.append("nothing the records hold differs"
                               + (" except the commit, whose changes the run did not read"
                                  if "commit" in diff else ""))
    return {"cause": cls, "regression": cls == "source_change", "reasons": reasons,
            "differences": diff, "baseline": base["execution"], "failing": cur["execution"]}


def _rep(fs: List[Dict[str, Any]], outcome: str) -> Optional[Dict[str, Any]]:
    hits = [f for f in fs if f["outcome"] == outcome]
    return hits[-1] if hits else None


def compare_campaigns(g: GraphStore, base: str, new: str) -> Dict[str, Any]:
    """Every test of two campaigns, one status each, with the evidence behind it."""
    a, b = executions_of(g, campaign=base), executions_of(g, campaign=new)
    tests = sorted({f["test"] for f in a} | {f["test"] for f in b})
    flaky = intermittency(g, tests)
    rows = []
    for t in tests:
        fa, fb = [f for f in a if f["test"] == t], [f for f in b if f["test"] == t]
        rows.append(_compare_test(g, t, fa, fb, flaky))
    counts: Dict[str, int] = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"query": "compare_campaigns", "base": base, "new": new, "tests": rows,
            "counts": dict(sorted(counts.items())),
            "regressions": [r["test"] for r in rows if r.get("cause", {}).get("regression")],
            "intermittent_tests": sorted(flaky),
            "note": "a regression here is a candidate: a test went from pass to fail and the "
                    "only recorded difference is the source it read; the commits listed changed "
                    "that source, which makes them places to look, not proven causes"}


def compare_revisions(g: GraphStore, base_commit: str, new_commit: str,
                      campaign: Optional[str] = None) -> Dict[str, Any]:
    """Like ``compare_campaigns`` but groups executions by the commit they ran at
    (sha or prefix), optionally within one campaign.  This is how a single
    campaign run at several revisions is compared."""
    allx = executions_of(g, campaign=campaign)
    a = [f for f in allx if (f["commit"] or "").startswith(base_commit)]
    b = [f for f in allx if (f["commit"] or "").startswith(new_commit)]
    if not a or not b:
        raise Q.QueryError(f"no executions at {base_commit if not a else new_commit}"
                           + (f" in campaign {campaign}" if campaign else ""))
    tests = sorted({f["test"] for f in a} | {f["test"] for f in b})
    flaky = intermittency(g, tests)
    rows = [_compare_test(g, t, [f for f in a if f["test"] == t], [f for f in b if f["test"] == t], flaky)
            for t in tests]
    counts: Dict[str, int] = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"query": "compare_revisions", "base": a[0]["commit"][:12], "new": b[0]["commit"][:12],
            "campaign": campaign, "tests": rows, "counts": dict(sorted(counts.items())),
            "regressions": [r["test"] for r in rows if r.get("cause", {}).get("regression")],
            "behaviour_changed": [r["test"] for r in rows if r["status"] == "behaviour_changed"],
            "intermittent_tests": sorted(flaky)}


def compare_executions(g: GraphStore, base_execution: str, new_execution: str) -> Dict[str, Any]:
    xa, xb = g.find("Execution", id=base_execution), g.find("Execution", id=new_execution)
    if not xa or not xb:
        raise Q.QueryError("both executions must be in the graph")
    fa, fb = facts(g, xa), facts(g, xb)
    if fa["test"] != fb["test"]:
        raise Q.QueryError(f"the executions run different tests ({fa['test']}, {fb['test']})")
    row = _compare_test(g, fa["test"], [fa], [fb], intermittency(g, [fa["test"]]))
    return {"query": "compare_executions", **row}


def _brief(f: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not f:
        return None
    return {k: f[k] for k in ("execution", "outcome", "trust", "commit", "dirty", "signatures",
                              "tools", "config", "seed")} | {"commit": (f["commit"] or "")[:12] or None}


def _weak_passes(runs: List[Dict[str, Any]]) -> Optional[str]:
    """A caveat naming the passing runs whose own record is weak or dirty, or None."""
    weak = [f for f in runs if f["outcome"] == "pass"
            and (f["trust"] not in STRONG or f["dirty"] is not False)]
    if not weak:
        return None
    return ("the passing run's own evidence is weak ("
            + ", ".join(f"{f['execution']}: trust {f['trust']}, dirty={f['dirty']}" for f in weak)
            + "), so the pass may not reflect the commit's sources")


def _compare_test(g, t, fa, fb, flaky) -> Dict[str, Any]:
    oa = {f["outcome"] for f in fa}
    ob = {f["outcome"] for f in fb}
    row: Dict[str, Any] = {"test": t, "base": [_brief(f) for f in fa], "new": [_brief(f) for f in fb]}
    if not fa:
        row["status"] = "added"
        return row
    if not fb:
        row["status"] = "removed"
        return row
    mixed = [s for s in flaky.get(t, []) for f in fb if s["setup"] == setup_key(f)]
    mixed += [s for s in flaky.get(t, []) for f in fa if s["setup"] == setup_key(f)]
    if {"pass", "fail"} <= ob or {"pass", "fail"} <= oa or (mixed and "fail" in ob | oa):
        row["status"] = "intermittent"
        row["evidence"] = mixed[:3]
        row["why"] = "the test both passed and failed at one recorded setup"
        return row
    if not (oa <= set(VERDICT) and ob <= set(VERDICT)):
        row["status"] = "not_comparable"
        row["why"] = f"outcomes {sorted(oa)} -> {sorted(ob)} include a run with no verdict"
        row["differences"] = sorted(differences(fa[-1], fb[-1]))
        return row
    if oa == {"pass"} and ob == {"pass"}:
        row["status"] = "stable_pass"
        weak = _weak_passes(fa + fb)
        if weak:
            row["caveat"] = weak
    elif oa == {"fail"} and ob == {"pass"}:
        row["status"] = "fixed"
        prev = _rep(fa, "fail")
        caveats = []
        if prev["trust"] not in STRONG or prev["dirty"] is not False:
            caveats.append(f"the earlier failure's own evidence was weak (trust {prev['trust']}, "
                           f"dirty={prev['dirty']}), so it may not have been a defect")
        weak = _weak_passes(fb)
        if weak:
            caveats.append(weak)
        if caveats:
            row["caveat"] = "; ".join(caveats)
    elif oa == {"fail"} and ob == {"fail"}:
        sa, sb = set(_rep(fa, "fail")["signatures"]), set(_rep(fb, "fail")["signatures"])
        if sa == sb:
            row["status"] = "still_failing"
            row["repeated_signatures"] = sorted(sa)
        else:
            row["status"] = "behaviour_changed"
            row["signatures"] = {"gone": sorted(sa - sb), "new": sorted(sb - sa), "kept": sorted(sa & sb)}
            d = differences(_rep(fa, "fail"), _rep(fb, "fail"))
            row["differences"] = sorted(d)
            row["why"] = ("the failure signatures changed; recorded differences: "
                          + (", ".join(sorted(k for k in d if k != "commit")) or "none but the commit"))
    else:
        row["status"] = "new_failure"
        row["cause"] = classify_failure(g, _rep(fa, "pass"), _rep(fb, "fail"), flaky)
        if row["cause"]["regression"]:
            fid = _rep(fb, "fail")["failures"][0] if _rep(fb, "fail")["failures"] else None
            if fid:
                reg = Q.investigate_regression(g, fid)
                row["cause"]["commits_that_changed_what_it_read"] = [
                    {"sha": c["commit"]["sha"][:12], "subject": c["commit"].get("subject"),
                     "criteria": [k["criterion"][:2] for k in c["criteria"]]}
                    for c in reg.get("candidate_causes", [])]
    return row


def repeated_failures(g: GraphStore) -> List[Dict[str, Any]]:
    """Bug signatures seen in two or more campaigns, with where."""
    out = []
    for bid in sorted(g.of_kind("Bug")):
        camps: Dict[str, List[str]] = {}
        for f in g.out(bid, "BUG_ASSOCIATED_WITH_FAILURE"):
            x, _ = Q.execution_of_failure(g, f)
            c = _one_id(g, x, "EXECUTION_IN_CAMPAIGN", "id") or "(no campaign)"
            camps.setdefault(c, []).append(_one_id(g, x, "EXECUTION_RUNS_TEST", "id"))
        if len(camps) > 1:
            p = _p(g, bid)
            out.append({"signature": p["signature"], "type": p.get("type"), "mnemonic": p.get("mnemonic"),
                        "campaigns": {k: sorted(set(v)) for k, v in sorted(camps.items())},
                        "strength": "derived"})
    return sorted(out, key=lambda r: (-len(r["campaigns"]), r["signature"]))


def failures_by_revision(g: GraphStore) -> List[Dict[str, Any]]:
    """Per commit: executions, outcomes and signatures, with the dirty runs counted apart."""
    by: Dict[str, Dict[str, Any]] = {}
    for f in executions_of(g):
        k = f["commit"] or "(none)"
        r = by.setdefault(k, {"commit": k[:12], "executions": 0, "failed": 0, "dirty_runs": 0,
                              "signatures": set(), "tests_failed": set()})
        r["executions"] += 1
        r["dirty_runs"] += f["dirty"] is not False
        if f["outcome"] == "fail":
            r["failed"] += 1
            r["tests_failed"].add(f["test"])
            r["signatures"].update(f["signatures"])
    out = []
    for k, r in by.items():
        cid = g.find("Commit", sha=k)
        r.update(signatures=sorted(r["signatures"]), tests_failed=sorted(r["tests_failed"]),
                 subject=_p(g, cid).get("subject") if cid else None,
                 committed_at=_p(g, cid).get("committed_at") if cid else None)
        out.append(r)
    return sorted(out, key=lambda r: (r["committed_at"] or "", r["commit"]))


def timeline(g: GraphStore, test: str) -> List[Dict[str, Any]]:
    """One test's executions, oldest first, with the setup key that groups them."""
    return [{"execution": f["execution"], "campaign": f["campaign"], "outcome": f["outcome"],
             "trust": f["trust"], "commit": (f["commit"] or "")[:12], "dirty": f["dirty"],
             "tools": f["tools"], "setup": setup_key(f), "signatures": f["signatures"]}
            for f in executions_of(g, test=test)]


def regression_events(g: GraphStore) -> List[Dict[str, Any]]:
    """Every pass-to-fail step in each test's own history, classified.  Consecutive
    executions with a verdict are compared; a dirty or contradictory run is kept
    and classified as such, never dropped."""
    return cached(g, "regression_events", lambda: _regression_events(g))


def _regression_events(g: GraphStore) -> List[Dict[str, Any]]:
    flaky = intermittency(g)
    out = []
    tests = sorted({_p(g, t)["id"] for t in g.of_kind("Test")})
    for t in tests:
        seq = [f for f in executions_of(g, test=t) if f["outcome"] in VERDICT]
        last_pass = None
        for f in seq:
            if f["outcome"] == "pass":
                last_pass = f
            elif last_pass is not None:
                c = classify_failure(g, last_pass, f, flaky)
                rp = {**repo_paths(g, last_pass["node"]), **repo_paths(g, f["node"])}
                out.append({"test": t, "baseline": last_pass["execution"], "failing": f["execution"],
                            "failures": f["failures"], "cause": c["cause"],
                            "sources_changed": sorted((c["differences"].get("sources") or {})),
                            "repo_files_changed": sorted({rp.get(k, k) for k in
                                                          (c["differences"].get("sources") or {})}),
                            "reasons": c["reasons"]})
                last_pass = None
    return out
