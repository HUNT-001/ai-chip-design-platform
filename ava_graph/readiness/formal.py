"""Property inventory and formal evidence semantics.

The inventory is read from the formal harnesses the catalog's formal stages name.
Immediate and concurrent ``assert``, ``assume`` and ``cover`` statements are found by a
comment- and string-aware scan; a statement inside an `` `ifdef`` / `` `ifndef`` block that
is inactive for the stage's defines is ``DISABLED``.  The catalog's own property names
(``tests[].properties``) are kept beside the scanned statements; they are not linked
line by line, because the catalog does not say which name is which line.

Per-property result (``RESULTS``), from the Day 14 normalized result of the stage that
checked the harness (yosys-smtbmc checks every assertion of a harness together):

    PROVEN                  prove mode, base case and induction passed: every assertion holds
                            for every reachable state, under the harness's assumptions
    BOUNDED_PROVEN          bmc mode passed: no assertion fails within ``depth`` steps; nothing
                            is claimed beyond
    DISPROVEN               a counterexample in prove mode's base case (this assertion)
    BOUNDED_COUNTEREXAMPLE  a counterexample within ``depth`` in bmc mode (this assertion)
    INCONCLUSIVE            the harness failed on another assertion first; this one was not settled
    UNPROVEN                base case held, induction did not close
    NOT_RUN / DISABLED / ERROR / INVALID_CONFIGURATION

Not implemented (reported, never claimed): vacuity detection, assumption consistency
analysis, cover-property reachability (no harness has a cover statement).
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..planning import rtl as R

RESULTS = ("PROVEN", "DISPROVEN", "BOUNDED_PROVEN", "BOUNDED_COUNTEREXAMPLE", "INCONCLUSIVE", "UNPROVEN",
           "NOT_RUN", "DISABLED", "ERROR", "INVALID_CONFIGURATION")
NOT_IMPLEMENTED = ("vacuity detection", "assumption consistency analysis", "cover-property reachability")
_STMT = re.compile(r"\b(assert|assume|cover)\b\s*(property\s*)?\(")
_IFDEF = re.compile(r"^\s*`(ifdef|ifndef|else|endif|elsif)\b\s*(\w+)?")


def scan(text: str, defines: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Every assert/assume/cover statement with its line, kind and whether it is active."""
    clean = R.strip(text).splitlines()
    raw = text.splitlines()
    out = []
    stack: List[bool] = []
    for i, code in enumerate(clean, 1):
        m = _IFDEF.match(raw[i - 1] if i - 1 < len(raw) else "")
        if m:
            d, name = m.group(1), m.group(2)
            if d == "ifdef":
                stack.append(name in defines)
            elif d == "ifndef":
                stack.append(name not in defines)
            elif d in ("else", "elsif") and stack:
                stack[-1] = (not stack[-1]) if d == "else" else (name in defines and not stack[-1])
            elif d == "endif" and stack:
                stack.pop()
            continue
        for s in _STMT.finditer(code):
            out.append({"kind": s.group(1), "concurrent": bool(s.group(2)), "line": i,
                        "text": raw[i - 1].strip()[:160], "active": all(stack)})
    return out


def inventory(catalog: Dict[str, Any], repo: Path, objectives_of_test: Dict[str, List[str]]) -> List[Dict[str, Any]]:
    """One entry per scanned assertion/assumption/cover in every catalog formal harness."""
    rows = []
    rtl = set(catalog["design"]["sources"])
    for t in catalog.get("tests") or []:
        for st in t.get("stages") or []:
            if st.get("kind") != "formal":
                continue
            a = st.get("args") or {}
            for src in a.get("sources") or []:
                if src in rtl:
                    continue
                f = Path(repo) / src
                if not f.is_file():
                    continue
                text = f.read_text(encoding="utf-8", errors="replace")
                for s in scan(text, a.get("defines") or {}):
                    pid = f"{src}:{s['line']}"
                    rows.append({"property_id": pid, "harness": src, "top": a.get("top"), "test": t["id"],
                                 "stage": st["id"], "kind": s["kind"], "concurrent": s["concurrent"],
                                 "line": s["line"], "text": s["text"], "active": s["active"],
                                 "mode": a.get("mode"), "depth": a.get("depth"), "solver": a.get("solver", "z3"),
                                 "objectives": sorted(set(st.get("objectives") or objectives_of_test.get(t["id"], []))),
                                 "dut_top": t.get("dut_top"), "catalog_names": list(t.get("properties") or []),
                                 "harness_sha256": hashlib.sha256(text.encode()).hexdigest()})
    return rows


def _failed_here(res: Dict[str, Any], prop: Dict[str, Any]) -> bool:
    for f in (res.get("tool_specific") or {}).get("failed_assertions") or []:
        m = re.search(r":(\d+)(?:\.\d+)?", f.split(":", 1)[1] if ":" in f else f)
        if Path(prop["harness"]).name in f and m and int(m.group(1)) == prop["line"]:
            return True
    return False


def property_result(prop: Dict[str, Any], res: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if prop["kind"] != "assert":
        role = "assumption: constrains the proof, is not checked" if prop["kind"] == "assume" else \
            "cover: reachability not checked by this flow"
        return {"result": "NOT_RUN" if prop["active"] else "DISABLED", "why": role}
    if not prop["active"]:
        return {"result": "DISABLED", "why": "inside an inactive `ifdef block for this stage's defines"}
    if res is None:
        return {"result": "NOT_RUN", "why": "no fresh, valid result of the stage that checks this harness"}
    c, mode, depth = res["classification"], (res.get("tool_specific") or {}).get("mode"), \
        (res.get("tool_specific") or {}).get("depth")
    if c == "PASS" and res.get("strength") == "exhaustive":
        return {"result": "PROVEN", "why": f"k-induction closed (depth {depth}); holds under the harness's assumptions"}
    if c == "PASS":
        return {"result": "BOUNDED_PROVEN", "bound": depth, "why": f"no failure within {depth} steps; nothing beyond"}
    if c == "FAIL":
        if _failed_here(res, prop):
            return {"result": "DISPROVEN" if mode == "prove" else "BOUNDED_COUNTEREXAMPLE", "bound": depth,
                    "why": "the solver's counterexample violates this assertion"}
        if not (res.get("tool_specific") or {}).get("failed_assertions"):
            return {"result": "INCONCLUSIVE", "why": "the harness failed but the log names no assertion"}
        return {"result": "INCONCLUSIVE", "why": "the harness failed on another assertion; this one was not settled"}
    if c == "UNPROVEN":
        return {"result": "UNPROVEN", "bound": depth, "why": "base case held, induction did not close"}
    if c in ("INVALID",):
        return {"result": "INVALID_CONFIGURATION", "why": res.get("reason") or "invalid result"}
    if c in ("NOT_RUN", "CANCELLED", "SKIPPED"):
        return {"result": "NOT_RUN", "why": res.get("reason") or c}
    return {"result": "ERROR", "why": res.get("reason") or c}


def quality(inv: List[Dict[str, Any]], results: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Findings about the property set (only those this module can actually establish)."""
    out = []
    harnesses = sorted({p["harness"] for p in inv})
    for h in harnesses:
        ps = [p for p in inv if p["harness"] == h]
        if not any(p["kind"] == "cover" for p in ps):
            out.append({"finding": "NO_COVER_PROPERTIES", "harness": h,
                        "why": "no cover statement, so reachability of the asserted behaviour is not checked"})
        asserts = [p for p in ps if p["kind"] == "assert"]
        names = ps[0]["catalog_names"] if ps else []
        if names and len(names) != len(asserts):
            out.append({"finding": "CATALOG_NAMES_DO_NOT_MATCH_STATEMENTS", "harness": h,
                        "why": f"catalog names {len(names)} properties, the harness has {len(asserts)} assert statements"})
        n_assume = sum(1 for p in ps if p["kind"] == "assume" and p["active"])
        if n_assume:
            out.append({"finding": "CONDITIONAL_ON_ASSUMPTIONS", "harness": h,
                        "why": f"{n_assume} active assume statement(s); a proof holds only under them"})
    for pid, r in sorted(results.items()):
        if r["result"] == "DISABLED":
            out.append({"finding": "ASSERTION_DISABLED", "property_id": pid, "why": r["why"]})
    return out
