"""Change impact between two revisions: modules, objectives and tests, each with how it was reached.

    imp = analyze(revdiff_doc, model)

Modules fall in exactly one band:

``direct``       its text changed (not only whitespace or comments), or it is in a
                 file that includes a changed header
``indirect``     it instantiates a direct module, at any depth.  ``boundary``
                 says whether the child's ports or parameters changed (the parent's
                 instantiation is then certainly affected) or only its logic (the
                 parent is affected only if the child's outputs change)
``potential``    a sibling: it shares a parent with a direct module whose change
                 touched an interface or handshake (heuristic rule P1)
``unaffected``   no instantiation path from any changed module, file unchanged;
                 the evidence is that absence of a path, which holds only as far as
                 the RTL reader saw every instantiation
``unknown``      its file could not be parsed, its name is defined twice, or a
                 change outside the RTL (build configuration, unclassified file)
                 could alter any module

A change the reader cannot attribute never shrinks the impact: an unknown
change puts every module in ``unknown`` and the planner falls back to its
unknown-impact policy.
"""
from __future__ import annotations

from typing import Any, Dict, List, Set

from . import knowledge as K

SCHEMA = "ava-vplan-impact/1.0"
BOUNDARY_CLASSES = {"interface_modification", "parameter_modification", "module_added", "module_removed"}
PROTOCOL_CLASSES = BOUNDARY_CLASSES | {"handshake_interface"}
# change class -> objective categories it puts at stake on the changed module
CLASS_CATEGORIES = {
    "interface_modification": ["interface_protocol", "integration_correctness"],
    "parameter_modification": ["integration_correctness", "functional_correctness"],
    "state_machine": ["state_machine", "exception_interrupt", "safety_error_handling"],
    "reset_behavior": ["reset_initialization"],
    "arithmetic_datapath": ["arithmetic_correctness", "functional_correctness"],
    "pipeline": ["pipeline_behavior", "concurrency_ordering"],
    "memory_or_storage": ["memory_behavior", "concurrency_ordering"],
    "handshake_interface": ["interface_protocol", "concurrency_ordering"],
    "header_or_macro_modification": list(K.CATEGORIES),
    "unclassified": list(K.CATEGORIES),
    "module_added": ["integration_correctness"], "module_removed": ["integration_correctness"],
    "assertion_or_verification_only": ["formal_properties"],
    "instance_parameter_override": ["integration_correctness", "functional_correctness"],
}
UNKNOWN_FILE_CLASSES = {"build_configuration", "unclassified"}


def _ancestors(parents: Dict[str, List[str]], starts: Set[str]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    frontier = [(s, 0, [s]) for s in sorted(starts)]
    while frontier:
        nxt = []
        for m, lvl, path in frontier:
            for p in parents.get(m, []):
                if p in starts or p in out:
                    continue
                out[p] = {"levels_up": lvl + 1, "via": [p] + path}
                nxt.append((p, lvl + 1, [p] + path))
        frontier = nxt
    return out


def analyze(d: Dict[str, Any], model: Dict[str, Any]) -> Dict[str, Any]:
    idx = model["index"]
    mfile = idx["module_file"]
    parents = idx["parents"]
    all_mods = sorted(set(mfile) | {m["module"] for m in d["modules"]})
    uncertainty: List[str] = []

    changed = {m["module"]: m for m in d["modules"] if m["status"] != "cosmetic"}
    direct: Dict[str, Dict[str, Any]] = {}
    for name, mc in changed.items():
        direct[name] = {"module": name, "file": mc.get("file"), "classes": mc["classes"],
                        "confidence": mc["confidence"],
                        "changed_lines": (mc.get("evidence") or {}).get("changed_line_count", 0),
                        "reason": f"its text changed ({', '.join(mc['classes'])})"}
        if mc["confidence"] == "low":
            uncertainty.append(f"{name}: the change could not be classified from its lines")
    for h in d.get("headers") or []:
        for user in h["included_by"]:
            for m, p in mfile.items():
                if p == user and m not in direct:
                    direct[m] = {"module": m, "file": p, "classes": ["header_or_macro_modification"],
                                 "confidence": "medium",
                                 "reason": f"its file includes {h['path']}, which changed"}
        if not h["included_by"]:
            uncertainty.append(f"{h['path']} changed and no RTL file in the design includes it by name; "
                               f"files that receive it on the command line are not known")

    unknown: Dict[str, str] = {}
    for p in d.get("unparsed") or []:
        for m, f in mfile.items():
            if f == p:
                unknown[m] = f"{p} could not be parsed"
        uncertainty.append(f"{p}: the RTL reader could not parse it")
    for m in idx.get("ambiguous") or []:
        unknown[m] = "defined in more than one file"
    if changed or d.get("headers"):
        for m, calls in sorted((idx.get("opaque") or {}).items()):
            if m not in changed:
                unknown[m] = (f"its body calls macro(s) {', '.join(calls)}; instances built by a macro are not "
                              f"visible, so a changed module may sit under it")
                uncertainty.append(f"{m}: dependency edges inside macro calls ({', '.join(calls)}) are not read")
    out_of_rtl = [f for f in d["files"] if f["category"] in UNKNOWN_FILE_CLASSES]
    global_unknown = bool(out_of_rtl)
    if global_unknown:
        uncertainty.append("non-RTL change(s) that may alter any module: " +
                           ", ".join(f"{f['path']} ({f['category']})" for f in out_of_rtl))

    anc = _ancestors(parents, set(direct))
    boundary_children = {m for m, v in direct.items() if set(v["classes"]) & BOUNDARY_CLASSES}
    indirect: Dict[str, Dict[str, Any]] = {}
    for m, v in anc.items():
        child = v["via"][1]
        bnd = v["levels_up"] == 1 and child in boundary_children
        indirect[m] = {"module": m, "levels_up": v["levels_up"], "instantiation_path": v["via"],
                       "boundary": "ports_or_parameters" if bnd else "logic_only",
                       "confidence": "high" if bnd else "medium",
                       "reason": ("instantiates " + child + " whose ports or parameters changed") if bnd else
                       ("instantiates " + " -> ".join(v["via"][1:]) + "; affected if the child's outputs change")}
    potential: Dict[str, Dict[str, Any]] = {}
    for m, v in direct.items():
        if not set(v["classes"]) & PROTOCOL_CLASSES:
            continue
        for p in parents.get(m, []):
            for sib in idx["depends"].get(p, []):
                if sib not in direct and sib not in indirect and sib not in potential:
                    potential[sib] = {"module": sib, "via_parent": p, "sibling_of": m, "rule": "P1",
                                      "confidence": "low",
                                      "reason": f"shares parent {p} with {m}, whose interface or handshake changed"}
    for m, v in direct.items():
        if "instance_parameter_override" not in v["classes"]:
            continue
        bi = {(i["type"], i["name"]): i["params"] for i in (d.get("base_index") or {}).get("instances", {}).get(m, [])}
        ti = {(i["type"], i["name"]): i["params"] for i in (d.get("target_index") or {}).get("instances", {}).get(m, [])}
        changed_children = sorted({k[0] for k in set(bi) | set(ti) if bi.get(k) != ti.get(k)})
        for child in changed_children or idx["depends"].get(m, []):
            if child in idx["depends"] and child not in direct and child not in potential:
                potential[child] = {"module": child, "via_parent": m, "rule": "P2", "confidence": "medium",
                                    "reason": f"{m} changed how it parameterises its instances; {child}'s instance "
                                              f"may now run with values its own tests do not use"}
    bands: Dict[str, str] = {}
    for m in all_mods:
        if m in unknown:
            bands[m] = "unknown"
        elif m in direct:
            bands[m] = "direct"
        elif m in indirect:
            bands[m] = "indirect"
        elif m in potential:
            bands[m] = "potential"
        elif global_unknown:
            bands[m] = "unknown"
            unknown.setdefault(m, "a non-RTL change could alter it")
        else:
            bands[m] = "unaffected"
    unaffected = [{"module": m, "evidence": "no instantiation path from a changed module, and its file is unchanged",
                   "holds_if": "the RTL reader saw every instantiation (no macro-built or bind-inserted instances)"}
                  for m in all_mods if bands[m] == "unaffected"]

    # objectives at stake
    om = K.objective_modules(model)
    objectives: Dict[str, Dict[str, Any]] = {}
    for oid, o in model["objectives"].items():
        mods = om.get(oid, [])
        why: List[str] = []
        level = None
        for m in mods:
            b = bands.get(m)
            if b == "direct":
                cats = {c for cl in direct[m]["classes"] for c in CLASS_CATEGORIES.get(cl, K.CATEGORIES)}
                if o["category"] in cats:
                    why.append(f"{m} changed ({', '.join(direct[m]['classes'])}), which bears on {o['category']}")
                    level = "direct"
                else:
                    why.append(f"{m} changed, but its change classes do not name {o['category']}")
                    level = level or "related"
            elif b == "indirect":
                why.append(f"{m} instantiates a changed module")
                level = level or ("direct" if indirect[m]["boundary"] == "ports_or_parameters" else "related")
            elif b in ("potential", "unknown"):
                why.append(f"{m} is {b}")
                level = level or b
        if not mods and (direct or global_unknown):
            level, why = "unknown", ["the objective names no module, so its exposure cannot be computed"]
        if level:
            objectives[oid] = {"objective": oid, "category": o["category"], "exposure": level, "why": why,
                               "criticality": o.get("criticality", "normal")}

    # tests
    mt = K.module_tests(model)
    tests: Dict[str, Dict[str, Any]] = {}
    ot = K.objective_tests(model)
    for tid in model["tests"]:
        links = []
        for m, b in K.test_modules(model, tid).items():
            if bands.get(m) in ("direct", "indirect", "potential", "unknown"):
                links.append({"module": m, "band": bands[m], "basis": b})
        objs = [oid for oid in objectives if tid in ot.get(oid, {})]
        if links or objs:
            tests[tid] = {"test": tid, "modules": links, "objectives": objs}
    hstats = K.history_stats(model)
    prev_failing = sorted(t for t, s in hstats.items() if s["fails"] and t in tests)
    flaky = sorted(t for t, s in hstats.items() if s["flaky"])
    hist_regs = [h for h in model["history"] if h.get("outcome") == "fail" and
                 set(h.get("changed_modules") or []) & set(direct)]
    applicable = sorted(t for t in model["tests"] if t not in tests)
    gaps = []
    for m in sorted(set(direct) | set(indirect)):
        strong = {t: b for t, b in mt.get(m, {}).items() if b != "inferred"}
        if not mt.get(m):
            gaps.append({"module": m, "gap": "no test is linked to it by any basis"})
        elif not strong:
            gaps.append({"module": m, "gap": "only inferred links: " + ", ".join(sorted(mt[m]))})
    for oid, v in objectives.items():
        if not ot.get(oid):
            gaps.append({"objective": oid, "gap": "no test verifies it"})
    if model.get("unknown_modules"):
        uncertainty.append("the catalog names modules the RTL does not define: " + ", ".join(model["unknown_modules"]))
    return {"schema": SCHEMA, "base": d["base"], "target": d["target"],
            "files": d["files"], "summary": d["summary"],
            "modules": {"direct": sorted(direct.values(), key=lambda r: r["module"]),
                        "indirect": sorted(indirect.values(), key=lambda r: (r["levels_up"], r["module"])),
                        "potential": sorted(potential.values(), key=lambda r: r["module"]),
                        "unaffected": unaffected,
                        "unknown": [{"module": m, "why": w} for m, w in sorted(unknown.items())]},
            "bands": bands, "global_unknown": global_unknown, "objectives": objectives, "tests": tests,
            "history": {"previously_failing_relevant_tests": prev_failing, "flaky_tests": flaky,
                        "failures_at_revisions_that_changed_these_modules": hist_regs[:20],
                        "note": "a failure recorded after an earlier change to the same module is a temporal "
                                "association; it is used to raise priority, never as proof of cause"},
            "evidence_still_applicable": {"tests": applicable,
                                          "condition": "their earlier results stand only if the cache identity of "
                                                       "each execution still matches (see cache.py)"},
            "gaps": gaps, "uncertainty": uncertainty}
