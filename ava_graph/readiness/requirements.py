"""Design requirements and their link to verification objectives.

A requirement file (``ava-requirements/1.0``) sits beside a Day 15 catalog::

    {"schema": "ava-requirements/1.0", "design": "minicore", "catalog": "phase15/catalog.json",
     "source": "where the requirements come from",
     "requirements": [{"id": "REQ-FIFO-01", "title": "...", "statement": "...",
                       "spec_section": "...", "criticality": "critical|high|normal|low",
                       "mandatory": true, "objectives": ["mc.fifo.order", ...],
                       "modules": ["mc_fifo"]}]}

A requirement names objectives; it never names tests.  Tests reach a requirement
only through the catalog's ``verifies`` links, so a requirement is never verified
because a test with a similar name passed.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List

SCHEMA = "ava-requirements/1.0"
REQ_ID = re.compile(r"^REQ-[A-Z0-9-]{1,40}$")
CRITICALITY = ("critical", "high", "normal", "low")
MAPPING_STATES = ("MAPPED", "PARTIALLY_MAPPED", "UNMAPPED")


class RequirementError(ValueError):
    pass


def load(path: Path) -> Dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def validate(reqs: Any, catalog: Dict[str, Any]) -> List[str]:
    """Problems with the requirement file.  Naming an objective the catalog lacks is not an error:
    it is a mapping gap and is reported as PARTIALLY_MAPPED, so the file can say what is missing."""
    errs: List[str] = []
    if not isinstance(reqs, dict) or reqs.get("schema") != SCHEMA:
        return [f"schema must be {SCHEMA}"]
    if reqs.get("design") != (catalog.get("design") or {}).get("name"):
        errs.append(f"design {reqs.get('design')!r} is not the catalog's design")
    ids = []
    mods = {m for o in catalog.get("objectives") or [] for m in o.get("modules") or []}
    for r in reqs.get("requirements") or []:
        rid = r.get("id") if isinstance(r, dict) else None
        if not isinstance(rid, str) or not REQ_ID.match(rid):
            errs.append(f"requirement {r!r}: id must match {REQ_ID.pattern}")
            continue
        ids.append(rid)
        if not r.get("statement"):
            errs.append(f"{rid}: needs a statement")
        if r.get("criticality", "normal") not in CRITICALITY:
            errs.append(f"{rid}: criticality must be one of {CRITICALITY}")
        if not isinstance(r.get("objectives", []), list):
            errs.append(f"{rid}: objectives must be a list")
        for m in r.get("modules") or []:
            if m not in mods:
                errs.append(f"{rid}: module {m!r} is not named by any catalog objective")
    if len(ids) != len(set(ids)):
        errs.append("requirement ids must be unique")
    if not ids:
        errs.append("at least one requirement")
    return errs


def mapping(reqs: Dict[str, Any], catalog: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """req id -> mapping state, the objectives that exist, the ones that do not, and the tests that
    verify each existing objective (from the catalog's verifies links only)."""
    objs = {o["id"]: o for o in catalog.get("objectives") or []}
    vt: Dict[str, List[str]] = {}
    for t in catalog.get("tests") or []:
        for v in t.get("verifies") or []:
            vt.setdefault(v["objective"], []).append(t["id"])
    out = {}
    for r in reqs.get("requirements") or []:
        want = list(r.get("objectives") or [])
        have = [o for o in want if o in objs]
        missing = [o for o in want if o not in objs]
        untested = [o for o in have if not vt.get(o)]
        if not want or not have:
            st = "UNMAPPED"
        elif missing or untested:
            st = "PARTIALLY_MAPPED"
        else:
            st = "MAPPED"
        mods = sorted(set(r.get("modules") or []) | {m for o in have for m in objs[o].get("modules") or []})
        out[r["id"]] = {"state": st, "objectives": have, "missing_objectives": missing,
                        "untested_objectives": untested, "modules": mods,
                        "tests": {o: sorted(vt.get(o) or []) for o in have}}
    return out


def by_id(reqs: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {r["id"]: r for r in reqs.get("requirements") or []}
