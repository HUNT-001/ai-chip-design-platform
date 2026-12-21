"""Verification risk assessment for a change, with every point of the score explained.

    assess(g, files=[...] | commit=... | modules=[...], config_changes={test: {...}})

Two axes are kept apart:

* **likelihood score**, built from the factors in ``FACTORS``.  Each factor is
  tagged ``measured`` (read from recorded runs, commits or reports),
  ``heuristic`` (an assumption about how the design behaves, for example that a
  change can propagate up an instantiation), or ``missing`` (information the
  graph does not hold).  A missing fact never lowers the score: a module that no
  test reads scores *more*, and a module with no coverage data is flagged, not
  cleared.
* **impact** (blast radius): how many modules instantiate it and how many tests
  read it.  It is reported, but it adds no points: many dependents alone do not
  make a module risky.

Levels: score >= 5 high, >= 3 medium, otherwise low.  ``confidence`` says how
complete the evidence was (``complete``, ``partial``, ``insufficient``).  The
weights are fixed and listed in the output; they are a stated policy, not a
fitted model.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from ..store import GraphStore
from ..intel import history as H
from ..intel import impact as IM
from . import common as C

SCHEMA = "ava-campaign-risk/1.0"
HIGH, MEDIUM = 5, 3
COVERAGE_GAP = 0.75

FACTORS = {
    "F1": ("directly_changed", "measured", 3, "a file defining the module is in the change set"),
    "F2": ("instantiates_changed_module", "heuristic", 1,
           "the module instantiates a changed module; the change is assumed able to propagate"),
    "F3": ("prior_failures_annotated", "measured", 1,
           "1 point per recorded failure annotated to the module, up to 3 (annotation is inferred)"),
    "F4": ("prior_regression_on_file", "measured", 2, "a recorded pass-to-fail step changed this module's file"),
    "F5": ("intermittent_reader", "measured", 1, "a test that reads the module has both passed and failed "
                                                  "at one setup"),
    "F6": ("no_reading_test", "missing", 2, "no recorded run of any test read the module's file"),
    "F7": ("unreliable_latest_run", "measured", 1, "a reading test's latest run is dirty, weak or has no verdict"),
    "F8": ("configuration_changed", "measured", 2, "a reading test's configuration is in the change set"),
    "F9": ("coverage_gap", "measured", 1, f"a reading test reported functional coverage below "
                                          f"{int(COVERAGE_GAP * 100)}%"),
}


def _f(fid: str, detail: str, evidence: Iterable[str] = (), points: Optional[int] = None) -> Dict[str, Any]:
    name, kind, pts, _ = FACTORS[fid]
    return {"id": fid, "name": name, "kind": kind, "points": pts if points is None else points,
            "detail": detail, "evidence": C.ids(evidence)}


def assess(g: GraphStore, files: Optional[Iterable[str]] = None, commit: Optional[str] = None,
           modules: Optional[Iterable[str]] = None, config_changes: Optional[Dict[str, Dict[str, Any]]] = None,
           repo: Optional[str] = None) -> Dict[str, Any]:
    """Assess the risk of a change (see the module docstring); facts are memoised for the call."""
    with H.memoized(g):
        return _assess(g, files=files, commit=commit, modules=modules, config_changes=config_changes, repo=repo)


def _assess(g: GraphStore, files: Optional[Iterable[str]] = None, commit: Optional[str] = None,
            modules: Optional[Iterable[str]] = None, config_changes: Optional[Dict[str, Dict[str, Any]]] = None,
            repo: Optional[str] = None) -> Dict[str, Any]:
    config_changes = dict(config_changes or {})
    has_change = bool(files or commit or modules)
    imp = IM.change_impact(g, files=files, commit=commit, modules=modules, repo=repo) if has_change else {
        "change": {"commit": None, "files": [], "unknown_files": []}, "modules": {"direct": [], "transitive": []},
        "missing": []}
    rd = C.readers(g)
    mfile = C.module_files(g)
    annotated = C.failures_annotated(g)
    flaky = H.intermittency(g)
    regs = H.regression_events(g)
    regs_by_file: Dict[Any, List[Dict[str, Any]]] = {}     # file -> its regression steps, in order
    for e in regs:
        for f in dict.fromkeys(e["repo_files_changed"]):
            regs_by_file.setdefault(f, []).append(e)
    direct = {r["module"] for r in imp["modules"]["direct"]}
    trans = {r["module"]: r for r in imp["modules"]["transitive"]}
    cfg_mods = {m for t in config_changes for m, ts in rd.items() if t in ts}
    targets = sorted(direct | set(trans) | cfg_mods)
    dependents: Dict[str, List[str]] = {}
    for mid in g.of_kind("Module"):
        for child in g.out(mid, "MODULE_DEPENDS_ON_MODULE"):
            dependents.setdefault(C._p(g, child)["name"], []).append(C._p(g, mid)["name"])

    rows = []
    missing: List[str] = list(imp.get("missing") or [])
    for mod in targets:
        tests = rd.get(mod, [])
        fs: List[Dict[str, Any]] = []
        miss: List[str] = []
        if mod in direct:
            fs.append(_f("F1", f"{mfile.get(mod, '?')} is changed", [mfile.get(mod, "")]))
        elif mod in trans:
            fs.append(_f("F2", "instantiation path " + " -> ".join(trans[mod].get("instantiation_path") or [])))
        ann = annotated.get(mod, [])
        if ann:
            fs.append(_f("F3", f"{len(ann)} recorded failure(s) annotated to {mod}",
                         [a["execution"] for a in ann if a["execution"]], points=min(3, len(ann))))
        rg = regs_by_file.get(mfile.get(mod), [])
        if rg:
            fs.append(_f("F4", f"{len(rg)} regression step(s) changed {mfile.get(mod)}",
                         [e["failing"] for e in rg]))
        fl = [t for t in tests if t in flaky]
        if fl:
            fs.append(_f("F5", "intermittent: " + ", ".join(fl), fl))
        if not tests:
            fs.append(_f("F6", f"no test's latest run read {mfile.get(mod, mod)}"))
            miss.append(f"{mod}: no test reads it, so a fault here would not be detected by the recorded tests")
        weak = [t for t in tests if not C.reliable(C.latest(g, t))]
        if weak:
            fs.append(_f("F7", "unreliable latest run: " + ", ".join(weak), weak))
        cf = [t for t in tests if t in config_changes]
        if cf:
            fs.append(_f("F8", "configuration changed for " + ", ".join(cf), cf))
        cov = {t: C.coverage(g, t) for t in tests}
        nocov = sorted(t for t, c in cov.items() if c is None)
        low = sorted(t for t, c in cov.items() if c and c["covered"] / c["total"] < COVERAGE_GAP)
        if low:
            fs.append(_f("F9", "; ".join(f"{t} {cov[t]['covered']}/{cov[t]['total']} bins" for t in low),
                         [cov[t]["execution"] for t in low]))
        if nocov:
            miss.append(f"{mod}: no coverage data from {', '.join(nocov)}; the score is not lowered for it")
        score = sum(f["points"] for f in fs)
        level = "high" if score >= HIGH else "medium" if score >= MEDIUM else "low"
        confidence = ("insufficient" if not tests else
                      "partial" if (nocov or weak or not any(C.reliable(C.latest(g, t)) for t in tests)) else
                      "complete")
        rows.append({
            "module": mod, "file": mfile.get(mod), "level": level, "score": score, "confidence": confidence,
            "relation": "direct" if mod in direct else "transitive" if mod in trans else "configuration",
            "factors": fs,
            "measured": [f["id"] for f in fs if f["kind"] == "measured"],
            "heuristic": [f["id"] for f in fs if f["kind"] == "heuristic"],
            "missing": miss,
            "impact": {"instantiated_by": sorted(dependents.get(mod, [])), "tests_reading": tests,
                       "note": "blast radius only; adds no points"},
            "coverage": {t: cov[t] for t in tests},
        })
        missing += miss

    rows.sort(key=lambda r: (-r["score"], r["module"]))
    order = {"high": 2, "medium": 1, "low": 0}
    overall = max((r["level"] for r in rows), key=order.get, default="low")
    actions = _actions(rows, config_changes, flaky)
    change = {"files": imp["change"]["files"], "commit": imp["change"]["commit"],
              "unknown_files": imp["change"]["unknown_files"], "modules": sorted(modules or []),
              "config_changes": config_changes}
    rid = "RA-" + C.digest({"change": change, "graph": C.fingerprint(g)})[:12]
    if not rows:
        interp = ("the change touches no module the graph knows and no test configuration; no module-level risk "
                  "could be assessed" + (f" (unknown files: {', '.join(change['unknown_files'])})"
                                         if change["unknown_files"] else ""))
    else:
        top = rows[0]
        interp = (f"overall {overall}: {top['module']} scores {top['score']} "
                  f"({', '.join(f['name'] for f in top['factors'])}); "
                  f"{sum(r['level'] == 'high' for r in rows)} high, {sum(r['level'] == 'medium' for r in rows)} "
                  f"medium, {sum(r['level'] == 'low' for r in rows)} low of {len(rows)} module(s)")
        if any(r["confidence"] != "complete" for r in rows):
            interp += "; evidence is incomplete for " + ", ".join(r["module"] for r in rows if r["confidence"] != "complete")
    return {"schema": SCHEMA, "assessment_id": rid, "overall": overall, "change": change,
            "affected_modules": [{"module": r["module"], "level": r["level"], "score": r["score"],
                                  "relation": r["relation"], "confidence": r["confidence"]} for r in rows],
            "relevant_changes": {"files": change["files"], "config_changes": sorted(config_changes),
                                 "commit": change["commit"]},
            "modules": rows,
            "supporting_evidence": C.ids(e for r in rows for f in r["factors"] for e in f["evidence"] if e),
            "missing_information": missing,
            "scoring_method": {"factors": {k: {"name": v[0], "kind": v[1], "points": v[2], "meaning": v[3]}
                                           for k, v in FACTORS.items()},
                               "levels": {"high": f">= {HIGH}", "medium": f">= {MEDIUM}", "low": f"< {MEDIUM}"},
                               "not_scored": ["number of dependents or readers (reported as impact only)",
                                              "absence of coverage data (reported as missing, never as low risk)"],
                               "nature": "fixed policy weights, not a fitted or validated probability"},
            "interpretation": interp, "recommended_actions": actions,
            "executed": False, "note": "an assessment reads the graph; it runs nothing"}


def _actions(rows: List[Dict[str, Any]], config_changes: Dict[str, Any], flaky: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for r in rows:
        ts = r["impact"]["tests_reading"]
        if not ts:
            out.append(f"{r['module']}: no test reads it; add a test or record the gap as accepted before sign-off")
        elif r["level"] in ("high", "medium"):
            out.append(f"{r['module']}: run {', '.join(ts)}" + (
                "; repeat " + ", ".join(t for t in ts if t in flaky) + " (intermittent)" if any(t in flaky for t in ts) else ""))
        nocov = [t for t, c in r["coverage"].items() if c is None]
        if nocov and r["level"] != "low":
            out.append(f"{r['module']}: enable coverage collection on {', '.join(nocov)}")
    for t in sorted(config_changes):
        out.append(f"{t}: run under the new configuration (configuration-only change)")
    return list(dict.fromkeys(out))
