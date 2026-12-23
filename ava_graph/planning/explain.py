"""The planning report an RTL verification engineer audits: one Markdown page per plan.

    text = report(plan, impact, risk, run_report=None, reuse=None)

Sections follow the Day 15 brief (target and baseline, changes, affected
modules and objectives, risk, mandatory and optional tests, exclusions,
estimate, tools, reuse, gaps, uncertainty, expansion triggers).  Every
number is copied from the plan, impact or risk document; nothing is computed
here, so the report cannot disagree with the data it explains.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


def _row(cells: List[Any]) -> str:
    return "| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in cells) + " |"


def report(plan: Dict[str, Any], imp: Dict[str, Any], rk: Dict[str, Any],
           run: Optional[Dict[str, Any]] = None) -> str:
    L: List[str] = [f"# Verification plan {plan['plan_id']}", ""]
    L += [f"- Baseline: `{plan['base']}`", f"- Target: `{plan['target']}`",
          f"- Plan status: **{plan['status']}**" + (f" ({'; '.join(plan['status_reasons'])})"
                                                   if plan["status_reasons"] else ""),
          f"- Tests: {plan['reduction']['tests']} selected ({len(plan['mandatory'])} mandatory)", ""]
    L += ["## 1. Detected changes", "", _row(["File", "Status", "Category", "Classes"]), _row(["---"] * 4)]
    for f in imp["files"]:
        L.append(_row([f["path"], f["status"], f["category"], ", ".join(f.get("classes") or [])]))
    L += ["", "## 2. Affected modules", "", _row(["Module", "Band", "Why", "Confidence"]), _row(["---"] * 4)]
    for band in ("direct", "indirect", "potential", "unknown"):
        for m in imp["modules"][band]:
            L.append(_row([m["module"], band, m.get("reason") or m.get("why"), m.get("confidence", "-")]))
    if imp["modules"]["unaffected"]:
        L.append("")
        L.append("Unaffected (no instantiation path from a changed module): " +
                 ", ".join(u["module"] for u in imp["modules"]["unaffected"]) +
                 ". This holds as far as the RTL reader saw every instantiation.")
    L += ["", "## 3. Affected verification objectives", "",
          _row(["Objective", "Category", "Criticality", "Exposure", "Selected tests", "Status"]), _row(["---"] * 6)]
    for oid, o in sorted(plan["objective_coverage"].items()):
        cat = imp["objectives"][oid]["category"]
        L.append(_row([oid, cat, o["criticality"], o["exposure"],
                       ", ".join(f"{t} ({b})" for t, b in sorted(o["tests"].items())) or "-", o["status"]]))
    L += ["", "## 4. Risk assessment", "",
          "Scores are fixed policy weights for ordering work, not probabilities.", "",
          _row(["Module", "Band", "Score", "Level", "Factors", "Missing information"]), _row(["---"] * 6)]
    for r in rk["modules"]:
        L.append(_row([r["module"], r["band"], r["score"], r["level"],
                       "; ".join(f"{f['id']} {f['name']} +{f['points']} ({f['kind']})" for f in r["factors"]),
                       "; ".join(r["missing_information"]) or "-"]))
    sel = [d for d in plan["decisions"] if d["decision"] != "excluded"]
    exc = [d for d in plan["decisions"] if d["decision"] == "excluded"]
    L += ["", "## 5. Mandatory tests", ""]
    for d in sel:
        if d["mandatory"]:
            L.append(f"- **{d['test']}**: " + "; ".join(f"{r['rule']} {r['detail']}" for r in d["reasons"]))
    L += ["", "## 6. Risk-selected optional tests", ""]
    opt = [d for d in sel if not d["mandatory"]]
    L += [f"- **{d['test']}**: " + "; ".join(f"{r['rule']} {r['detail']}" for r in d["reasons"]) for d in opt] or \
        ["- none"]
    L += ["", "## 7. Excluded tests", "", _row(["Test", "Rule", "Reason", "Alternatives considered"]),
          _row(["---"] * 4)]
    for d in exc:
        L.append(_row([d["test"], ", ".join(d["rules"]), "; ".join(r["detail"] for r in d["reasons"]),
                       ", ".join(d["alternatives_considered"]) or "-"]))
    e, fe = plan["estimate"], plan["full_regression"]["estimate"]
    L += ["", "## 8. Expected runtime (estimates, not measurements)", "",
          f"- Optimised: {e['sequential_s']} s sequential" + (" (lower bound)" if e["lower_bound"] else "") +
          (f"; from catalog hints for {', '.join(e['from_hints'])}" if e["from_hints"] else ""),
          f"- Full regression: {fe['sequential_s']} s sequential" + (" (lower bound)" if fe["lower_bound"] else ""),
          "- Measured runtime is filled in only after execution (section 12)."]
    L += ["", "## 9. Tool availability", ""]
    if plan["tools_unavailable"]:
        L += [f"- {t}: missing {', '.join(m)}" for t, m in sorted(plan["tools_unavailable"].items())]
    else:
        L.append("- every selected test's tools were reported available (or not checked)")
    L += ["", "## 10. Known verification gaps", ""]
    L += [f"- {g.get('module') or g.get('objective')}: {g['gap']}" for g in imp["gaps"]] or ["- none found"]
    L += [f"- unresolved objective in the selection: {o}" for o in plan["unresolved_objectives"]]
    L += ["", "## 11. Uncertainty and assumptions", ""]
    L += [f"- {u}" for u in imp["uncertainty"]] or ["- none recorded"]
    L.append(f"- {plan['coverage_semantics']}")
    L.append(f"- Expected risk reduction: {plan['expected_risk_reduction']['share']} "
             f"({plan['expected_risk_reduction']['meaning']})")
    L += ["", "## 12. Conditions that expand the campaign", ""] + [f"- {x}" for x in plan["expansion_triggers"]]
    if run:
        a = run["assessment"]
        L += ["", "## 13. Execution", "",
              f"- Stop condition: **{a['stop']}** ({a['meaning']})",
              f"- Tests run: {run['actual']['tests_run']}, reused: {run['actual']['tests_reused']}, "
              f"measured wall time: {run['actual']['wall_s']} s, tool time: {run['actual']['tool_s']} s",
              f"- Added by expansion: {', '.join(run['added_by_expansion']) or 'none'}",
              f"- Design correctness: {a['design_correctness']}", "",
              _row(["Round", "Campaign", "Ran", "Reused", "Decisions"]), _row(["---"] * 5)]
        for r in run["rounds"]:
            L.append(_row([r["round"], r["campaign_id"] or "-", ", ".join(r["ran"]) or "-",
                           ", ".join(r["reused"]) or "-",
                           "; ".join(f"{d['rule']} {d['trigger']} -> {', '.join(d.get('add_tests') or d.get('retry') or [])}"
                                     + ("" if d.get("applied", True) else " (not applied)") for d in r["decisions"])
                           or "-"]))
        L += ["", _row(["Objective", "Status", "Failing", "Passing"]), _row(["---"] * 4)]
        for oid, o in sorted(a["objectives"].items()):
            L.append(_row([oid, o["status"], ", ".join(o["failing_tests"]) or "-",
                           ", ".join(o["passing_tests"]) or "-"]))
    L.append("")
    return "\n".join(L)
