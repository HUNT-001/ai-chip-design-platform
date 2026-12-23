"""What each test verifies, and how we know it.

A verification catalog (``ava-vplan-catalog/1.0``) names the design, its
verification objectives, the tests (each a list of Day 14 campaign stages),
and the policy.  ``build`` joins it with the RTL structure, recorded executions
and execution history into one knowledge model whose every relationship
carries a ``basis``:

``measured_coverage``   the test's own output reported coverage of the target
``recorded_execution``  a sealed record shows the test read the module's file
``declared``            the catalog's author states it (a claim, not a measurement)
``historical_failure``  the test failed in a recorded execution at a revision that
                        changed the module (a temporal association, never proof)
``inferred``            derived by a stated rule (for example: a test of the top
                        module exercises what the top instantiates); its ``rule``
                        and limitation are listed

Nothing is read from a test's name or description.  A test that passes is not
taken to cover an objective unless one of the bases above links them.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from . import rtl as R

CATALOG_SCHEMA = "ava-vplan-catalog/1.0"
HISTORY_SCHEMA = "ava-vplan-history/1.0"
MODEL_SCHEMA = "ava-vplan-knowledge/1.0"

CATEGORIES = (
    "functional_correctness", "interface_protocol", "arithmetic_correctness", "state_machine",
    "exception_interrupt", "reset_initialization", "memory_behavior", "pipeline_behavior",
    "concurrency_ordering", "timing_properties", "safety_error_handling", "integration_correctness",
    "formal_properties",
)
BASES = ("measured_coverage", "recorded_execution", "declared", "historical_failure", "inferred")
BASIS_RANK = {b: i for i, b in enumerate(BASES)}            # lower is stronger
CRITICALITY = ("critical", "high", "normal", "low")
RELATIONS = ("TEST_VERIFIES_OBJECTIVE", "TEST_EXERCISES_MODULE", "TEST_DEPENDS_ON_TEST", "TEST_REQUIRES_TOOL",
             "TEST_COVERS_PROPERTY", "TEST_OBSERVED_FAILURE", "TEST_EXECUTED_ON_REVISION",
             "MODULE_DEPENDS_ON_MODULE", "OBJECTIVE_CONCERNS_MODULE", "OBJECTIVE_REQUIRED_BY_POLICY",
             "FAILURE_ASSOCIATED_WITH_OBJECTIVE", "EXECUTION_EXERCISES_MODULE")


class CatalogError(ValueError):
    pass


def load_json(path: Path) -> Dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def validate_catalog(cat: Any) -> List[str]:
    errs: List[str] = []
    if not isinstance(cat, dict) or cat.get("schema") != CATALOG_SCHEMA:
        return [f"schema must be {CATALOG_SCHEMA}"]
    objs = cat.get("objectives") or []
    oids = [o.get("id") for o in objs]
    if len(set(oids)) != len(oids):
        errs.append("duplicate objective ids")
    for o in objs:
        if o.get("category") not in CATEGORIES:
            errs.append(f"objective {o.get('id')}: category must be one of {CATEGORIES}")
        if o.get("criticality", "normal") not in CRITICALITY:
            errs.append(f"objective {o.get('id')}: criticality must be one of {CRITICALITY}")
    tests = cat.get("tests") or []
    tids = [t.get("id") for t in tests]
    if len(set(tids)) != len(tids):
        errs.append("duplicate test ids")
    for t in tests:
        if not t.get("stages"):
            errs.append(f"test {t.get('id')}: needs at least one stage")
        for v in t.get("verifies") or []:
            if v.get("objective") not in oids:
                errs.append(f"test {t.get('id')}: verifies unknown objective {v.get('objective')}")
            if v.get("basis", "declared") not in BASES:
                errs.append(f"test {t.get('id')}: basis {v.get('basis')} is not one of {BASES}")
        for r in t.get("requires") or []:
            if r not in tids:
                errs.append(f"test {t.get('id')}: requires unknown test {r}")
        sids = [s.get("id") for s in t.get("stages") or []]
        if len(set(sids)) != len(sids):
            errs.append(f"test {t.get('id')}: duplicate stage ids")
    allsids = [s.get("id") for t in tests for s in t.get("stages") or []]
    if len(set(allsids)) != len(allsids):
        errs.append("stage ids must be unique across tests")
    pol = cat.get("policy") or {}
    for t in pol.get("always_run") or []:
        if t not in tids:
            errs.append(f"policy.always_run names unknown test {t}")
    for o in pol.get("required_objectives") or []:
        if o not in oids:
            errs.append(f"policy.required_objectives names unknown objective {o}")
    return errs


def _rel(rtype: str, src: str, dst: str, basis: str, **kw: Any) -> Dict[str, Any]:
    return {"type": rtype, "src": src, "dst": dst, "basis": basis, **kw}


def _record_reads(rec: Dict[str, Any]) -> List[str]:
    return sorted({a["path"] for a in rec.get("artifacts") or []
                   if isinstance(a, dict) and a.get("base") == "repo" and a.get("role") == "source"})


def stage_owner(cat: Dict[str, Any]) -> Dict[str, str]:
    return {s["id"]: t["id"] for t in cat.get("tests") or [] for s in t["stages"]}


def build(cat: Dict[str, Any], files: Dict[str, str], history: Optional[List[Dict[str, Any]]] = None,
          records: Optional[Iterable[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """The knowledge model for one revision of the design (``files``: {path: text})."""
    errs = validate_catalog(cat)
    if errs:
        raise CatalogError("; ".join(errs))
    idx = R.design_index(files)
    mfile = idx["module_file"]
    tests = {t["id"]: t for t in cat["tests"]}
    objectives = {o["id"]: o for o in cat["objectives"]}
    rels: List[Dict[str, Any]] = []
    unknown_modules: List[str] = []

    for m, ds in sorted(idx["depends"].items()):
        for d in ds:
            rels.append(_rel("MODULE_DEPENDS_ON_MODULE", m, d, "rtl_text", rule="instantiation in the module body",
                             ambiguous=d in idx["ambiguous"]))
    for oid, o in sorted(objectives.items()):
        for m in o.get("modules") or []:
            if m not in mfile:
                unknown_modules.append(m)
            rels.append(_rel("OBJECTIVE_CONCERNS_MODULE", oid, m, "declared"))
    pol = cat.get("policy") or {}
    for oid in pol.get("required_objectives") or []:
        rels.append(_rel("OBJECTIVE_REQUIRED_BY_POLICY", oid, "policy", "declared"))

    owner = stage_owner(cat)
    for tid, t in sorted(tests.items()):
        for e in t.get("exercises") or []:
            if e["module"] not in mfile:
                unknown_modules.append(e["module"])
            rels.append(_rel("TEST_EXERCISES_MODULE", tid, e["module"], e.get("basis", "declared"),
                             note=e.get("note")))
        for v in t.get("verifies") or []:
            rels.append(_rel("TEST_VERIFIES_OBJECTIVE", tid, v["objective"], v.get("basis", "declared"),
                             note=v.get("note")))
        for r in t.get("requires") or []:
            rels.append(_rel("TEST_DEPENDS_ON_TEST", tid, r, "declared"))
        for tool in t.get("tools") or []:
            rels.append(_rel("TEST_REQUIRES_TOOL", tid, tool, "declared"))
        for p in t.get("properties") or []:
            rels.append(_rel("TEST_COVERS_PROPERTY", tid, p, "declared"))
        # inferred: a test whose DUT top instantiates other modules exercises them (rule I1)
        top = t.get("dut_top")
        if top in idx["depends"]:
            seen, stack = set(), [top]
            while stack:
                cur = stack.pop()
                for d in idx["depends"].get(cur, []):
                    if d not in seen:
                        seen.add(d)
                        stack.append(d)
            declared = {e["module"] for e in t.get("exercises") or []}
            for d in sorted(seen - declared):
                rels.append(_rel("TEST_EXERCISES_MODULE", tid, d, "inferred", rule="I1 dut_top instantiates it",
                                 limitation="instantiation means the module is elaborated in the test, not that "
                                            "the test's stimulus reaches its logic"))

    # recorded executions: which repo files each test's stages read
    path_mod: Dict[str, List[str]] = {}
    for m, p in mfile.items():
        path_mod.setdefault(p, []).append(m)
    for rec in records or []:
        sid = (rec.get("test") or {}).get("id")
        tid = owner.get(sid)
        if not tid:
            continue
        for p in _record_reads(rec):
            for m in path_mod.get(p, []):
                rels.append(_rel("TEST_EXERCISES_MODULE", tid, m, "recorded_execution",
                                 execution=rec.get("execution_id"), file=p))
                rels.append(_rel("EXECUTION_EXERCISES_MODULE", rec.get("execution_id"), m,
                                 "recorded_execution", file=p))
    # history: outcomes per test and revision
    hist = list(history or [])
    for h in hist:
        if h.get("test") not in tests:
            continue
        rels.append(_rel("TEST_EXECUTED_ON_REVISION", h["test"], h.get("revision") or "?", "recorded_execution",
                         outcome=h.get("outcome"), execution=h.get("execution")))
        if h.get("outcome") == "fail":
            sig = h.get("signature") or f"{h['test']}:fail"
            rels.append(_rel("TEST_OBSERVED_FAILURE", h["test"], sig, "recorded_execution",
                             revision=h.get("revision"), execution=h.get("execution")))
            for m in h.get("changed_modules") or []:
                rels.append(_rel("TEST_EXERCISES_MODULE", h["test"], m, "historical_failure",
                                 revision=h.get("revision"),
                                 limitation="the test failed at a revision that changed this module; "
                                            "a temporal association, not proof the module caused it"))
            for v in tests[h["test"]].get("verifies") or []:
                rels.append(_rel("FAILURE_ASSOCIATED_WITH_OBJECTIVE", sig, v["objective"], "inferred",
                                 rule="I2 a failing test's declared objectives",
                                 limitation="the failure is attributed to every objective the test declares"))
    # coverage records (when a run reported coverage of a module, it is measured)
    for rec in records or []:
        for c in (rec.get("coverage") or []):
            tid = owner.get((rec.get("test") or {}).get("id"))
            if tid and c.get("module"):
                rels.append(_rel("TEST_EXERCISES_MODULE", tid, c["module"], "measured_coverage",
                                 execution=rec.get("execution_id"), covered=c.get("covered"), total=c.get("total")))
    return {"schema": MODEL_SCHEMA, "design": cat.get("design"), "objectives": objectives, "tests": tests,
            "policy": pol, "index": {"module_file": mfile, "depends": idx["depends"],
                                     "parents": R.parents_of(idx["depends"]), "external": idx["external"],
                                     "include_users": idx["include_users"], "ambiguous": idx["ambiguous"],
                                     "opaque": idx.get("opaque", {}),
                                     "unparsed": idx["unparsed"]},
            "relations": rels, "history": hist,
            "unknown_modules": sorted(set(unknown_modules)),
            "bases": {b: sum(1 for r in rels if r["basis"] == b) for b in BASES}}


def test_modules(model: Dict[str, Any], tid: str, min_basis: str = "inferred") -> Dict[str, str]:
    """module -> the strongest basis linking test ``tid`` to it (at least ``min_basis``)."""
    out: Dict[str, str] = {}
    lim = BASIS_RANK[min_basis]
    for r in model["relations"]:
        if r["type"] == "TEST_EXERCISES_MODULE" and r["src"] == tid and BASIS_RANK[r["basis"]] <= lim:
            if r["dst"] not in out or BASIS_RANK[r["basis"]] < BASIS_RANK[out[r["dst"]]]:
                out[r["dst"]] = r["basis"]
    return out


def module_tests(model: Dict[str, Any], min_basis: str = "inferred") -> Dict[str, Dict[str, str]]:
    """module -> {test: strongest basis}."""
    out: Dict[str, Dict[str, str]] = {}
    for tid in model["tests"]:
        for m, b in test_modules(model, tid, min_basis).items():
            out.setdefault(m, {})[tid] = b
    return out


def objective_tests(model: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    out: Dict[str, Dict[str, str]] = {o: {} for o in model["objectives"]}
    for r in model["relations"]:
        if r["type"] == "TEST_VERIFIES_OBJECTIVE":
            cur = out.setdefault(r["dst"], {}).get(r["src"])
            if cur is None or BASIS_RANK[r["basis"]] < BASIS_RANK[cur]:
                out[r["dst"]][r["src"]] = r["basis"]
    return out


def objective_modules(model: Dict[str, Any]) -> Dict[str, List[str]]:
    """objective -> the modules it concerns."""
    out: Dict[str, List[str]] = {}
    for r in model["relations"]:
        if r["type"] == "OBJECTIVE_CONCERNS_MODULE":
            out.setdefault(r["src"], []).append(r["dst"])
    return {k: sorted(v) for k, v in out.items()}


def history_stats(model: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """test -> {runs, fails, errors, flaky, revisions, durations}, from recorded history only."""
    out: Dict[str, Dict[str, Any]] = {t: {"runs": 0, "fails": 0, "errors": 0, "durations": [], "revisions": {}}
                                      for t in model["tests"]}
    for h in model["history"]:
        s = out.get(h.get("test"))
        if s is None:
            continue
        s["runs"] += 1
        s["fails"] += h.get("outcome") == "fail"
        s["errors"] += h.get("outcome") not in ("pass", "fail")
        if isinstance(h.get("duration_s"), (int, float)):
            s["durations"].append(float(h["duration_s"]))
        s["revisions"].setdefault(h.get("revision"), set()).add(h.get("outcome"))
    for s in out.values():
        s["flaky"] = any({"pass", "fail"} <= v for v in s["revisions"].values())
        s["revisions"] = {k: sorted(v) for k, v in s["revisions"].items()}
    return out


def load_history(path: Optional[Path]) -> List[Dict[str, Any]]:
    if not path or not Path(path).exists():
        return []
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                h = json.loads(line)
            except ValueError:
                continue
            if h.get("schema") == HISTORY_SCHEMA:
                out.append(h)
    return out
