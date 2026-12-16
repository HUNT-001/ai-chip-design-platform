"""Multi-hop questions over the verification graph.

Every answer keeps three things apart:

* ``confirmed``  facts read along recorded or derived edges (each with the
                 path that supports it)
* ``inferred``   facts that rest on at least one inferred edge (an
                 annotation, an ambiguous module name)
* ``missing``    what the graph would need to say more, named, never guessed

and carries ``authority``: the weakest trust assessment among the executions
the answer rests on.  A graph answer never has more authority than its
weakest source record.  Correlation is reported as correlation: a commit that
touched a file is "changed before the failure", not "caused the failure".

Every traversal runs under a ``Budget`` (nodes visited, depth, results), so
no question can walk the whole graph by accident.
"""
from __future__ import annotations

import json
from collections import deque
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from . import schema as S
from .store import GraphStore

# How far an execution's reported outcome is backed, strongest first.  FAILED
# is an observed failure in an intact record; for a claim that a failure
# happened it is as strong as SUPPORTED is for a pass.
AUTHORITY = ("VERIFIED", "SUPPORTED", "FAILED", "INCOMPLETE", "UNVERIFIED",
             "CONTRADICTORY", "INVALID", "UNKNOWN")
_AUTH_RANK = {"VERIFIED": 0, "SUPPORTED": 1, "FAILED": 1, "INCOMPLETE": 3, "UNVERIFIED": 4,
              "CONTRADICTORY": 5, "INVALID": 6, "UNKNOWN": 7}


class QueryError(ValueError):
    """The question cannot be asked as given (unknown subject, bad argument)."""


class QueryLimit(RuntimeError):
    """The question would visit more of the graph than its budget allows."""


class Budget:
    def __init__(self, max_nodes: int = 20000, max_depth: int = 8, max_results: int = 200):
        self.max_nodes, self.max_depth, self.max_results = max_nodes, max_depth, max_results
        self.visited = 0
        self.truncated: List[str] = []

    def tick(self, n: int = 1) -> None:
        self.visited += n
        if self.visited > self.max_nodes:
            raise QueryLimit(f"visited more than {self.max_nodes} nodes")

    def cap(self, items: List[Any], what: str) -> List[Any]:
        if len(items) > self.max_results:
            self.truncated.append(f"{what}: {len(items)} found, first {self.max_results} shown")
            return items[:self.max_results]
        return items


def weakest_authority(labels: Iterable[Optional[str]]) -> str:
    out = "VERIFIED"
    seen = False
    for lab in labels:
        seen = True
        lab = lab or "UNKNOWN"
        if _AUTH_RANK.get(lab, 7) > _AUTH_RANK[out]:
            out = lab
    return out if seen else "UNKNOWN"


def step(e: Dict[str, Any]) -> Dict[str, Any]:
    return {"edge": e["kind"], "from": e["src"], "to": e["dst"], "strength": e["strength"],
            "provenance": e["provenance"][:3]}


def path_strength(steps: Sequence[Dict[str, Any]]) -> str:
    return S.weakest(s["strength"] for s in steps)


def _p(g: GraphStore, nid: str) -> Dict[str, Any]:
    return g.nodes[nid]["props"]


def _one(g: GraphStore, nid: str, kind: str, inbound: bool = False) -> Optional[Dict[str, Any]]:
    es = list(g.in_edges(nid, kind) if inbound else g.out_edges(nid, kind))
    return es[0] if len(es) == 1 else None


def _need(g: GraphStore, nid: str, kind: str) -> None:
    if nid not in g.nodes or g.nodes[nid]["kind"] != kind:
        raise QueryError(f"no {kind} {nid!r} in the graph")


# ── small lookups ───────────────────────────────────────────────────────
def failure_brief(g: GraphStore, fid: str) -> Dict[str, Any]:
    p = _p(g, fid)
    return {"id": fid, **{k: p.get(k) for k in ("type", "field", "mnemonic", "signature", "step",
                                                 "pc", "disasm", "rtl_value", "iss_value",
                                                 "description")}}


def execution_brief(g: GraphStore, xid: str) -> Dict[str, Any]:
    p = _p(g, xid)
    tests = g.out(xid, "EXECUTION_RUNS_TEST")
    cfgs = g.out(xid, "EXECUTION_USES_CONFIGURATION")
    camp = g.out(xid, "EXECUTION_IN_CAMPAIGN")
    return {"id": xid, "execution_id": p.get("id"), "outcome": p.get("outcome"),
            "trust": p.get("trust") or "UNKNOWN", "activity": p.get("activity"),
            "started_at": p.get("started_at"),
            "test": _p(g, tests[0])["id"] if tests else None,
            "campaign": _p(g, camp[0])["id"] if camp else None,
            "config": json.loads(_p(g, cfgs[0]).get("config") or "{}") if cfgs else None,
            "not_observed": p.get("not_observed") or []}


def revision_of(g: GraphStore, xid: str) -> Tuple[Optional[str], Optional[str], List[Dict[str, Any]]]:
    """(commit node id, revision node id, steps) for an execution."""
    e1 = _one(g, xid, "EXECUTION_AT_REVISION")
    if not e1:
        return None, None, []
    e2 = _one(g, e1["dst"], "REVISION_OF_COMMIT")
    if not e2:
        return None, e1["dst"], [step(e1)]
    return e2["dst"], e1["dst"], [step(e1), step(e2)]


def commit_brief(g: GraphStore, cid: str) -> Dict[str, Any]:
    p = _p(g, cid)
    return {"id": cid, "sha": p["sha"], "subject": p.get("subject"),
            "committed_at": p.get("committed_at"),
            "in_history": "committed_at" in p}


def modules_named(g: GraphStore, name: str) -> List[str]:
    return sorted(m for m in g.of_kind("Module") if _p(g, m)["name"] == name)


def resolve_module(g: GraphStore, ref: str, repo: Optional[str] = None,
                   path: Optional[str] = None) -> str:
    """A module by id, or by name narrowed by repository and file path."""
    if ref in g.nodes:
        _need(g, ref, "Module")
        return ref
    hits = [m for m in modules_named(g, ref)
            if (repo is None or _p(g, m)["repo"] == repo) and (path is None or _p(g, m)["path"] == path)]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise QueryError(f"no module named {ref!r}" + (f" in {repo}" if repo else ""))
    where = sorted(f"{_p(g, m)['repo'].rsplit('/', 1)[-1]}:{_p(g, m)['path']}" for m in hits)
    raise QueryError(f"{len(hits)} modules are named {ref!r}; narrow by repo or path: {where[:6]}")


def ancestors(g: GraphStore, cid: str, budget: Budget, limit: int = 5000) -> Dict[str, int]:
    """Commit -> distance, for ``cid`` and every commit it descends from (BFS)."""
    dist = {cid: 0}
    q = deque([cid])
    while q:
        c = q.popleft()
        budget.tick()
        if len(dist) >= limit:
            budget.truncated.append(f"ancestry of {cid} cut at {limit} commits")
            break
        for p in g.out(c, "COMMIT_CHILD_OF"):
            if p not in dist:
                dist[p] = dist[c] + 1
                q.append(p)
    return dist


def _files_changed(g: GraphStore, cid: str) -> List[Dict[str, Any]]:
    return [{"file": e["dst"], "path": _p(g, e["dst"])["path"],
             "status": e["props"].get("status"), "step": step(e)}
            for e in g.out_edges(cid, "COMMIT_MODIFIES_FILE")]


def _modules_in(g: GraphStore, fid: str) -> List[Dict[str, Any]]:
    return [{"module": e["dst"], "name": _p(g, e["dst"])["name"], "step": step(e)}
            for e in g.out_edges(fid, "FILE_CONTAINS_MODULE")]


def _source_files_read(g: GraphStore, xid: str) -> Dict[str, Dict[str, Any]]:
    """{repo path: {evidence sha, file id, steps}} for sources tied to git (derived)."""
    out = {}
    for e in g.out_edges(xid, "EXECUTION_READS_EVIDENCE"):
        if e["props"].get("role") != "source":
            continue
        for c in g.out_edges(e["dst"], "EVIDENCE_COPY_OF_FILE"):
            out[_p(g, c["dst"])["path"]] = {"sha256": _p(g, e["dst"])["sha256"], "file": c["dst"],
                                           "steps": [step(e), step(c)]}
    return out


def _inputs(g: GraphStore, xid: str) -> Dict[str, str]:
    return {e["props"].get("path"): _p(g, e["dst"])["sha256"]
            for e in g.out_edges(xid, "EXECUTION_READS_EVIDENCE")
            if e["props"].get("role") == "input"}


def _tools(g: GraphStore, xid: str) -> Dict[str, str]:
    return {_p(g, t)["name"]: _p(g, t)["version"] for t in g.out(xid, "EXECUTION_USES_TOOL")}


def _evidence_of(g: GraphStore, xid: str) -> List[Dict[str, Any]]:
    out = []
    for kind in ("EXECUTION_READS_EVIDENCE", "EXECUTION_PRODUCES_EVIDENCE"):
        for e in g.out_edges(xid, kind):
            out.append({"evidence": e["dst"], "sha256": _p(g, e["dst"])["sha256"],
                        "path": e["props"].get("path"), "role": e["props"].get("role"),
                        "step": step(e)})
    return out


def _assessment(g: GraphStore, xid: str) -> Optional[Dict[str, Any]]:
    for e in g.in_edges(xid, "ASSESSMENT_OF_EXECUTION"):
        p = _p(g, e["src"])
        return {"id": e["src"], "overall": p.get("overall"), "rule": p.get("rule"),
                "supported_by": len(g.inn(e["src"], "EVIDENCE_SUPPORTS_ASSESSMENT")),
                "step": step(e)}
    return None


def failures_of_execution(g: GraphStore, xid: str) -> List[str]:
    return g.inn(xid, "FAILURE_OCCURS_IN_EXECUTION")


def execution_of_failure(g: GraphStore, fid: str) -> Tuple[str, Dict[str, Any]]:
    e = _one(g, fid, "FAILURE_OCCURS_IN_EXECUTION")
    if not e:
        raise QueryError(f"{fid} is not tied to exactly one execution")
    return e["dst"], e


def origin(ex: Dict[str, Any]) -> Optional[str]:
    """What the configuration says about where a failure came from, if anything."""
    cfg = ex.get("config") or {}
    mut = cfg.get("mutation")
    if mut and mut != "base":
        return (f"the configuration records an injected trace fault ({mut}); the failure "
                f"is the comparator detecting it, not a defect observed in RTL")
    return None


# ── Q0 direct lookup ────────────────────────────────────────────────────
def failures_for(g: GraphStore, *, signature: Optional[str] = None, test: Optional[str] = None,
                 budget: Optional[Budget] = None) -> Dict[str, Any]:
    """Failures with a bug signature, or failures of every execution of a test."""
    b = budget or Budget()
    if signature:
        bid = g.find("Bug", signature=signature)
        fids = g.out(bid, "BUG_ASSOCIATED_WITH_FAILURE") if bid else []
    elif test:
        tid = g.find("Test", id=test)
        fids = sorted({f for x in (g.inn(tid, "EXECUTION_RUNS_TEST") if tid else [])
                       for f in failures_of_execution(g, x)})
    else:
        raise QueryError("give a signature or a test")
    b.tick(len(fids))
    rows = []
    for f in b.cap(fids, "failures"):
        x, _ = execution_of_failure(g, f)
        rows.append({**failure_brief(g, f), "execution": _p(g, x)["id"], "trust": _p(g, x).get("trust")})
    return {"query": "failures_for", "signature": signature, "test": test, "count": len(fids),
            "failures": rows, "authority": weakest_authority(r["trust"] for r in rows),
            "truncated": b.truncated}


# ── Q1 failure -> RTL ───────────────────────────────────────────────────
def trace_failure_to_rtl(g: GraphStore, fid: str, budget: Optional[Budget] = None) -> Dict[str, Any]:
    _need(g, fid, "Failure")
    b = budget or Budget()
    xid, e_fx = execution_of_failure(g, fid)
    ex = execution_brief(g, xid)
    cid, rvid, rsteps = revision_of(g, xid)
    confirmed: Dict[str, Any] = {}
    inferred: Dict[str, Any] = {}
    missing: List[str] = []
    confirmed["execution"] = {**ex, "path": [step(e_fx)]}
    if origin(ex):
        confirmed["origin"] = origin(ex)
    if cid:
        rv = _p(g, rvid)
        confirmed["revision"] = {**commit_brief(g, cid), "dirty": rv.get("dirty"),
                                 "path": [step(e_fx), *rsteps]}
        if rv.get("dirty") is not False:
            missing.append("the source tree was dirty or its state unknown: the commit does "
                           "not fully describe what ran")
        changed = _files_changed(g, cid)
        b.tick(len(changed))
        if not commit_brief(g, cid)["in_history"]:
            missing.append(f"commit {_p(g, cid)['sha'][:12]} is not in the ingested git history: "
                           "its changed files are unknown")
        confirmed["files_changed_by_head_commit"] = b.cap(
            [{k: c[k] for k in ("path", "status")} for c in changed], "files_changed_by_head_commit")
        hdl = []
        for c in changed:
            for mm in _modules_in(g, c["file"]):
                hdl.append({"module": mm["name"], "file": c["path"], "id": mm["module"],
                            "path": [c["step"], mm["step"]]})
        confirmed["modules_in_changed_files"] = b.cap(hdl, "modules_in_changed_files")
    else:
        missing.append("the execution record names no commit: no source revision to trace")
    srcs = _source_files_read(g, xid)
    confirmed["source_files_read"] = [{"path": k, "sha256": v["sha256"], "path_steps": v["steps"]}
                                      for k, v in sorted(srcs.items())]
    mods = []
    for e in g.out_edges(fid, "FAILURE_AFFECTS_MODULE"):
        p = _p(g, e["dst"])
        files = g.inn(e["dst"], "FILE_CONTAINS_MODULE")
        mods.append({"module": p["name"], "id": e["dst"], "repo": p["repo"],
                     "file": _p(g, files[0])["path"] if files else None, "path": [step(e)]})
    if mods:
        inferred["affected_modules"] = mods
    else:
        missing.append("no module link for this failure: its instruction is not in a design "
                       "annotation, or the design's RTL is not in the graph")
    rep = [r for r in g.out_edges(fid, "FAILURE_REPORTED_IN_EVIDENCE")]
    confirmed["evidence"] = {
        "bug_report": [{"sha256": _p(g, r["dst"])["sha256"], "path": _p(g, r["dst"]).get("path"),
                        "step": step(r)} for r in rep],
        "execution_artifacts": len(_evidence_of(g, xid)),
        "assessment": _assessment(g, xid)}
    bugs = g.inn(fid, "BUG_ASSOCIATED_WITH_FAILURE")
    if bugs:
        confirmed["bug"] = {"signature": _p(g, bugs[0])["signature"],
                            "seen_in_failures": len(g.out(bugs[0], "BUG_ASSOCIATED_WITH_FAILURE"))}
    return {"query": "trace_failure_to_rtl", "failure": failure_brief(g, fid),
            "confirmed": confirmed, "inferred": inferred, "missing": missing,
            "authority": ex["trust"], "visited": b.visited, "truncated": b.truncated,
            "note": "files and modules changed by the head commit co-occur with the failure; "
                    "that is not evidence that they caused it"}


# ── Q2 regression ───────────────────────────────────────────────────────
def investigate_regression(g: GraphStore, fid: str, baseline_outcomes: Sequence[str] = ("pass",),
                           budget: Optional[Budget] = None, max_commits: int = 200) -> Dict[str, Any]:
    _need(g, fid, "Failure")
    b = budget or Budget()
    xf, _ = execution_of_failure(g, fid)
    tests = g.out(xf, "EXECUTION_RUNS_TEST")
    if not tests:
        raise QueryError("the failing execution names no test")
    test = tests[0]
    cf, _, _ = revision_of(g, xf)
    missing: List[str] = []
    if not cf:
        return {"query": "investigate_regression", "failure": failure_brief(g, fid),
                "status": "cannot_compare", "missing": ["the failing execution has no commit"],
                "authority": _p(g, xf).get("trust")}
    anc_f = ancestors(g, cf, b)
    cands = []
    others = []
    for x in g.inn(test, "EXECUTION_RUNS_TEST"):
        b.tick()
        if x == xf or _p(g, x).get("outcome") not in baseline_outcomes:
            continue
        cx, _, _ = revision_of(g, x)
        if cx and cx in anc_f and cx != cf:
            cands.append((anc_f[cx], x, cx))
        else:
            others.append({"execution": _p(g, x)["id"],
                           "why_not_a_baseline": "same commit as the failure" if cx == cf
                           else "its commit is not an ancestor of the failing commit"
                           if cx else "no commit recorded"})
    if not cands:
        return {"query": "investigate_regression", "failure": failure_brief(g, fid),
                "status": "no_baseline", "baseline_outcomes": list(baseline_outcomes),
                "not_comparable": others[:20],
                "missing": [f"no earlier execution of this test with outcome in "
                            f"{list(baseline_outcomes)} at an ancestor commit"],
                "authority": _p(g, xf).get("trust")}
    cands.sort()
    dist, xp, cp = cands[0]
    anc_p = ancestors(g, cp, b)
    between = sorted((c for c in anc_f if c not in anc_p), key=lambda c: anc_f[c])
    if len(between) > max_commits:
        b.truncated.append(f"intervening commits: {len(between)}, first {max_commits} examined")
        between = between[:max_commits]
    diff = {
        "config_same": g.out(xf, "EXECUTION_USES_CONFIGURATION") == g.out(xp, "EXECUTION_USES_CONFIGURATION"),
        "inputs_same": _inputs(g, xf) == _inputs(g, xp),
        "tools_same": _tools(g, xf) == _tools(g, xp),
        "tool_changes": {k: [_tools(g, xp).get(k), v] for k, v in _tools(g, xf).items()
                         if _tools(g, xp).get(k) != v},
    }
    sf, sp = _source_files_read(g, xf), _source_files_read(g, xp)
    changed_sources = sorted(p for p in sf if p in sp and sf[p]["sha256"] != sp[p]["sha256"])
    diff["sources_changed"] = changed_sources
    if not sf:
        missing.append("the executions' sources are not tied to git files: changed-source "
                       "evidence is unavailable")
    annotated = {_p(g, m)["name"] for m in g.out(fid, "FAILURE_AFFECTS_MODULE")}
    causes = []
    for c in between:
        b.tick()
        files = _files_changed(g, c)
        paths = {f["path"] for f in files}
        crit = []
        hit = sorted(paths & set(changed_sources))
        if hit:
            crit.append({"criterion": "C1 changes a source file the test read, whose content differs "
                                      "between the baseline and the failing run",
                         "strength": S.DERIVED, "files": hit})
        read = sorted(paths & set(sf))
        if read and not hit:
            crit.append({"criterion": "C2 changes a source file the failing run read",
                         "strength": S.DERIVED, "files": read})
        hdl_mods = sorted({mm["name"] for f in files for mm in _modules_in(g, f["file"])} & annotated)
        if hdl_mods:
            crit.append({"criterion": "C3 changes RTL of a module the failure is annotated to",
                         "strength": S.INFERRED, "modules": hdl_mods})
        if crit:
            causes.append({"commit": commit_brief(g, c), "distance_from_failure": anc_f[c],
                           "criteria": crit, "files_changed": len(files)})
    order = {"C1": 0, "C2": 1, "C3": 2}
    causes.sort(key=lambda r: (min(order[k["criterion"][:2]] for k in r["criteria"]),
                               r["distance_from_failure"]))
    env = []
    if not diff["config_same"]:
        env.append("the test configuration differs between the two runs")
    if not diff["inputs_same"]:
        env.append("the input files differ between the two runs")
    if diff["tool_changes"]:
        env.append(f"tool versions differ: {diff['tool_changes']}")
    narrowing = None
    if diff["config_same"] and diff["inputs_same"] and diff["tools_same"]:
        narrowing = ("configuration, inputs and recorded tool versions are identical, so the "
                     "recorded difference between the runs is the source revision")
    return {"query": "investigate_regression", "failure": failure_brief(g, fid), "status": "compared",
            "failing": execution_brief(g, xf), "failing_commit": commit_brief(g, cf),
            "baseline": execution_brief(g, xp), "baseline_commit": commit_brief(g, cp),
            "baseline_outcomes": list(baseline_outcomes),
            "commits_between": len(between), "differences": diff, "environment_changes": env,
            "narrowing": narrowing, "candidate_causes": b.cap(causes, "candidate_causes"),
            "missing": missing,
            "authority": weakest_authority([_p(g, xf).get("trust"), _p(g, xp).get("trust")]),
            "visited": b.visited, "truncated": b.truncated,
            "note": "candidates are commits that changed something the failing run depended on; "
                    "ranked by which criterion they meet, then by closeness to the failure. "
                    "A candidate is a place to look, not a proven cause."}


# ── Q3 cross-failure correlation ────────────────────────────────────────
def _containers(g: GraphStore, mid: str, budget: Budget, depth: int) -> Dict[str, Tuple[int, str]]:
    """Modules that (transitively) instantiate ``mid``: id -> (levels up, weakest strength)."""
    out = {mid: (0, S.RECORDED)}
    q = deque([mid])
    while q:
        m = q.popleft()
        budget.tick()
        lvl, st = out[m]
        if lvl >= depth:
            continue
        for e in g.in_edges(m, "MODULE_DEPENDS_ON_MODULE"):
            if e["src"] not in out:
                out[e["src"]] = (lvl + 1, S.weakest([st, e["strength"]]))
                q.append(e["src"])
    return out


def correlate_failures(g: GraphStore, fids: Sequence[str], budget: Optional[Budget] = None,
                       depth: int = 3) -> Dict[str, Any]:
    b = budget or Budget()
    fids = sorted(set(fids))
    if len(fids) < 2:
        raise QueryError("give at least two failures")
    for f in fids:
        _need(g, f, "Failure")
    info = {}
    for f in fids:
        b.tick()
        x, _ = execution_of_failure(g, f)
        c, _, _ = revision_of(g, x)
        info[f] = {"bug": (g.inn(f, "BUG_ASSOCIATED_WITH_FAILURE") or [None])[0],
                   "modules": g.out(f, "FAILURE_AFFECTS_MODULE"),
                   "commit": c, "execution": x,
                   "test": (g.out(x, "EXECUTION_RUNS_TEST") or [None])[0],
                   "sources": set(_source_files_read(g, x)),
                   "trust": _p(g, x).get("trust")}
    groups: Dict[str, List[Dict[str, Any]]] = {"same_bug": [], "same_module": [], "same_commit": []}
    for key, kind, strength in (("bug", "same_bug", S.DERIVED), ("commit", "same_commit", S.RECORDED)):
        by: Dict[str, List[str]] = {}
        for f in fids:
            if info[f][key]:
                by.setdefault(info[f][key], []).append(f)
        for k, members in sorted(by.items()):
            if len(members) > 1:
                label = _p(g, k).get("signature") if key == "bug" else _p(g, k)["sha"][:12]
                groups[kind].append({"shared": label, "failures": members, "strength": strength})
    bym: Dict[str, List[str]] = {}
    for f in fids:
        for m in info[f]["modules"]:
            bym.setdefault(m, []).append(f)
    for m, members in sorted(bym.items()):
        if len(members) > 1:
            groups["same_module"].append({"shared": _p(g, m)["name"], "failures": members,
                                          "strength": S.INFERRED})
    # common containers of the annotated modules (the smallest shared parent)
    cont = [set().union(*[set(_containers(g, m, b, depth)) for m in info[f]["modules"]])
            for f in fids if info[f]["modules"]]
    common = set.intersection(*cont) if len(cont) == len(fids) and cont else set()
    common_rows = sorted(({"module": _p(g, m)["name"], "id": m} for m in common),
                         key=lambda r: r["module"])
    shared_sources = set.intersection(*[info[f]["sources"] for f in fids]) if fids else set()
    unlinked = [f for f in fids if not info[f]["modules"]]
    return {"query": "correlate_failures", "failures": len(fids), "groups": groups,
            "common_containing_modules": {"strength": S.INFERRED, "depth": depth,
                                          "modules": common_rows},
            "shared_source_files": sorted(shared_sources),
            "tests": sorted({_p(g, info[f]["test"])["id"] for f in fids if info[f]["test"]}),
            "missing": ([f"{len(unlinked)} failure(s) have no module link"] if unlinked else []),
            "authority": weakest_authority(info[f]["trust"] for f in fids),
            "visited": b.visited, "truncated": b.truncated,
            "note": "failures grouped by a shared bug signature are the same symptom; grouped "
                    "by module or commit they only share a location or a time; none of these "
                    "groupings shows that one failure causes another"}


# ── Q5 module impact ────────────────────────────────────────────────────
def module_impact(g: GraphStore, module: str, budget: Optional[Budget] = None,
                  depth: int = 4, repo: Optional[str] = None, path: Optional[str] = None
                  ) -> Dict[str, Any]:
    b = budget or Budget()
    mid = resolve_module(g, module, repo, path)
    up = _containers(g, mid, b, min(depth, b.max_depth))
    down = {mid: (0, S.RECORDED)}
    q = deque([mid])
    while q:
        m = q.popleft()
        b.tick()
        lvl, st = down[m]
        if lvl >= depth:
            continue
        for e in g.out_edges(m, "MODULE_DEPENDS_ON_MODULE"):
            if e["dst"] not in down:
                down[e["dst"]] = (lvl + 1, S.weakest([st, e["strength"]]))
                q.append(e["dst"])
    scope = set(up) | {mid}
    failures, tests_fail = [], {}
    for m in sorted(scope):
        for e in g.in_edges(m, "FAILURE_AFFECTS_MODULE"):
            b.tick()
            x, _ = execution_of_failure(g, e["src"])
            t = (g.out(x, "EXECUTION_RUNS_TEST") or [None])[0]
            failures.append({"failure": e["src"], "module": _p(g, m)["name"],
                             "signature": _p(g, e["src"]).get("signature"),
                             "test": _p(g, t)["id"] if t else None,
                             "strength": S.weakest([e["strength"], up[m][1] if m in up else S.RECORDED])})
            if t:
                tests_fail[_p(g, t)["id"]] = tests_fail.get(_p(g, t)["id"], 0) + 1
    files = g.inn(mid, "FILE_CONTAINS_MODULE")
    defects, defect_tests = [], set()
    for f in files:
        for e in g.in_edges(f, "KNOWN_DEFECT_IN_FILE"):
            d = e["src"]
            ts = [_p(g, t)["id"] for t in g.out(d, "KNOWN_DEFECT_TARGETS_TEST")]
            defect_tests.update(ts)
            defects.append({"defect": _p(g, d)["id"], "description": _p(g, d).get("description"),
                            "executed": _p(g, d).get("executed"), "tests": ts, "strength": S.RECORDED})
    readers = set()
    for f in files:
        for ev in g.inn(f, "EVIDENCE_COPY_OF_FILE"):
            for x in g.inn(ev, "EXECUTION_READS_EVIDENCE"):
                readers.update(_p(g, t)["id"] for t in g.out(x, "EXECUTION_RUNS_TEST"))
    sig_count: Dict[str, int] = {}
    for r in failures:
        sig_count[r["signature"]] = sig_count.get(r["signature"], 0) + 1
    missing = []
    if not failures and not defects and not readers:
        missing.append("no test in the graph is linked to this module or the modules above it")
    return {"query": "module_impact", "module": {"id": mid, **{k: _p(g, mid).get(k)
                                                             for k in ("name", "repo", "path")}},
            "dependents": b.cap(sorted(({"module": _p(g, m)["name"], "levels_up": v[0],
                                          "strength": v[1]} for m, v in up.items() if m != mid),
                                         key=lambda r: (r["levels_up"], r["module"])), "dependents"),
            "dependencies": b.cap(sorted(({"module": _p(g, m)["name"], "levels_down": v[0],
                                            "strength": v[1]} for m, v in down.items() if m != mid),
                                           key=lambda r: (r["levels_down"], r["module"])), "dependencies"),
            "tests": {"with_failures_linked": dict(sorted(tests_fail.items())),
                      "targeted_by_known_defects": sorted(defect_tests),
                      "read_the_module_file": sorted(readers)},
            "previous_failures": {"count": len(failures),
                                  "by_signature": dict(sorted(sig_count.items())),
                                  "sample": b.cap(failures, "previous_failures")[:20]},
            "known_defects": defects, "missing": missing,
            "authority": weakest_authority(
                [_p(g, execution_of_failure(g, r["failure"])[0]).get("trust") for r in failures]
            ) if failures else "UNKNOWN",
            "visited": b.visited, "truncated": b.truncated,
            "note": "tests linked through failures rest on the instruction-to-module annotation "
                    "(inferred); known-defect targets are recorded in the defect table"}


# ── commit impact and evidence trace (benchmark queries 4 and 6) ────────
def commit_impact(g: GraphStore, sha: str, budget: Optional[Budget] = None, depth: int = 3
                  ) -> Dict[str, Any]:
    """What a commit's changes reach: modules in the HDL it changed and the modules
    above them, failures annotated to those, and tests whose runs read a file it
    changed (as git-checked source evidence)."""
    b = budget or Budget()
    cid = g.find("Commit", sha=sha)
    if not cid:
        raise QueryError(f"no commit {sha}")
    changed = _files_changed(g, cid)
    b.tick(len(changed))
    mods: Dict[str, Tuple[int, str]] = {}
    for f in changed:
        for mm in _modules_in(g, f["file"]):
            for m, v in _containers(g, mm["module"], b, depth).items():
                if m not in mods or v[0] < mods[m][0]:
                    mods[m] = v
    fails = sorted({e["src"] for m in mods for e in g.in_edges(m, "FAILURE_AFFECTS_MODULE")})
    b.tick(len(fails))
    readers: Dict[str, Set[str]] = {}
    for f in changed:
        for ev in g.inn(f["file"], "EVIDENCE_COPY_OF_FILE"):
            for x in g.inn(ev, "EXECUTION_READS_EVIDENCE"):
                b.tick()
                for t in g.out(x, "EXECUTION_RUNS_TEST"):
                    readers.setdefault(f["path"], set()).add(_p(g, t)["id"])
    return {"query": "commit_impact", "commit": commit_brief(g, cid),
            "files_changed": len(changed),
            "modules": b.cap([{"module": _p(g, m)["name"], "levels_up": v[0], "strength": v[1]}
                              for m, v in sorted(mods.items(), key=lambda kv: (kv[1][0], kv[0]))],
                             "modules"),
            "failures_annotated_to_those_modules": len(fails),
            "tests_with_annotated_failures": sorted({
                _p(g, t)["id"] for f in fails
                for t in g.out(execution_of_failure(g, f)[0], "EXECUTION_RUNS_TEST")}),
            "tests_that_read_a_changed_file": {k: sorted(v) for k, v in sorted(readers.items())},
            "note": "a test that read a file this commit changed ran some version of that file; "
                    "it does not say the test exercises the changed lines",
            "visited": b.visited, "truncated": b.truncated}


def evidence_trace(g: GraphStore, execution_id: str, budget: Optional[Budget] = None
                   ) -> Dict[str, Any]:
    """Everything that rests on one execution's evidence, and what it rests on."""
    b = budget or Budget()
    xid = g.find("Execution", id=execution_id)
    if not xid:
        raise QueryError(f"no execution {execution_id}")
    ev = _evidence_of(g, xid)
    b.tick(len(ev))
    shared = {}
    for e in ev:
        users = sorted(set(g.inn(e["evidence"], "EXECUTION_READS_EVIDENCE"))
                       | set(g.inn(e["evidence"], "EXECUTION_PRODUCES_EVIDENCE")))
        b.tick(len(users))
        if len(users) > 1:
            shared[e["sha256"]] = len(users)
    a = _assessment(g, xid)
    backing = set(g.inn(a["id"], "EVIDENCE_SUPPORTS_ASSESSMENT")) if a else set()
    rows = b.cap(sorted(({"path": e["path"], "role": e["role"], "sha256": e["sha256"],
                          "supports_assessment": e["evidence"] in backing,
                          "used_by_executions": shared.get(e["sha256"], 1)} for e in ev),
                        key=lambda r: (str(r["role"]), str(r["path"]))), "artifacts")
    return {"query": "evidence_trace", "execution": execution_brief(g, xid),
            "assessment": a, "artifacts": len(ev), "artifact_list": rows,
            "artifacts_shared_with_other_executions": len(shared),
            "failures": len(failures_of_execution(g, xid)),
            "cites": [_p(g, c)["id"] for c in g.out(xid, "EXECUTION_CITES_EXECUTION")],
            "cited_by": [_p(g, c)["id"] for c in g.inn(xid, "EXECUTION_CITES_EXECUTION")],
            "reproductions": [_p(g, c)["id"] for c in g.inn(xid, "EXECUTION_REPRODUCES_EXECUTION")],
            "authority": _p(g, xid).get("trust"), "visited": b.visited}
