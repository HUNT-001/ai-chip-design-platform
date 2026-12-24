"""The revision-specific readiness dossier: machine-readable JSON and a Markdown report.

The dossier is built from one assessment and nothing else, so it cannot say anything the
records do not.  ``verify`` rebuilds the assessment from the same inputs and compares the
digests, then re-checks every record digest and artifact the dossier cites.
"""
from __future__ import annotations

from typing import Any, Dict, List

from . import assess as AS
from . import policy as PO

SCHEMA = "ava-readiness-dossier/1.0"


def build(a: Dict[str, Any], *, reproduce: List[str], toolchain: Dict[str, Any]) -> Dict[str, Any]:
    t = a["inputs"]["target"]
    tests = a["tests"]
    used = sorted({e for v in tests.values() for e in v["executions"]})
    ex = a.get("executions_detail") or {}
    d = {
        "schema": SCHEMA, "design": a["design"],
        "identity": {"commit": t["commit"], "dirty_design_files": t["dirty_design_files"],
                     "dirty_paths": t["dirty_paths"], "design_sources": t["design_sources"],
                     "policy": a["inputs"]["policy"], "toolchain": toolchain},
        "plan": {"requirements": {r: {"mapping": v["mapping"], "mandatory": v["mandatory"], "objectives":
                                      list(v["objectives"]), "criticality": v["criticality"]}
                                  for r, v in a["requirements"].items()},
                 "mandatory_tests": a["mandatory_tests"], "tests": sorted(tests),
                 "properties": sorted(a["properties"]), "campaigns": a["campaigns"]},
        "results": {"tests": {k: v["state"] for k, v in tests.items()},
                    "executed": sorted(k for k, v in tests.items() if v["state"] not in ("NOT_EXECUTED", "STALE")),
                    "failed": sorted(k for k, v in tests.items() if v["state"] == "FAIL"),
                    "incomplete": sorted(k for k, v in tests.items() if v["state"] in
                                         ("NO_VERDICT", "EVIDENCE_INCOMPLETE", "EVIDENCE_INVALID", "BLOCKED")),
                    "not_executed": sorted(k for k, v in tests.items() if v["state"] == "NOT_EXECUTED"),
                    "formal": {p: v["result"] for p, v in a["properties"].items()},
                    "coverage": [{k: o[k] for k in ("observation_id", "module", "coverage_type", "numerator",
                                                    "denominator", "percentage", "unit", "integrity", "fresh",
                                                    "execution_ids", "tool_version")}
                                 for o in a["coverage"]["observations"]],
                    "coverage_availability": a["coverage"]["availability"],
                    "mutation": a.get("mutation")},
        "evidence": {"executions": {e: {"record_digest": a["inputs"]["records"].get(e),
                                        "freshness": a["freshness"].get(e, {}).get("state"),
                                        **(ex.get(e) or {})} for e in used},
                     "stale": {e: v for e, v in a["freshness"].items() if v["state"] != "FRESH"},
                     "problems": a["evidence_problems"], "reproduce": reproduce},
        "closure": {"open_gaps": [g for g in a["gaps"] if not g["waived"]],
                    "waived_gaps": [g for g in a["gaps"] if g["waived"]],
                    "blocked_objectives": sorted(o for o, v in a["objectives"].items() if v["state"] == "BLOCKED"),
                    "waivers": a["waivers"], "plan": a["closure_plan"]},
        "assessment": {"readiness": a["readiness"], "gates": a["gates"], "policy": a["inputs"]["policy"],
                       "approvals": [], "property_findings": a["property_findings"],
                       "not_implemented": a["formal_not_implemented"],
                       "limitations": limitations(a)},
        "assessment_digest": a["assessment_digest"], "inputs_digest": a["inputs_digest"],
    }
    d["dossier_digest"] = PO.digest(d)
    return d


def limitations(a: Dict[str, Any]) -> List[str]:
    out = ["Not claimed: " + ", ".join(PO.NOT_CLAIMED) + "."]
    nm = sorted({t for m in a["coverage"]["availability"].values() for t, s in m.items() if s == "NOT_MEASURED"})
    if nm:
        out.append("Coverage types not measured for at least one module: " + ", ".join(nm) + ".")
    out.append("Formal: " + ", ".join(a["formal_not_implemented"]) + " are not implemented.")
    out.append("Waiver names are recorded claims; no identity provider authenticates them.")
    out.append("Requirements and objectives are what the requirement file and catalog state; the engine cannot "
               "tell whether they are the right ones for the design.")
    return out


def verify(d: Dict[str, Any], rebuilt: Dict[str, Any]) -> Dict[str, Any]:
    """Compare a stored dossier with a fresh assessment of the same inputs."""
    probs = []
    if d.get("dossier_digest") != PO.digest({k: v for k, v in d.items() if k != "dossier_digest"}):
        probs.append("the dossier does not match its own digest (edited after it was built)")
    if rebuilt["inputs_digest"] != d["inputs_digest"]:
        probs.append("the inputs have changed since the dossier was built")
    if rebuilt["assessment_digest"] != d["assessment_digest"]:
        probs.append("re-assessing the same inputs gives a different assessment")
    if rebuilt["evidence_problems"]:
        probs.append(f"{len(rebuilt['evidence_problems'])} cited record(s) or artifact(s) are missing or changed")
    if rebuilt["readiness"]["state"] != d["assessment"]["readiness"]["state"]:
        probs.append(f"readiness is now {rebuilt['readiness']['state']}, the dossier says "
                     f"{d['assessment']['readiness']['state']}")
    return {"ok": not probs, "problems": probs, "evidence_problems": rebuilt["evidence_problems"]}


def markdown(d: Dict[str, Any]) -> str:
    r = d["assessment"]["readiness"]
    i = d["identity"]
    L = [f"# Readiness dossier: {d['design']} at {str(i['commit'])[:12]}", "",
         f"**State: {r['state']}** under policy {i['policy']['id']} {i['policy']['version']}. {r['rationale']}.", "",
         "This is an RTL verification readiness assessment. It is not " + ", ".join(PO.NOT_CLAIMED) + ".", "",
         f"Design files dirty: {i['dirty_design_files']}. Dossier digest `{d['dossier_digest'][:16]}`, "
         f"inputs `{d['inputs_digest'][:16]}`.", "", "## Gates", "", "| Gate | Kind | Outcome | Why |",
         "|---|---|---|---|"]
    for g in d["assessment"]["gates"]:
        L.append(f"| {g['gate_id']} | {g['kind']} | {g['outcome']} | {g['rationale']} |")
    L += ["", "## Requirements", "", "| Requirement | Mandatory | Mapping | Objectives |", "|---|---|---|---|"]
    for rid, v in sorted(d["plan"]["requirements"].items()):
        L.append(f"| {rid} | {v['mandatory']} | {v['mapping']} | " +
                 ", ".join(f"{o}" for o in v["objectives"]) + " |")
    L += ["", "## Tests on this revision", ""]
    for t, s in sorted(d["results"]["tests"].items()):
        L.append(f"- {t}: {s}")
    L += ["", "## Formal properties", ""]
    for p, s in sorted(d["results"]["formal"].items()):
        L.append(f"- `{p}`: {s}")
    L += ["", "## Coverage (each type separately; never averaged)", ""]
    if not d["results"]["coverage"]:
        L.append("- No coverage was measured.")
    for o in d["results"]["coverage"]:
        L.append(f"- {o['module']} {o['coverage_type']}: {o['numerator']}/{o['denominator']} "
                 f"({o['percentage']}%) {o['unit']}, {o['integrity']}, from {len(o['execution_ids'])} run(s)")
    L += ["", f"## Open gaps ({len(d['closure']['open_gaps'])})", ""]
    for g in d["closure"]["open_gaps"][:40]:
        L.append(f"- {g['gap_id']} {g['class']} [{g['severity']}{', mandatory' if g['mandatory'] else ''}] "
                 f"{g['subject']}: {g['why']}")
    if len(d["closure"]["open_gaps"]) > 40:
        L.append(f"- ... {len(d['closure']['open_gaps']) - 40} more in the JSON dossier")
    L += ["", f"## Waived gaps ({len(d['closure']['waived_gaps'])}), not verified", ""]
    for g in d["closure"]["waived_gaps"]:
        L.append(f"- {g['gap_id']} {g['class']} {g['subject']}: waivers {', '.join(g['waivers'])}")
    p = d["closure"]["plan"]
    L += ["", "## Closure plan", "", f"Runnable tests: {', '.join(p['run_tests']) or 'none'} "
          f"(about {p['estimated_s']} s). Protected actions: {len(p['protected_actions'])}. "
          f"Manual actions: {len(p['manual_actions'])}.", "", "## Limitations", ""]
    L += [f"- {x}" for x in d["assessment"]["limitations"]]
    L += ["", "## Reproduce", ""] + [f"    {c}" for c in d["evidence"]["reproduce"]]
    return "\n".join(L) + "\n"
