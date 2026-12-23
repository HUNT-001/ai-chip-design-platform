"""The verification campaign document, its validation and its state machine.

A spec (``ava-vcampaign/1.0``) names one design, the objectives the campaign
is meant to settle, and the stages (tool runs) that address them::

    {"schema": "ava-vcampaign/1.0", "name": "...",
     "design": {"name": "alu", "sources": ["phase3/rtl/alu.sv"], "params": {"INJECT_BUG": 0}},
     "objectives": [{"id": "...", "claim": "...", "required": true,
                     "needs": "any_strength" | "exhaustive"}],
     "stages": [{"id": "...", "kind": "<stages.KINDS>", "check": "<what is compared>",
                 "objectives": ["..."], "requires": ["..."], "args": {...},
                 "seed": 1, "timeout_s": 300, "why": "selection rationale"}],
     "limits": {"workers": 2, "cpu": 2, "retries_on_error": 0}}

Campaign states (``vstate``):

    CREATED -> VALIDATED -> PLANNED -> QUEUED -> RUNNING -> ANALYZING -> <final>

    final: COMPLETED | PARTIALLY_COMPLETED | FAILED | CANCELLED | TIMED_OUT | INCOMPLETE
    INVALID: a spec that fails validation stops at CREATED -> INVALID and never runs

PLANNED .. RUNNING mirror the Day 8 scheduler's PLANNED/APPROVED, QUEUED and
STARTED.  The final state is decided after analysis, by ``final_state``:
COMPLETED means every required objective was *addressed* (every stage that
addresses it reached a verdict and its evidence is not invalid).  It says
nothing about whether the design passed; that is the assessment's job.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from . import stages as ST
from ..eda import config as CFG

SCHEMA = "ava-vcampaign/1.0"
STAGE_ID = re.compile(r"^[a-z][a-z0-9-]{1,39}$")
OBJ_ID = re.compile(r"^[a-z][a-z0-9.-]{1,59}$")
SAFE_PATH = re.compile(r"^[A-Za-z0-9_./-]{1,200}$")
NEEDS = ("any_strength", "exhaustive")

VSTATES = ("CREATED", "VALIDATED", "PLANNED", "QUEUED", "RUNNING", "ANALYZING",
           "COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT", "INCOMPLETE", "INVALID")
FINAL = ("COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT", "INCOMPLETE", "INVALID")
VTRANSITIONS = {
    "CREATED": {"VALIDATED", "INVALID"},
    "VALIDATED": {"PLANNED", "INVALID"},
    "PLANNED": {"QUEUED", "CANCELLED"},
    "QUEUED": {"RUNNING", "CANCELLED", "FAILED"},
    "RUNNING": {"ANALYZING", "CANCELLED", "FAILED"},
    "ANALYZING": set(FINAL) - {"INVALID"} | {"INVALID"},
}


class SpecError(ValueError):
    pass


def check_transition(cur: str, nxt: str) -> None:
    if nxt not in VTRANSITIONS.get(cur, set()):
        raise SpecError(f"campaign state {cur} -> {nxt} is not allowed")


def _safe_paths(paths: Any, where: str, errs: List[str]) -> None:
    if not isinstance(paths, list) or not paths:
        errs.append(f"{where}: a non-empty list of repository paths")
        return
    for p in paths:
        if not isinstance(p, str) or not SAFE_PATH.match(p) or ".." in p.split("/") or p.startswith("/"):
            errs.append(f"{where}: {p!r} is not a safe repository-relative path")


def validate(spec: Any) -> List[str]:
    """Every problem with ``spec``; an empty list means it may be planned."""
    errs: List[str] = []
    if not isinstance(spec, dict):
        return ["the spec is not an object"]
    if spec.get("schema") != SCHEMA:
        errs.append(f"schema must be {SCHEMA}")
    d = spec.get("design")
    if not isinstance(d, dict) or not isinstance(d.get("name"), str):
        errs.append("design: an object with a name")
    else:
        _safe_paths(d.get("sources"), "design.sources", errs)
    objs = spec.get("objectives")
    oids: List[str] = []
    if not isinstance(objs, list) or not objs:
        errs.append("objectives: at least one")
        objs = []
    for o in objs:
        if not isinstance(o, dict) or not OBJ_ID.match(str(o.get("id", ""))):
            errs.append(f"objective {o!r}: needs an id matching {OBJ_ID.pattern}")
            continue
        if o.get("needs", "any_strength") not in NEEDS:
            errs.append(f"objective {o['id']}: needs must be one of {NEEDS}")
        if not o.get("claim"):
            errs.append(f"objective {o['id']}: needs a claim (what it would settle)")
        oids.append(o["id"])
    if len(set(oids)) != len(oids):
        errs.append("objective ids must be unique")
    sts = spec.get("stages")
    if not isinstance(sts, list) or not sts:
        return errs + ["stages: at least one"]
    ids = [s.get("id") for s in sts if isinstance(s, dict)]
    if len(set(ids)) != len(ids):
        errs.append("stage ids must be unique (each stage gets its own work directory)")
    by_id = {s.get("id"): s for s in sts if isinstance(s, dict)}
    addressed = set()
    for s in sts:
        if not isinstance(s, dict) or not STAGE_ID.match(str(s.get("id", ""))):
            errs.append(f"stage {s!r}: needs an id matching {STAGE_ID.pattern}")
            continue
        sid = s["id"]
        if s.get("kind") not in ST.KINDS:
            errs.append(f"stage {sid}: unknown kind {s.get('kind')!r}")
            continue
        a = s.get("args") or {}
        errs.extend(f"stage {sid}: {e}" for e in CFG.check_args(s["kind"], a))
        for k in ST.REQUIRED_ARGS[s["kind"]]:
            if k not in a:
                errs.append(f"stage {sid}: args.{k} is required for {s['kind']}")
        if "sources" in a:
            _safe_paths(a["sources"], f"stage {sid} args.sources", errs)
        for k in ("test_dir", "test_module", "top"):
            if k in a and not SAFE_PATH.match(str(a[k])):
                errs.append(f"stage {sid}: args.{k} is not a safe name")
        if s["kind"] in ("verilator_run", "cocotb_test"):
            seed = s.get("seed")
            if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
                errs.append(f"stage {sid}: a random-stimulus stage needs an integer seed >= 0")
        if s["kind"] == "formal" and a.get("mode") not in ("bmc", "prove"):
            errs.append(f"stage {sid}: formal mode must be bmc or prove")
        for r in s.get("requires") or []:
            if r not in by_id:
                errs.append(f"stage {sid}: requires unknown stage {r!r}")
        for up_kind in ST.KINDS[s["kind"]]["consumes"]:
            ups = [r for r in s.get("requires") or [] if (by_id.get(r) or {}).get("kind") == up_kind]
            if len(ups) != 1:
                errs.append(f"stage {sid}: needs exactly one {up_kind} stage in requires")
        for o in s.get("objectives") or []:
            if o not in oids:
                errs.append(f"stage {sid}: addresses unknown objective {o!r}")
            addressed.add(o)
        if ST.KINDS[s["kind"]]["role"] != "build" and not s.get("check"):
            errs.append(f"stage {sid}: needs a check (what its verdict is about)")
        t = s.get("timeout_s", 300)
        if not isinstance(t, (int, float)) or not 1 <= t <= 7200:
            errs.append(f"stage {sid}: timeout_s must be 1..7200")
    for o in oids:
        if o not in addressed:
            errs.append(f"objective {o}: no stage addresses it")
    try:
        cycle = find_cycle({s["id"]: list(s.get("requires") or []) for s in sts if isinstance(s, dict) and "id" in s})
    except KeyError:
        cycle = None
    if cycle:
        errs.append("dependency cycle: " + " -> ".join(cycle))
    lim = spec.get("limits") or {}
    for k in ("workers", "cpu"):
        if k in lim and (not isinstance(lim[k], int) or not 1 <= lim[k] <= 64):
            errs.append(f"limits.{k} must be 1..64")
    return errs


def find_cycle(requires: Dict[str, List[str]]) -> Optional[List[str]]:
    """One dependency cycle as a path, or None (iterative DFS, white/grey/black)."""
    colour: Dict[str, int] = {}
    for root in sorted(requires):
        if colour.get(root):
            continue
        stack = [(root, iter(requires.get(root, [])))]
        path = [root]
        colour[root] = 1
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                colour[node] = 2
                stack.pop()
                path.pop()
                continue
            if nxt not in requires:
                continue
            if colour.get(nxt) == 1:
                return path[path.index(nxt):] + [nxt]
            if not colour.get(nxt):
                colour[nxt] = 1
                stack.append((nxt, iter(requires.get(nxt, []))))
                path.append(nxt)
    return None


def stages_for(spec: Dict[str, Any], objective: str) -> List[Dict[str, Any]]:
    return [s for s in spec["stages"] if objective in (s.get("objectives") or [])]
