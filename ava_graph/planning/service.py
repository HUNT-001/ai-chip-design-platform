"""One call from two revisions to an explained plan, and the Forge view of it.

    b = plan_change(repo, "base-sha", "target-sha", "phase15/catalog.json", constraints={"budget_s": 60})
    panel = forge_panel(b["plan"], b["impact"], run_report=None)

The catalog is read at the *target* revision; the base catalog is compared to
it so a test whose own definition changed is rerun (rule M9).  Planning reads
git and files only: nothing runs here.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import impact as I
from . import knowledge as K
from . import revdiff as D
from . import risk as RK
from . import select as S


def changed_definitions(base_cat: Optional[Dict[str, Any]], cat: Dict[str, Any]) -> List[str]:
    if not base_cat:
        return []
    old = {t["id"]: t for t in base_cat.get("tests") or []}
    return sorted(t["id"] for t in cat["tests"] if t["id"] in old and
                  json.dumps(old[t["id"]].get("stages"), sort_keys=True) != json.dumps(t.get("stages"), sort_keys=True))


def plan_change(repo: Path, base_rev: str, target_rev: str, catalog_path: str,
                constraints: Optional[Dict[str, Any]] = None, history: Optional[List[Dict[str, Any]]] = None,
                records: Optional[List[Dict[str, Any]]] = None,
                probe: Optional[Callable[[str], Dict[str, Any]]] = None, graph: Any = None,
                base_tree: Optional[D.Tree] = None, target_tree: Optional[D.Tree] = None) -> Dict[str, Any]:
    base = base_tree or D.GitTree(Path(repo), base_rev)
    tgt = target_tree or D.GitTree(Path(repo), target_rev)
    raw = tgt.read(catalog_path)
    if raw is None:
        raise K.CatalogError(f"no {catalog_path} at the target revision")
    cat = json.loads(raw)
    braw = base.read(catalog_path)
    watch = [catalog_path.rsplit("/", 1)[0] + "/"] if "/" in catalog_path else [""]
    d = D.diff(base, tgt, watch)
    roots = cat["design"].get("roots") or watch
    files = {p: tgt.read(p) or "" for p in tgt.paths(roots)}
    model = K.build(cat, files, history=history, records=records)
    imp = I.analyze(d, model)
    rk = RK.assess(imp, model, graph=graph)
    cons = dict(constraints or {})
    if probe is not None and "tools" not in cons:
        names = sorted({x for t in cat["tests"] for x in t.get("tools") or []})
        cons["tools"] = {n: probe(n).get("version") for n in names}
    cons.setdefault("changed_definitions", changed_definitions(json.loads(braw) if braw else None, cat))
    plan = S.select(model, imp, rk, cons)
    return {"diff": d, "model": model, "impact": imp, "risk": rk, "plan": plan, "catalog": cat,
            "base_commit": getattr(base, "commit", None), "target_commit": getattr(tgt, "commit", None)}


def forge_panel(plan: Dict[str, Any], imp: Dict[str, Any], run_report: Optional[Dict[str, Any]] = None,
                full_report: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The comparison Forge shows: full regression vs the optimised campaign.  Estimates stay estimates."""
    def measured(oc: Dict[str, Any]) -> str:
        n = sum(1 for o in oc.values() for b in o["tests"].values() if b == "measured_coverage")
        return f"{n} measured link(s)" if n else "no coverage instrumentation: module-targeted only"

    def actual(rep: Optional[Dict[str, Any]]) -> Any:
        return rep["actual"]["wall_s"] if rep else "not run"

    def ev(rep: Optional[Dict[str, Any]]) -> str:
        return rep["assessment"]["stop"] if rep else "no evidence yet"

    full_oc = plan["full_regression"]["objective_coverage"]
    rows = [
        ["Tests selected", len(plan["full_regression"]["selected"]), len(plan["selected"])],
        ["Mandatory tests", len(plan["full_regression"]["selected"]), len(plan["mandatory"])],
        ["Estimated runtime (s, estimate)", plan["full_regression"]["estimate"]["sequential_s"],
         plan["estimate"]["sequential_s"]],
        ["Actual runtime (s, measured)", actual(full_report), actual(run_report)],
        ["Objectives addressed", sum(o["status"] == "addressed" for o in full_oc.values()),
         sum(o["status"] == "addressed" for o in plan["objective_coverage"].values())],
        ["Measured coverage", measured(full_oc), measured(plan["objective_coverage"])],
        ["Known unresolved risks", len(imp["gaps"]) + len([o for o in full_oc.values() if o["status"] != "addressed"]),
         len(imp["gaps"]) + len(plan["unresolved_objectives"])],
        ["Evidence status", ev(full_report), ev(run_report)],
    ]
    return {"panel": "ava-vplan-compare/1.0", "plan_id": plan["plan_id"], "status": plan["status"],
            "columns": ["Metric", "Full regression", "Optimised campaign"], "rows": rows,
            "mandatory": plan["mandatory"],
            "exclusions": [{"test": d["test"], "rules": d["rules"],
                            "reason": "; ".join(r["detail"] for r in d["reasons"])}
                           for d in plan["decisions"] if d["decision"] == "excluded"],
            "note": "fewer tests is not equal confidence: compare the objectives and unresolved risks rows; "
                    "estimates are not measurements",
            "launch": "after approval, run `python -m ava_graph.planning run` on the runner; the API has no run "
                      "operation (Day 8 rule)"}
