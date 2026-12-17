"""RTL change impact: which modules and tests a change reaches, and through what.

Every affected test is attached by one documented rule, with the graph path
that satisfies it.  A test with no such path is listed as not affected, with
that reason, rather than guessed at.

Rules, strongest first:

R1 ``read_changed_file`` (derived, direct)
    An execution of the test read source evidence that is a copy of a changed
    file (Execution -READS_EVIDENCE-> Evidence -COPY_OF_FILE-> SourceFile).
R2 ``known_defect_target`` (recorded, direct)
    The defect table records a known defect in a changed file that targets the
    test (KnownDefect -IN_FILE-> SourceFile, KnownDefect -TARGETS_TEST-> Test).
R3 ``read_instantiating_module`` (inferred)
    The test read the source of a module that instantiates a changed module,
    directly or through further levels, but its record does not show that it
    read the changed file itself.  Inferred because the instantiation edge says
    the parent uses the child, not that this test exercises it.
R4 ``failure_annotated_to_changed_module`` (inferred)
    A failure of the test is annotated to a module in a changed file.  The
    annotation is a design table (instruction to module), not a traced path.

Modules: those in changed files are ``direct``; modules that instantiate them,
at any depth, are ``transitive`` with the weakest edge strength on the way.
"""
from __future__ import annotations

from collections import deque
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from .. import queries as Q
from .. import schema as S
from ..store import GraphStore
from . import history as H

RULES = {
    "R1": ("read_changed_file", S.DERIVED, "direct"),
    "R2": ("known_defect_target", S.RECORDED, "direct"),
    "R3": ("read_instantiating_module", S.INFERRED, "inferred"),
    "R4": ("failure_annotated_to_changed_module", S.INFERRED, "inferred"),
}


def _p(g: GraphStore, nid: str) -> Dict[str, Any]:
    return g.nodes[nid]["props"]


def _files_by_path(g: GraphStore, paths: Iterable[str], repo: Optional[str]) -> Tuple[List[str], List[str]]:
    want = set(paths)
    found = [f for f in g.of_kind("SourceFile")
             if _p(g, f)["path"] in want and (repo is None or _p(g, f)["repo"] == repo)]
    unknown = sorted(want - {_p(g, f)["path"] for f in found})
    return sorted(found), unknown


def _parents(g: GraphStore, mids: Set[str], depth: int) -> Dict[str, Dict[str, Any]]:
    """Modules that instantiate any of ``mids``, transitively: id -> {levels, strength, via}."""
    out: Dict[str, Dict[str, Any]] = {}
    q = deque((m, 0, S.RECORDED, [_p(g, m)["name"]]) for m in sorted(mids))
    while q:
        m, lvl, st, via = q.popleft()
        if lvl >= depth:
            continue
        for e in g.in_edges(m, "MODULE_DEPENDS_ON_MODULE"):
            p = e["src"]
            if p in mids or p in out:
                continue
            strength = S.weakest([st, e["strength"]])
            path = [_p(g, p)["name"]] + via
            out[p] = {"levels_up": lvl + 1, "strength": strength, "instantiation_path": path}
            q.append((p, lvl + 1, strength, path))
    return out


def _readers(g: GraphStore, fids: Iterable[str]) -> Dict[str, List[Dict[str, Any]]]:
    """test id -> [{execution, file}] for executions that read a copy of each file."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for f in fids:
        for ev in g.inn(f, "EVIDENCE_COPY_OF_FILE"):
            for x in g.inn(ev, "EXECUTION_READS_EVIDENCE"):
                for t in g.out(x, "EXECUTION_RUNS_TEST"):
                    out.setdefault(_p(g, t)["id"], []).append(
                        {"execution": _p(g, x)["id"], "file": _p(g, f)["path"]})
    return out


def change_impact(g: GraphStore, files: Optional[Iterable[str]] = None, commit: Optional[str] = None,
                  modules: Optional[Iterable[str]] = None, repo: Optional[str] = None,
                  depth: int = 6) -> Dict[str, Any]:
    """Impact of a change given as repo paths, a commit sha (prefix) or module names."""
    changed_files: List[str] = []
    unknown: List[str] = []
    commit_info = None
    if commit:
        cid = next((c for c in g.of_kind("Commit") if _p(g, c)["sha"].startswith(commit)), None)
        if not cid:
            raise Q.QueryError(f"no commit {commit} in the graph")
        commit_info = Q.commit_brief(g, cid)
        changed_files += [f["file"] for f in Q._files_changed(g, cid)]
    if files:
        found, unknown = _files_by_path(g, files, repo)
        changed_files += found
    direct_mods: Dict[str, Dict[str, Any]] = {}
    for f in changed_files:
        for m in g.out(f, "FILE_CONTAINS_MODULE"):
            direct_mods[m] = {"module": _p(g, m)["name"], "file": _p(g, f)["path"], "strength": S.RECORDED}
    for name in modules or []:
        mid = Q.resolve_module(g, name, repo)
        for f in g.inn(mid, "FILE_CONTAINS_MODULE"):
            if f not in changed_files:
                changed_files.append(f)
        direct_mods[mid] = {"module": _p(g, mid)["name"],
                            "file": ", ".join(_p(g, f)["path"] for f in g.inn(mid, "FILE_CONTAINS_MODULE")),
                            "strength": S.RECORDED}
    changed_files = sorted(set(changed_files))
    parents = _parents(g, set(direct_mods), depth)

    tests: Dict[str, Dict[str, Any]] = {}

    def attach(t: str, rule: str, evidence: Dict[str, Any]) -> None:
        name, strength, kind = RULES[rule]
        row = tests.setdefault(t, {"test": t, "rules": [], "evidence": [], "impact": kind})
        if rule not in row["rules"]:
            row["rules"].append(rule)
        row["evidence"].append({"rule": rule, "name": name, "strength": strength, **evidence})
        if kind == "direct":
            row["impact"] = "direct"

    for t, rows in _readers(g, changed_files).items():
        files_read = sorted({r["file"] for r in rows})
        attach(t, "R1", {"path": "Execution -EXECUTION_READS_EVIDENCE-> Evidence -EVIDENCE_COPY_OF_FILE-> "
                                 "SourceFile", "files": files_read,
                         "executions": sorted({r["execution"] for r in rows})[:5]})
    for f in changed_files:
        for d in g.inn(f, "KNOWN_DEFECT_IN_FILE"):
            for t in g.out(d, "KNOWN_DEFECT_TARGETS_TEST"):
                attach(_p(g, t)["id"], "R2", {"path": "KnownDefect -KNOWN_DEFECT_IN_FILE-> SourceFile; "
                                                      "KnownDefect -KNOWN_DEFECT_TARGETS_TEST-> Test",
                                              "defect": _p(g, d)["id"], "file": _p(g, f)["path"]})
    parent_files = {f: m for m in parents for f in g.inn(m, "FILE_CONTAINS_MODULE")}
    for t, rows in _readers(g, parent_files).items():
        if t in tests and "R1" in tests[t]["rules"]:
            continue
        for r in rows[:1]:
            f = next(ff for ff in parent_files if _p(g, ff)["path"] == r["file"])
            m = parent_files[f]
            attach(t, "R3", {"path": "Test <- Execution -READS_EVIDENCE-> Evidence -COPY_OF_FILE-> SourceFile "
                                     "-CONTAINS-> Module -MODULE_DEPENDS_ON_MODULE->* changed module",
                             "file": r["file"], "instantiation_path": parents[m]["instantiation_path"],
                             "edge_strength": parents[m]["strength"]})
    for m in direct_mods:
        for e in g.in_edges(m, "FAILURE_AFFECTS_MODULE"):
            x, _ = Q.execution_of_failure(g, e["src"])
            for t in g.out(x, "EXECUTION_RUNS_TEST"):
                tid = _p(g, t)["id"]
                if tid in tests and tests[tid]["impact"] == "direct":
                    continue
                attach(tid, "R4", {"path": "Failure -FAILURE_AFFECTS_MODULE-> Module (design annotation)",
                                   "failure_signature": _p(g, e["src"]).get("signature"),
                                   "execution": _p(g, x)["id"], "module": _p(g, m)["name"]})

    all_tests = sorted(_p(g, t)["id"] for t in g.of_kind("Test"))
    not_affected = [{"test": t, "why": "no recorded read of a changed or instantiating file, no known defect, "
                                     "and no failure annotated to a changed module"}
                    for t in all_tests if t not in tests]

    # history: failures of affected tests, and earlier regressions that changed these files
    paths = {_p(g, f)["path"] for f in changed_files}
    prev = []
    for t in sorted(tests):
        for f in H.executions_of(g, test=t):
            for fid in f["failures"]:
                prev.append({"test": t, "execution": f["execution"], "campaign": f["campaign"],
                             "signature": _p(g, fid).get("signature"), "mnemonic": _p(g, fid).get("mnemonic"),
                             "annotated_modules": sorted(_p(g, m)["name"] for m in
                                                         g.out(fid, "FAILURE_AFFECTS_MODULE")),
                             "trust": f["trust"]})
    regressions = [ev for ev in H.regression_events(g) if paths & set(ev["repo_files_changed"])]
    return {
        "query": "change_impact", "schema": "ava-intel-impact/1.0",
        "change": {"commit": commit_info, "files": sorted(paths), "unknown_files": unknown},
        "modules": {
            "direct": sorted(direct_mods.values(), key=lambda r: r["module"]),
            "transitive": sorted(({"module": _p(g, m)["name"], **v} for m, v in parents.items()),
                                 key=lambda r: (r["levels_up"], r["module"]))},
        "tests": {"direct": sorted((r for r in tests.values() if r["impact"] == "direct"),
                                   key=lambda r: r["test"]),
                  "inferred": sorted((r for r in tests.values() if r["impact"] == "inferred"),
                                     key=lambda r: r["test"]),
                  "not_affected": not_affected},
        "previous_failures": prev,
        "historical_regressions_on_these_files": regressions,
        "rules": {k: {"name": v[0], "strength": v[1], "impact": v[2]} for k, v in RULES.items()},
        "missing": ([] if paths else ["the change names no file the graph knows"]) +
                   ([f"files not in the graph: {', '.join(unknown)}"] if unknown else []),
        "note": "a test is listed only when one of the rules holds, with the path that satisfies it",
    }
