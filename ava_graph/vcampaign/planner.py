"""From a validated spec to a plan the Day 8 scheduler runs unchanged.

The plan is an ``ava-campaign-plan/1.0`` document with the fields the
scheduler reads (``selected_tests`` with ``requires`` and ``resources``,
``resource_requirements.pool``, ``execution_constraints``,
``estimated_duration``) plus the verification-campaign fields
(``vcampaign``: the spec digest, the objectives, the waves of the DAG, the
tools each stage needs and whether each is available now).  A stage is a
scheduler "test"; one repeat each; no adaptive rounds.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any, Callable, Dict, List, Optional

from ava_evidence import manifest as M

from . import spec as SP
from . import stages as ST
from . import tools as T

PLAN_SCHEMA = "ava-campaign-plan/1.0"


def spec_digest(spec: Dict[str, Any]) -> str:
    return hashlib.sha256(M.canonical_json(spec)).hexdigest()


def waves(spec: Dict[str, Any]) -> List[List[str]]:
    req = {s["id"]: list(s.get("requires") or []) for s in spec["stages"]}
    left, done, out = set(req), set(), []
    while left:
        w = sorted(t for t in left if all(r in done for r in req[t]))
        if not w:
            raise SP.SpecError("dependency cycle")
        out.append(w)
        done |= set(w)
        left -= set(w)
    return out


def plan(spec: Dict[str, Any], probe: Callable[[str], Dict[str, Any]] = T.probe,
         nonce: Optional[str] = None) -> Dict[str, Any]:
    errs = SP.validate(spec)
    if errs:
        raise SP.SpecError("; ".join(errs))
    digest = spec_digest(spec)
    nonce = nonce or uuid.uuid4().hex
    cid = "CP-" + hashlib.sha256(f"{digest}:{nonce}".encode()).hexdigest()[:12]
    lim = spec.get("limits") or {}
    cpu = int(lim.get("cpu", 2))
    needed = sorted({t for s in spec["stages"] for t in ST.KINDS[s["kind"]]["tools"]})
    probes = {n: probe(n) for n in needed}
    selected = []
    for s in spec["stages"]:
        kind = ST.KINDS[s["kind"]]
        selected.append({
            "test": s["id"], "requires": list(s.get("requires") or []), "resources": {"cpu": 1},
            "repeats": 1, "seed": s.get("seed") or 1, "config": None, "priority": "high",
            "runner": "eda-local", "kind": s["kind"], "check": s.get("check"),
            "objectives": list(s.get("objectives") or []), "why": s.get("why") or "",
            "tools": {n: probes[n].get("version") for n in kind["tools"]},
            "tools_available": all(probes[n].get("version") for n in kind["tools"]),
            "timeout_s": s.get("timeout_s", 300)})
    unavailable = sorted({n for n, p in probes.items() if p.get("version") is None})
    return {
        "schema": PLAN_SCHEMA, "campaign_id": cid, "state": "PLANNED",
        "objective": {"kind": "verification_campaign", "name": spec.get("name"),
                      "design": spec["design"]["name"]},
        "selected_tests": selected, "excluded_tests": [],
        "dependencies": [{"test": s["test"], "requires": s["requires"]} for s in selected if s["requires"]],
        "estimated_duration": {"sequential_s": None, "parallel_s": None, "lower_bound": True,
                               "basis": "no estimate: real tool stages have no measured history here",
                               "measured_duration_s": None},
        "resource_requirements": {"pool": {"cpu": cpu}, "per_test": {s["test"]: {"cpu": 1} for s in selected}},
        "execution_constraints": {"approval_required": True, "max_parallel": int(lim.get("workers", 2)),
                                  "runners": ["eda-local"], "retries_on_error": int(lim.get("retries_on_error", 0)),
                                  "retry_policy": "only stages that ended without a verdict are retried"},
        "vcampaign": {"spec_sha256": digest, "nonce": nonce, "design": spec["design"],
                      "objectives": spec["objectives"], "waves": waves(spec),
                      "tools": {n: {k: p.get(k) for k in ("version", "unavailable")} for n, p in probes.items()},
                      "unavailable_tools": unavailable,
                      "warnings": [f"{n} is not available here: its stages will be recorded as not run"
                                   for n in unavailable]},
        "executed": False, "note": "a plan is not a campaign result: nothing has run",
    }


def plan_json(p: Dict[str, Any]) -> str:
    return json.dumps(p, indent=1, sort_keys=True)
