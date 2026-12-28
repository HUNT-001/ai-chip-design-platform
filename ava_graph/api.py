"""The graph engine's API: named operations only, with roles, limits and an audit log.

The project has no web framework (``requirements.txt`` lists FastAPI as
"not yet implemented"), and its tools are ``python -m <package>`` commands
that print JSON.  So the API is a transport-neutral service,
``GraphService.handle(token, request) -> response``, with two thin adapters:
the ``python -m ava_graph`` command line and a standard-library WSGI app
(``wsgi_app``) for HTTP.  Neither adds a dependency.

Rules every request goes through:

* **named operations only**: there is no endpoint that runs a query string,
  a traversal pattern or code.  Each operation has a fixed argument schema
* **roles**: ``reader`` can ask questions, ``ingester`` can also add
  records, ``admin`` can also save the graph.  Tokens are stored as sha256
  hashes and compared in constant time; the audit log names a token by the
  first 12 hex characters of its hash, never the token
* **limits**: request size, string lengths, list lengths, a per-request
  traversal budget (nodes visited, depth, results), page size, and a
  per-token request rate
* **pagination**: list results come back a page at a time with ``next_page``
* **audit**: one JSON line per request (time, token id, role, operation,
  the arguments' sha256 and their ids, outcome, duration, nodes visited,
  graph revision); record bodies are never logged
* **errors**: ``{"ok": false, "error": {"code", "message"}}`` with codes
  ``bad_request``, ``unauthorized``, ``forbidden``, ``not_found``,
  ``too_large``, ``limit``, ``rate_limited``, ``conflict``, ``internal``
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import forge
from . import reliability as REL
from . import queries as Q
from . import rootcause as R
from .intel import clusters as IC, explain as IE, history as IH, impact as II
from .intel import investigate as IV, recommend as IR
from .intel import debug as ID, patch as IP
from .ingest import design, git as gitin, records
from .readiness.policy import DEFAULT_POLICY
from .store import GraphStore

ROLES = {"reader": 1, "ingester": 2, "admin": 3}
MAX_REQUEST_BYTES = 4_000_000
MAX_JSON_DEPTH = 32
MAX_BAD_AUTH_PER_MINUTE = 20
ERROR_CLASS = {  # API error codes -> Day 9 failure classes (None: the caller's own error)
    "unauthorized": None, "forbidden": None, "bad_request": None, "too_large": None, "rate_limited": None,
    "not_found": None, "conflict": None, "limit": "analysis_failure", "internal": "analysis_failure",
    "unavailable": "component_unavailable"}
MAX_STR = 256
MAX_LIST = 50
PAGE_SIZE_MAX = 100
DEFAULT_BUDGET = {"max_nodes": 20000, "max_depth": 8, "max_results": 500}


class ApiError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def parse_tokens(tokens: Dict[str, Any]) -> Tuple[Dict[str, str], Dict[str, Optional[str]]]:
    """``{sha256: role}`` or ``{sha256: {"role": r, "name": n}}`` -> (roles, names).  Raises on a bad entry."""
    import re
    roles: Dict[str, str] = {}
    names: Dict[str, Optional[str]] = {}
    for h, v in tokens.items():
        role, name = (v, None) if isinstance(v, str) else ((v or {}).get("role"), (v or {}).get("name"))
        if role not in ROLES:
            raise ValueError(f"unknown role {role!r}")
        if name is not None and not (isinstance(name, str) and re.fullmatch(r"[\w .@'-]{1,80}", name)):
            raise ValueError(f"token holder name {name!r} is not a plain name")
        roles[h], names[h] = role, name
    return roles, names


def _approver(a: Dict[str, Any], field: str = "engineer") -> str:
    """The person making a decision: the authenticated token's holder, never a typed name (#267)."""
    from .intel import patch as LOG
    p = LOG.AUTH.get()
    if not p or not p.get("name"):
        raise ApiError("forbidden", "decisions need a token issued to a named person (a tokens file entry "
                       "with a role and a name); this token names nobody", 403)
    typed = a.get(field)
    if typed is not None and typed != p["name"]:
        raise ApiError("bad_request", f"{field} is taken from the authenticated token ({p['name']}); "
                       "a different name is refused")
    return p["name"]


# ── argument checking ───────────────────────────────────────────────────
def _s(args: Dict[str, Any], name: str, required: bool = True, pattern: Optional[str] = None
       ) -> Optional[str]:
    import re
    v = args.get(name)
    if v is None:
        if required:
            raise ApiError("bad_request", f"{name} is required")
        return None
    if not isinstance(v, str) or not v or len(v) > MAX_STR:
        raise ApiError("bad_request", f"{name} must be a string of 1 to {MAX_STR} characters")
    if pattern and not re.fullmatch(pattern, v):
        raise ApiError("bad_request", f"{name} is not in the expected form")
    return v


def _i(args: Dict[str, Any], name: str, default: int, lo: int, hi: int) -> int:
    v = args.get(name, default)
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ApiError("bad_request", f"{name} must be an integer from {lo} to {hi}")
    return v


NODE_ID = r"[A-Za-z]+:[0-9a-f]{20}"
SHA = r"[0-9a-f]{7,40}"
BASELINES = ("pass", "incomplete", "error")


def _baselines(args) -> Tuple[str, ...]:
    v = args.get("baseline_outcomes", ["pass"])
    if not isinstance(v, list) or not v or not all(x in BASELINES for x in v):
        raise ApiError("bad_request", f"baseline_outcomes must be a list drawn from {list(BASELINES)}")
    return tuple(v)


def _failure(g: GraphStore, args) -> str:
    fid = _s(args, "failure", False, NODE_ID)
    if fid:
        if fid not in g.nodes or g.nodes[fid]["kind"] != "Failure":
            raise ApiError("not_found", "no such failure", 404)
        return fid
    ex = _s(args, "execution_id", True)
    idx = _i(args, "index", 0, 0, 100000)
    fid = g.find("Failure", execution=ex, index=idx)
    if not fid:
        raise ApiError("not_found", "no such failure", 404)
    return fid


# ── the operations ──────────────────────────────────────────────────────
Op = Callable[["GraphService", Dict[str, Any], Q.Budget], Dict[str, Any]]


def op_stats(svc, a, b):
    return {"stats": svc.g.stats(), "revision": svc.g.revision}


def op_execution(svc, a, b):
    ex = _s(a, "execution_id")
    x = svc.g.find("Execution", id=ex)
    if not x:
        raise ApiError("not_found", "no such execution", 404)
    out = Q.evidence_trace(svc.g, ex, b)
    out["failures"] = [Q.failure_brief(svc.g, f) for f in Q.failures_of_execution(svc.g, x)]
    c, _, _ = Q.revision_of(svc.g, x)
    out["commit"] = Q.commit_brief(svc.g, c) if c else None
    return out


def op_failures(svc, a, b):
    return Q.failures_for(svc.g, signature=_s(a, "signature", False, r"[0-9a-f]{12}"),
                          test=_s(a, "test", False), budget=b)


def op_trace(svc, a, b):
    return Q.trace_failure_to_rtl(svc.g, _failure(svc.g, a), b)


def op_correlate(svc, a, b):
    fs = a.get("failures")
    if not isinstance(fs, list) or not 2 <= len(fs) <= MAX_LIST:
        raise ApiError("bad_request", f"failures must be a list of 2 to {MAX_LIST} failure ids")
    for f in fs:
        _s({"f": f}, "f", True, NODE_ID)
    return Q.correlate_failures(svc.g, fs, b, depth=_i(a, "depth", 3, 1, 6))


def op_regression(svc, a, b):
    bl = _baselines(a)                       # check every argument before looking anything up
    return Q.investigate_regression(svc.g, _failure(svc.g, a), bl, b,
                                    max_commits=_i(a, "max_commits", 200, 1, 2000))


def op_module_impact(svc, a, b):
    return Q.module_impact(svc.g, _s(a, "module"), b, depth=_i(a, "depth", 4, 1, 8),
                           repo=_s(a, "repo", False), path=_s(a, "path", False))


def op_commit_impact(svc, a, b):
    sha = _s(a, "commit", True, SHA)
    full = sha
    if len(sha) < 40:
        hits = [c for c in svc.g.of_kind("Commit") if svc.g.nodes[c]["props"]["sha"].startswith(sha)]
        if len(hits) != 1:
            raise ApiError("not_found" if not hits else "bad_request",
                           "no such commit" if not hits else "commit prefix is ambiguous",
                           404 if not hits else 400)
        full = svc.g.nodes[hits[0]]["props"]["sha"]
    return Q.commit_impact(svc.g, full, b, depth=_i(a, "depth", 3, 1, 6))


def op_root_cause(svc, a, b):
    bl = _baselines(a)
    return R.report(svc.g, _failure(svc.g, a), bl, b)


def op_forge_context(svc, a, b):
    return forge.context_for_signature(svc.g, _s(a, "signature", True, r"[0-9a-f]{12}"), b,
                                       _baselines(a))


def op_ingest(svc, a, b):
    """Add one sealed AVA record.  ``run_dir`` names a directory under the
    service's ingest root; artifacts are re-hashed from there."""
    rec = a.get("record")
    if not isinstance(rec, dict):
        raise ApiError("bad_request", "record must be an AVA execution record object")
    if svc.ingest_root is None:
        raise ApiError("forbidden", "this service has no ingest root, so it does not ingest", 403)
    rel = _s(a, "run_dir", True, r"[A-Za-z0-9_.\-/]{1,200}")
    run_dir = (svc.ingest_root / rel).resolve()
    if svc.ingest_root not in run_dir.parents and run_dir != svc.ingest_root:
        raise ApiError("bad_request", "run_dir must be inside the ingest root")
    if not run_dir.is_dir():
        raise ApiError("not_found", "run_dir does not exist", 404)
    res = records.ingest_record(svc.g, rec, bases=run_dir)
    if res.status == "quarantined":
        raise ApiError("bad_request", "record quarantined: " + res.reason)
    if res.status == "conflict":
        raise ApiError("conflict", res.reason, 409)
    out = res.to_dict()
    if res.status == "ingested":
        x = svc.g.find("Execution", id=res.execution_id)
        if svc.repo is not None:
            out["link"] = gitin.link_sources(svc.g, svc.repo, svc.repo_url, [x])
        out["annotate"] = design.annotate_failures(svc.g, svc.g.inn(x, "FAILURE_OCCURS_IN_EXECUTION"))
        svc.persist()
    return out


def op_save(svc, a, b):
    if svc.snapshot is None:
        raise ApiError("forbidden", "this service has no snapshot path", 403)
    svc.g.save(svc.snapshot)
    return {"saved": True, "revision": svc.g.revision}


# ── Day 6: regression intelligence (all readers; nothing here runs a test) ──
RUN = r"[\w.:-]{1,80}"
REPO_PATH = r"[A-Za-z0-9_.\-/]{1,200}"


def _list(a: Dict[str, Any], name: str, pattern: str) -> Optional[List[str]]:
    v = a.get(name)
    if v is None:
        return None
    if not isinstance(v, list) or not 1 <= len(v) <= MAX_LIST:
        raise ApiError("bad_request", f"{name} must be a list of 1 to {MAX_LIST} strings")
    return [_s({"v": x}, "v", True, pattern) for x in v]


def _q(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except Q.QueryError as exc:
        raise ApiError("not_found", str(exc), 404)


def op_compare_campaigns(svc, a, b):
    return IH.compare_campaigns(svc.g, _s(a, "base", True, RUN), _s(a, "new", True, RUN))


def op_compare_revisions(svc, a, b):
    return _q(IH.compare_revisions, svc.g, _s(a, "base", True, SHA), _s(a, "new", True, SHA),
              _s(a, "campaign", False, RUN))


def op_compare_executions(svc, a, b):
    return _q(IH.compare_executions, svc.g, _s(a, "base", True, RUN), _s(a, "new", True, RUN))


def op_regression_events(svc, a, b):
    return {"events": IH.regression_events(svc.g)}


def op_cluster(svc, a, b):
    level = _s(a, "level", False, r"[a-z_]{1,20}") or "normalized"
    fs = _list(a, "failures", NODE_ID)
    return _q(IC.cluster, svc.g, fs, level)


def op_investigate(svc, a, b):
    return IV.investigate(svc.g, _failure(svc.g, a), b)


def _change(a):
    files, mods = _list(a, "files", REPO_PATH), _list(a, "modules", r"[A-Za-z_][\w$]{0,100}")
    commit = _s(a, "commit", False, SHA)
    if not (files or mods or commit):
        raise ApiError("bad_request", "give files, modules or commit")
    return {"files": files, "modules": mods, "commit": commit, "repo": _s(a, "repo", False)}


def op_change_impact(svc, a, b):
    return _q(II.change_impact, svc.g, **_change(a))


def op_recommend(svc, a, b):
    return _q(IR.recommend_tests, svc.g, **_change(a))


def op_explain_execution(svc, a, b):
    doc = _q(IE.explain_execution, svc.g, _s(a, "execution_id", True, RUN))
    if a.get("format") == "markdown":
        doc["markdown"] = IE.render_markdown(doc)
    return doc


def op_explain_signature(svc, a, b):
    doc = IE.explain_signature(svc.g, _s(a, "signature", True, r"[0-9a-f]{12}"))
    if a.get("format") == "markdown":
        doc["markdown"] = IE.render_markdown(doc)
    return doc


# ── Day 7: debugging and patch decisions (no op runs a test or applies a patch) ──
PATCH_ID = r"P-[0-9a-f]{12}"


def op_debug_failure(svc, a, b):
    doc = ID.debug_failure(svc.g, _failure(svc.g, a), b)
    if a.get("format") == "markdown":
        doc["markdown"] = ID.render_markdown(doc)
    return doc


def op_forge_debug_panel(svc, a, b):
    from . import forge
    try:
        return forge.debug_panel(svc.g, _s(a, "signature", True, r"[0-9a-f]{12}"), svc.patch_root, b)
    except forge.ForgeContractError as exc:
        raise ApiError("bad_request", str(exc))


def _patch_dir(svc, a):
    if svc.patch_root is None:
        raise ApiError("forbidden", "this service has no patch root", 403)
    pdir = svc.patch_root / _s(a, "patch_id", True, PATCH_ID)
    if not pdir.is_dir():
        raise ApiError("not_found", "no such patch", 404)
    return pdir


def op_patch_status(svc, a, b):
    pdir = _patch_dir(svc, a)
    try:
        rec = IP.load(pdir)
    except IP.PatchError as exc:
        return {"patch_id": pdir.name, "state": "UNTRUSTED", "problem": str(exc)}
    val = (pdir / "validation.json")
    return {"patch_id": rec["patch_id"], "state": rec["state"], "record": rec,
            "validation": json.loads(val.read_text(encoding="utf-8")) if val.exists() else None,
            "audit": IP.read_log(pdir / "audit.jsonl"), "audit_chain": IP.verify_log(pdir / "audit.jsonl")}


def op_patch_decision(svc, a, b):
    engineer = _approver(a)
    pdir = _patch_dir(svc, a)
    action = _s(a, "action", True, r"approve_validation|accept|reject")
    with svc._lock:
        try:
            state = IP.transition(pdir, engineer, action, {"via": "api", "note": _s(a, "note", False)})
        except IP.PatchError as exc:
            raise ApiError("conflict", str(exc), 409)
    return {"patch_id": pdir.name, "state": state, "pushed": False, "merged": False}


# ── Day 8: campaigns (planning reads the graph; no op executes a campaign) ──
CAMPAIGN_ID = r"CP-[0-9a-f]{12}"


def op_assess_risk(svc, a, b):
    from .campaign import risk as RK
    try:
        return RK.assess(svc.g, files=_list(a, "files", r"[\w./+-]{1,300}"),
                         commit=_s(a, "commit", False, r"[0-9a-f]{4,40}"),
                         modules=_list(a, "modules", r"[\w$]{1,128}"), config_changes=_config(a))
    except Exception as exc:  # noqa: BLE001 - a bad change is the caller's error
        raise ApiError("bad_request", str(exc))


def _config(a):
    c = a.get("config_changes")
    if c is None:
        return None
    if not isinstance(c, dict) or not all(isinstance(k, str) and isinstance(v, dict) for k, v in c.items()):
        raise ApiError("bad_request", "config_changes must map test ids to objects")
    return c


def op_plan_campaign(svc, a, b):
    from .campaign import planner as P
    obj = a.get("objective")
    if not isinstance(obj, dict):
        raise ApiError("bad_request", "objective must be an object")
    cons = a.get("constraints") or {}
    if not isinstance(cons, dict):
        raise ApiError("bad_request", "constraints must be an object")
    try:
        doc = P.plan(svc.g, obj, catalog=svc.campaign_catalog, constraints=cons,
                     source_revision=_s(a, "source_revision", False, r"[0-9a-f]{4,40}"))
    except P.PlanError as exc:
        raise ApiError("bad_request", str(exc))
    if a.get("panel"):
        from . import forge
        doc["forge_panel"] = forge.campaign_panel(doc)
    return doc


def _campaign_dir(svc, a):
    if svc.campaign_root is None:
        raise ApiError("forbidden", "this service has no campaign root", 403)
    cdir = svc.campaign_root / _s(a, "campaign_id", True, CAMPAIGN_ID)
    if not cdir.is_dir():
        raise ApiError("not_found", "no such campaign", 404)
    return cdir


def op_campaign_status(svc, a, b):
    from . import forge
    from .campaign import scheduler as S
    cdir = _campaign_dir(svc, a)
    try:
        st = S.status(cdir)
    except (S.CampaignError, ValueError) as exc:
        return {"campaign_id": cdir.name, "state": "UNTRUSTED", "problem": str(exc)[:300],
                "error_class": "evidence_validation_failure"}
    try:
        return {**st, "forge_panel": forge.campaign_panel(S.load(cdir), st)}
    except Exception as exc:  # noqa: BLE001 - the status stands even if the panel cannot be built
        return {**st, "forge_panel": None,
                "panel_error": {"error_class": "presentation_failure", "error": type(exc).__name__}}


def op_campaign_decision(svc, a, b):
    from .campaign import scheduler as S
    engineer = _approver(a)
    cdir = _campaign_dir(svc, a)
    action = _s(a, "action", True, r"approve|cancel")
    with svc._lock:
        try:
            st = (S.approve(cdir, engineer, allow_external=bool(a.get("allow_external")), note=_s(a, "note", False) or "")
                  if action == "approve" else S.cancel(cdir, engineer, _s(a, "note", False) or ""))
        except S.CampaignError as exc:
            raise ApiError("conflict", str(exc), 409)
    return {"campaign_id": cdir.name, "state": st, "executed": False,
            "note": "approval records the decision; execution is started outside this service"}


def _vcampaign_dir(svc, a):
    cdir = _campaign_dir(svc, a)
    if not (cdir / "vspec.json").is_file():
        raise ApiError("not_found", "not a verification campaign", 404)
    return cdir


def op_vcampaign_plan(svc, a, b):
    """Validate a verification campaign spec and store its plan (Day 14).  Nothing runs."""
    from .vcampaign import orchestrate as VO, spec as VS
    if svc.campaign_root is None:
        raise ApiError("forbidden", "this service has no campaign root", 403)
    spec = a.get("spec")
    if not isinstance(spec, dict):
        raise ApiError("bad_request", "spec must be an object")
    errs = VS.validate(spec)
    if errs:
        raise ApiError("bad_request", "INVALID: " + "; ".join(errs)[:900])
    with svc._lock:
        try:
            cdir = VO.create(svc.campaign_root, spec, actor="ava-api")
        except (VS.SpecError, VO.CampaignError) as exc:
            raise ApiError("conflict", str(exc), 409)
    from .campaign import scheduler as S
    plan = S.load(cdir)
    return {"campaign_id": cdir.name, "vstate": VO.vstate(cdir), "plan": plan, "executed": False}


def op_vcampaign_status(svc, a, b):
    from .vcampaign import forgeview as VF
    return VF.status(_vcampaign_dir(svc, a))


def op_vcampaign_results(svc, a, b):
    from .vcampaign import forgeview as VF, orchestrate as VO
    cdir = _vcampaign_dir(svc, a)
    if not (cdir / "analysis.json").exists():
        raise ApiError("not_found", "the campaign has not been analysed yet", 404)
    try:
        return VF.results(cdir)
    except VO.CampaignError as exc:
        return {"campaign_id": cdir.name, "vstate": "UNTRUSTED", "problem": str(exc)[:300],
                "error_class": "evidence_validation_failure"}


def op_vcampaign_query(svc, a, b):
    """The Day 14 graph questions, by name; the campaign must have been ingested into this graph."""
    from .vcampaign import graphx as GX
    q = _s(a, "question", True, r"tools_for_revision|objectives|recurring_failures|disagreements|"
                                r"weak_evidence|regression_candidates|assessment_support")
    if q == "tools_for_revision":
        return GX.tools_for_revision(svc.g, _s(a, "commit", True, r"[0-9a-f]{40}"))
    if q in ("recurring_failures", "regression_candidates"):
        return {"answer": getattr(GX, q)(svc.g)}
    cid = _s(a, "campaign_id", q != "disagreements", CAMPAIGN_ID)
    if q == "disagreements":
        return {"answer": GX.disagreements(svc.g, cid)}
    if q == "weak_evidence":
        return {"answer": GX.weak_evidence(svc.g, cid)}
    return getattr(GX, q)(svc.g, cid)


def op_health(svc, a, b):
    """What this service depends on and whether each part is usable now (Day 9).

    ``status`` is ``ok`` when every configured part is usable, ``degraded`` when an
    optional part is missing or a campaign is stuck, and the check never raises."""
    import os
    parts: Dict[str, Any] = {"graph": {"ok": True, "revision": svc.g.revision, "nodes": len(svc.g.nodes),
                                        "edges": len(svc.g.edges),
                                        "load_warnings": list(getattr(svc.g, "load_warnings", []))}}

    def _dir(name, path, write):
        if path is None:
            parts[name] = {"ok": None, "configured": False}
            return
        ok = path.is_dir() and os.access(path, os.W_OK if write else os.R_OK)
        parts[name] = {"ok": ok, "configured": True}

    _dir("snapshot_dir", svc.snapshot.parent if svc.snapshot else None, True)
    _dir("ingest_root", svc.ingest_root, False)
    _dir("patch_root", svc.patch_root, True)
    _dir("campaign_root", svc.campaign_root, True)
    if svc.snapshot is not None:
        jp = svc.snapshot.with_name(svc.snapshot.name + ".journal")
        parts["snapshot"] = {"ok": True, "snapshot_bytes": svc.snapshot.stat().st_size if svc.snapshot.exists() else 0,
                             "journal_bytes": jp.stat().st_size if jp.exists() else 0,
                             "unsaved_writes": len(svc.g._journal)}
    stuck, states = [], {}
    if svc.campaign_root is not None and svc.campaign_root.is_dir():
        from .campaign import scheduler as S
        for cdir in sorted(svc.campaign_root.glob("CP-*")):
            try:
                states[S.state(cdir)] = states.get(S.state(cdir), 0) + 1
            except (ValueError, OSError):
                states["UNREADABLE"] = states.get("UNREADABLE", 0) + 1
        stuck = S.stuck(svc.campaign_root)
        parts["campaigns"] = {"ok": not stuck, "by_state": states, "stuck": stuck}
    bad = [k for k, v in parts.items() if v.get("ok") is False]
    return {"status": "ok" if not bad and not parts["graph"]["load_warnings"] else "degraded",
            "failing_parts": bad, "parts": parts, "uptime_s": round(time.time() - svc.started, 1)}


# ── Day 15: risk-aware verification plans (planning reads git; no op executes a plan) ──
VPLAN_ID = r"VP-[0-9a-f]{12}"
SHA = r"[0-9a-f]{7,40}"
CATALOG_PATH = r"[A-Za-z0-9_./-]{1,200}\.json"


def _vplan_root(svc):
    if svc.campaign_root is None:
        raise ApiError("forbidden", "this service has no campaign root", 403)
    return svc.campaign_root / "vplans"


def _vplan_dir(svc, a):
    d = _vplan_root(svc) / _s(a, "plan_id", True, VPLAN_ID)
    if not (d / "plan.json").is_file():
        raise ApiError("not_found", "no such plan", 404)
    return d


def op_vplan_create(svc, a, b):
    """Plan the verification of a revision change (Day 15).  Stores the plan as PLANNED; nothing runs."""
    from .planning import engine as PE, knowledge as PK, service as PS
    if svc.repo is None:
        raise ApiError("forbidden", "this service has no repository", 403)
    cons = {}
    if a.get("budget_s") is not None:
        if not isinstance(a["budget_s"], (int, float)) or a["budget_s"] <= 0:
            raise ApiError("bad_request", "budget_s must be a positive number")
        cons["budget_s"] = float(a["budget_s"])
    cons["mandatory"] = _list(a, "mandatory", r"[\w.-]{1,80}") or []
    cons["release"] = bool(a.get("release"))
    root = _vplan_root(svc)
    try:
        hist = PK.load_history(root / "history.jsonl")
        bun = PS.plan_change(svc.repo, _s(a, "base", True, SHA), _s(a, "target", True, SHA),
                             _s(a, "catalog", False, CATALOG_PATH) or "phase15/catalog.json", constraints=cons,
                             history=hist)
    except (ValueError, PK.CatalogError) as exc:
        raise ApiError("bad_request", str(exc)[:900])
    plan = bun["plan"]
    with svc._lock:
        d = root / plan["plan_id"]
        if not d.exists():
            PE.create(root, plan, bun["impact"], bun["risk"], actor="ava-api")
    return {"plan_id": plan["plan_id"], "state": PE.state(d)["state"], "plan": plan, "impact": bun["impact"],
            "risk": bun["risk"], "forge_panel": PS.forge_panel(plan, bun["impact"]), "executed": False}


def op_vplan_status(svc, a, b):
    from .intel import patch as LOG
    from .planning import engine as PE, service as PS
    d = _vplan_dir(svc, a)
    plan, imp = json.loads((d / "plan.json").read_text(encoding="utf-8")), \
        json.loads((d / "impact.json").read_text(encoding="utf-8"))
    rep = json.loads((d / "report.json").read_text(encoding="utf-8")) if (d / "report.json").exists() else None
    st = PE.state(d)
    return {"plan_id": plan["plan_id"], "state": st["state"], "approval": st.get("approval"),
            "rounds": st["rounds"], "added_by_expansion": st.get("added") or [],
            "assessment": rep["assessment"] if rep else None, "forge_panel": PS.forge_panel(plan, imp, rep),
            "audit_chain": LOG.verify_log(d / "audit.jsonl")}


def op_vplan_explain(svc, a, b):
    from .planning import explain as PX
    d = _vplan_dir(svc, a)
    ld = lambda n: json.loads((d / n).read_text(encoding="utf-8"))  # noqa: E731
    rep = ld("report.json") if (d / "report.json").exists() else None
    return {"plan_id": d.name, "markdown": PX.report(ld("plan.json"), ld("impact.json"), ld("risk.json"), rep),
            "decisions": ld("plan.json")["decisions"]}


def op_vplan_decision(svc, a, b):
    from .planning import engine as PE
    engineer = _approver(a)
    d = _vplan_dir(svc, a)
    action = _s(a, "action", True, r"approve|reject")
    budget = a.get("expansion_budget_s")
    if budget is not None and (not isinstance(budget, (int, float)) or budget < 0):
        raise ApiError("bad_request", "expansion_budget_s must be a non-negative number")
    with svc._lock:
        try:
            st = (PE.approve(d, engineer, allow_expansion=a.get("allow_expansion", True) is not False,
                             expansion_budget_s=budget, note=_s(a, "note", False) or "")
                  if action == "approve" else PE.reject(d, engineer, _s(a, "note", False) or ""))
        except PE.RunError as exc:
            raise ApiError("conflict", str(exc), 409)
    return {"plan_id": d.name, "state": st, "executed": False,
            "note": "approval records the decision; the plan is run outside this service"}


# ── Day 16: closed-loop debugging and guarded repair (reads case directories; no op runs anything) ──
CASE_ID = r"CASE-[0-9a-f]{12}"
CANDIDATE_ID = r"RP-[0-9a-f]{12}"


def _case_dir(svc, a):
    if svc.campaign_root is None:
        raise ApiError("forbidden", "this service has no campaign root", 403)
    d = svc.campaign_root / "repairs" / _s(a, "case_id", True, CASE_ID)
    if not (d / "case.json").is_file():
        raise ApiError("not_found", "no such case", 404)
    return d


def op_repair_case(svc, a, b):
    from .repair import service as RS
    return RS.forge_panel(_case_dir(svc, a))


def op_repair_candidate(svc, a, b):
    from .intel import patch as LOG
    from .repair import assess as RA, repair as RR
    case = _case_dir(svc, a)
    d = case / "candidates" / _s(a, "candidate_id", True, CANDIDATE_ID)
    if not (d / "candidate.json").is_file():
        raise ApiError("not_found", "no such candidate", 404)
    try:
        rec = RR.load(d)
    except RR.RepairError as exc:
        return {"candidate_id": d.name, "state": "UNTRUSTED", "problem": str(exc)}
    ld = lambda n: json.loads((d / n).read_text(encoding="utf-8")) if (d / n).exists() else None  # noqa: E731
    voe = RA.verify(case, d, svc.repo) if svc.repo is not None else {"vstate": "NOT_CHECKED",
                                                                     "findings": ["no repository"]}
    return {"candidate_id": d.name, "state": rec["state"], "candidate": rec,
            "diff": (d / "patch.diff").read_text(encoding="utf-8"), "request": ld("request.json"),
            "validation": ld("validation.json"), "assessment": ld("assessment.json"), "voe": voe,
            "audit": LOG.read_log(d / "audit.jsonl"), "audit_chain": LOG.verify_log(d / "audit.jsonl")}


def op_repair_decision(svc, a, b):
    from .repair import assess as RA, repair as RR
    engineer = _approver(a)
    case = _case_dir(svc, a)
    d = case / "candidates" / _s(a, "candidate_id", True, CANDIDATE_ID)
    if not (d / "candidate.json").is_file():
        raise ApiError("not_found", "no such candidate", 404)
    decision = _s(a, "decision", True, r"approve|reject")
    with svc._lock:
        try:
            out = RA.decide(d, engineer, decision, _s(a, "note", False) or "", repo=svc.repo, case_dir=case)
        except RR.RepairError as exc:
            raise ApiError("conflict", str(exc), 409)
    return out


# ── Day 18: verification closure and readiness (reads records; no op runs a tool) ─────────────────────
READINESS_ID = r"RA-[0-9a-f]{16}"
REQ_ID = r"REQ-[A-Z0-9-]{1,40}"
WAIVER_ID = r"WV-[0-9a-f]{12}"
NAME = r"[\w .@'-]{1,80}"
DATE = r"\d{4}-\d{2}-\d{2}"
INPUT_PATH = r"phase18/(?:[\w-][\w.-]*/){0,8}[\w-][\w.-]{0,100}\.json"   # no segment starts with "."


def _readiness_root(svc):
    if svc.campaign_root is None:
        raise ApiError("forbidden", "this service has no campaign root", 403)
    return svc.campaign_root / "readiness"


def _readiness_dir(svc, a, key="assessment_id"):
    d = _readiness_root(svc) / _s(a, key, True, READINESS_ID)
    if not (d / "dossier.json").is_file():
        raise ApiError("not_found", "no such readiness assessment", 404)
    return d


def _ld(d, n):
    return json.loads((d / n).read_text(encoding="utf-8"))


def _readiness_inputs(svc, a):
    return {"catalog": _s(a, "catalog", False, INPUT_PATH) or "phase18/catalog.json",
            "requirements": _s(a, "requirements", False, INPUT_PATH) or "phase18/requirements.json",
            "policy": _s(a, "policy", False, INPUT_PATH) or DEFAULT_POLICY,
            "as_of": _s(a, "as_of", True, DATE)}


def _inside_repo(svc, rel: str) -> str:
    """``rel`` only if it names a file inside the repository: no ``..``, no symlink out of it."""
    if svc.repo is None:
        raise ApiError("forbidden", "this service has no repository", 403)
    top = Path(svc.repo).resolve()
    if ".." in Path(rel).parts or not (top / rel).resolve().is_relative_to(top):
        raise ApiError("bad_request", f"{rel} is not a file inside the repository")
    return rel


def _readiness_run(svc, ins):
    from .readiness import service as RS
    for k in ("catalog", "requirements", "policy"):   # also paths read back from a stored assessment
        _inside_repo(svc, ins[k])
    root = _readiness_root(svc)
    dirs = [d for d in RS.find_campaigns(svc.campaign_root) if root not in d.parents]
    mut = root / "mutation.json"
    try:
        return RS.run(svc.repo, ins["catalog"], ins["requirements"], ins["policy"], dirs, as_of=ins["as_of"],
                      waiver_log=root / "waivers.jsonl", mutation_path=mut if mut.is_file() else None)
    except (OSError, ValueError) as exc:
        raise ApiError("bad_request", str(exc)[:900])


def op_readiness_assess(svc, a, b):
    """Assess the service's checkout against every Day 14 campaign under the campaign root (Day 18).
    Reads records only; stores the assessment and dossier as RA-<digest>."""
    from .readiness import service as RS
    if svc.repo is None:
        raise ApiError("forbidden", "this service has no repository", 403)
    asm, d = _readiness_run(svc, _readiness_inputs(svc, a))
    rid = "RA-" + d["dossier_digest"][:16]
    with svc._lock:
        RS.write(_readiness_root(svc) / rid, asm, d)
    return {"assessment_id": rid, "state": d["assessment"]["readiness"]["state"], "forge_panel": RS.forge_panel(d, asm),
            "executed": False}


def op_readiness_list(svc, a, b):
    root = _readiness_root(svc)
    out = []
    for d in sorted(root.glob("RA-*")) if root.is_dir() else []:
        if (d / "dossier.json").is_file():
            x = _ld(d, "dossier.json")
            out.append({"assessment_id": d.name, "commit": x["identity"]["commit"],
                        "state": x["assessment"]["readiness"]["state"], "policy": x["identity"]["policy"]})
    return {"assessments": out}


def op_readiness_dossier(svc, a, b):
    from .readiness import service as RS
    d = _readiness_dir(svc, a)
    x, asm = _ld(d, "dossier.json"), _ld(d, "assessment.json")
    return {"assessment_id": d.name, "dossier": x, "forge_panel": RS.forge_panel(x, asm),
            "markdown": (d / "READINESS_REPORT.md").read_text(encoding="utf-8")}


def op_readiness_trace(svc, a, b):
    """One requirement: objectives, tests and their states, executions, properties, coverage, gaps, waivers."""
    d = _readiness_dir(svc, a)
    asm = _ld(d, "assessment.json")
    rid = _s(a, "requirement", True, REQ_ID)
    r = asm["requirements"].get(rid)
    if r is None:
        raise ApiError("not_found", "no such requirement", 404)
    objs = list(r["objectives"])
    return {"requirement": rid, "state": r["state"], "mapping": r["mapping"], "objectives": {
        o: {"state": asm["objectives"][o]["state"], "tests": {t: {"state": asm["tests"][t]["state"],
                                                                "executions": asm["tests"][t]["executions"]}
                                                            for t in asm["objectives"][o]["tests"]},
            "properties": {p: v["result"] for p, v in asm["properties"].items() if o in (v.get("objectives") or [])},
            "coverage": [c["observation_id"] for c in asm["coverage"]["observations"] if o in c["objectives"]]}
        for o in objs}, "gaps": [g for g in asm["gaps"] if rid in g["requirements"]],
        "waivers": r["waived_objectives"]}


def op_readiness_gaps(svc, a, b):
    asm = _ld(_readiness_dir(svc, a), "assessment.json")
    want = _s(a, "class", False, r"[A-Z_]{3,40}")
    return {"gaps": [g for g in asm["gaps"] if want is None or g["class"] == want]}


def op_readiness_coverage(svc, a, b):
    asm = _ld(_readiness_dir(svc, a), "assessment.json")
    c = asm["coverage"]
    return {"observations": c["observations"], "availability": c["availability"], "findings": c["findings"],
            "uncovered": c["uncovered"][:500]}


def op_readiness_closure_plan(svc, a, b):
    asm = _ld(_readiness_dir(svc, a), "assessment.json")
    return {"plan": asm["closure_plan"], "executed": False,
            "note": "runnable actions run as one Day 14 campaign outside this service "
                    "(python -m ava_graph.readiness run-closure, by a named engineer)"}


def op_readiness_verify(svc, a, b):
    """Re-assess the stored inputs (same files, same as_of) and compare with the stored dossier."""
    from .readiness import dossier as DS
    d = _readiness_dir(svc, a)
    x, old = _ld(d, "dossier.json"), _ld(d, "assessment.json")
    paths = sorted(old["inputs"].get("files") or {})
    pick = lambda w, dflt: next((p for p in paths if w in p), dflt)  # noqa: E731
    ins = {"catalog": pick("catalog", "phase18/catalog.json"), "requirements": pick("requirements",
                                                                                    "phase18/requirements.json"),
           "policy": pick("policy", DEFAULT_POLICY), "as_of": old["inputs"]["as_of"]}
    asm, _ = _readiness_run(svc, ins)
    return DS.verify(x, asm)


def op_readiness_compare(svc, a, b):
    from .readiness import service as RS
    return RS.compare(_ld(_readiness_dir(svc, a, "old"), "dossier.json"), _ld(_readiness_dir(svc, a, "new"), "dossier.json"))


def op_readiness_waiver(svc, a, b):
    """Waiver lifecycle on the campaign root's hash-chained waiver log.  The requester and the approver are
    the holders of the tokens that sent the request and the decision (#267), so separation of duties is
    between two tokens, not two typed names."""
    from .readiness import waivers as WV
    action = _s(a, "action", True, r"request|approve|reject|revoke|list")
    who = _approver(a, "by") if action != "list" else None
    log = WV.WaiverLog(_readiness_root(svc) / "waivers.jsonl")
    with svc._lock:
        try:
            if action == "list":
                return {"waivers": log.states(_s(a, "as_of", True, DATE), _s(a, "policy_version", True,
                                                                             r"\d+\.\d+\.\d+")),
                        "chain": log.verify()}
            if action == "request":
                scope = {"gaps": _list(a, "gaps", r"GAP-[0-9a-f]{12}") or [],
                         "objectives": _list(a, "objectives", r"[a-z][a-z0-9.-]{1,59}") or []}
                ev = _list(a, "evidence", r"[\w:#.@/-]{1,120}") or []
                wid = log.request(who, scope=scope, justification=_s(a, "justification", True),
                                  risk=_s(a, "risk", True), evidence=ev,
                                  policy_version=_s(a, "policy_version", True, r"\d+\.\d+\.\d+"),
                                  review_by=_s(a, "review_by", True, DATE))
                return {"waiver_id": wid, "state": "REQUESTED"}
            wid = _s(a, "waiver_id", True, WAIVER_ID)
            st = getattr(log, action)(wid, who, _s(a, "note", False) or "")
            return {"waiver_id": wid, "state": st}
        except WV.WaiverError as exc:
            raise ApiError("conflict", str(exc), 409)


OPS: Dict[str, Tuple[str, Op, Optional[str]]] = {
    "health": ("reader", op_health, None),
    # name: (role, function, list key that is paginated)
    "stats": ("reader", op_stats, None),
    "execution_relationships": ("reader", op_execution, "failures"),
    "failures": ("reader", op_failures, "failures"),
    "trace_failure": ("reader", op_trace, None),
    "correlate_failures": ("reader", op_correlate, None),
    "investigate_regression": ("reader", op_regression, "candidate_causes"),
    "module_impact": ("reader", op_module_impact, "dependents"),
    "commit_impact": ("reader", op_commit_impact, "modules"),
    "root_cause_report": ("reader", op_root_cause, None),
    "forge_context": ("reader", op_forge_context, None),
    "compare_campaigns": ("reader", op_compare_campaigns, "tests"),
    "compare_revisions": ("reader", op_compare_revisions, "tests"),
    "compare_executions": ("reader", op_compare_executions, None),
    "regression_events": ("reader", op_regression_events, "events"),
    "cluster_failures": ("reader", op_cluster, "clusters"),
    "investigate_failure": ("reader", op_investigate, None),
    "change_impact": ("reader", op_change_impact, None),
    "recommend_tests": ("reader", op_recommend, "recommendations"),
    "explain_execution": ("reader", op_explain_execution, None),
    "explain_signature": ("reader", op_explain_signature, None),
    "ingest_execution": ("ingester", op_ingest, None),
    "debug_failure": ("reader", op_debug_failure, None),
    "forge_debug_panel": ("reader", op_forge_debug_panel, None),
    "patch_status": ("reader", op_patch_status, None),
    "patch_decision": ("admin", op_patch_decision, None),
    "assess_risk": ("reader", op_assess_risk, None),
    "plan_campaign": ("reader", op_plan_campaign, "selected_tests"),
    "campaign_status": ("reader", op_campaign_status, None),
    "campaign_decision": ("admin", op_campaign_decision, None),
    "vcampaign_plan": ("admin", op_vcampaign_plan, None),
    "vcampaign_status": ("reader", op_vcampaign_status, None),
    "vcampaign_results": ("reader", op_vcampaign_results, None),
    "vcampaign_query": ("reader", op_vcampaign_query, None),
    "vplan_create": ("admin", op_vplan_create, None),
    "vplan_status": ("reader", op_vplan_status, None),
    "vplan_explain": ("reader", op_vplan_explain, None),
    "vplan_decision": ("admin", op_vplan_decision, None),
    "repair_case": ("reader", op_repair_case, None),
    "repair_candidate": ("reader", op_repair_candidate, None),
    "repair_decision": ("admin", op_repair_decision, None),
    "readiness_assess": ("admin", op_readiness_assess, None),
    "readiness_list": ("reader", op_readiness_list, "assessments"),
    "readiness_dossier": ("reader", op_readiness_dossier, None),
    "readiness_trace": ("reader", op_readiness_trace, None),
    "readiness_gaps": ("reader", op_readiness_gaps, "gaps"),
    "readiness_coverage": ("reader", op_readiness_coverage, None),
    "readiness_closure_plan": ("reader", op_readiness_closure_plan, None),
    "readiness_verify": ("reader", op_readiness_verify, None),
    "readiness_compare": ("reader", op_readiness_compare, None),
    "readiness_waiver": ("admin", op_readiness_waiver, None),
    "save": ("admin", op_save, None),
}


class GraphService:
    def __init__(self, g: GraphStore, tokens: Dict[str, str], *, audit_log: Optional[Path] = None,
                 snapshot: Optional[Path] = None, ingest_root: Optional[Path] = None,
                 repo: Optional[Path] = None, repo_url: str = "",
                 rate_per_minute: int = 120, budget: Optional[Dict[str, int]] = None,
                 patch_root: Optional[Path] = None, campaign_root: Optional[Path] = None,
                 campaign_catalog: Optional[Dict[str, Any]] = None):
        """``tokens`` maps the sha256 of a token to a role, or to ``{"role": ..., "name": ...}`` naming the
        person it was issued to.  Only a named token can make a decision (``_approver``)."""
        self.g = g
        self.tokens, self.names = parse_tokens(tokens)
        self.audit_log = Path(audit_log) if audit_log else None
        self.snapshot = Path(snapshot) if snapshot else None
        self.ingest_root = Path(ingest_root).resolve() if ingest_root else None
        self.repo = Path(repo) if repo else None
        self.repo_url = repo_url
        self.patch_root = Path(patch_root).resolve() if patch_root else None
        self.campaign_root = Path(campaign_root).resolve() if campaign_root else None
        self.campaign_catalog = campaign_catalog
        self.rate = rate_per_minute
        self.budget = dict(budget or DEFAULT_BUDGET)
        self._lock = threading.RLock()
        self._local = threading.local()
        self._hits: Dict[str, List[float]] = {}
        self._bad_auth: Dict[str, List[float]] = {}
        self.started = time.time()

    def persist(self) -> None:
        if self.snapshot is not None:
            self.g.flush_journal(self.snapshot)

    def _role(self, token: Optional[str]) -> Tuple[str, str]:
        if not token or not isinstance(token, str) or len(token) > 512:
            raise ApiError("unauthorized", "a token is required", 401)
        h = hash_token(token)
        for known, role in self.tokens.items():
            if hmac.compare_digest(known, h):
                self._local.name = self.names.get(known)
                return h[:12], role
        raise ApiError("unauthorized", "unknown token", 401)

    def _rate(self, tid: str) -> None:
        now = time.monotonic()
        hits = [t for t in self._hits.get(tid, []) if now - t < 60]
        if len(hits) >= self.rate:
            self._hits[tid] = hits
            raise ApiError("rate_limited", "too many requests; try again in a minute", 429)
        hits.append(now)
        self._hits[tid] = hits

    def _check_auth_failures(self, client: str) -> None:
        now = time.monotonic()
        with self._lock:
            recent = [t for t in self._bad_auth.get(client, []) if now - t < 60]
            self._bad_auth[client] = recent
            if len(recent) >= MAX_BAD_AUTH_PER_MINUTE:
                raise ApiError("rate_limited", "too many failed sign-ins from this client; try again later", 429)

    def _note_auth_failure(self, client: str) -> None:
        with self._lock:
            self._bad_auth.setdefault(client, []).append(time.monotonic())
            if len(self._bad_auth) > 10000:  # bounded memory under a spray of client addresses
                for k in list(self._bad_auth)[:5000]:
                    del self._bad_auth[k]

    def handle(self, token: Optional[str], request: Any, size: Optional[int] = None,
               client: str = "-", request_id: Optional[str] = None) -> Dict[str, Any]:
        t0 = time.perf_counter()
        tid, role, op, args = "-", "-", "-", {}
        status, b, cls = "ok", None, None
        rid = request_id if isinstance(request_id, str) and re.fullmatch(r"[\w.-]{1,64}", request_id) \
            else REL.new_id("req")
        try:
            if size is not None and size > MAX_REQUEST_BYTES:
                raise ApiError("too_large", f"requests are limited to {MAX_REQUEST_BYTES} bytes", 413)
            self._check_auth_failures(client)
            try:
                tid, role = self._role(token)
            except ApiError:
                self._note_auth_failure(client)
                raise
            self._rate(tid)
            if not isinstance(request, dict):
                raise ApiError("bad_request", "the request must be a JSON object")
            op = request.get("op")
            if op not in OPS:
                op = str(op)[:40]
                raise ApiError("bad_request", f"unknown operation; known: {sorted(OPS)}")
            need, fn, list_key = OPS[op]
            if ROLES[role] < ROLES[need]:
                raise ApiError("forbidden", f"{op} needs the {need} role", 403)
            if self.repo is not None:      # git must never run a command named by the repository itself
                from .gitguard import commands_in_config
                bad_git = commands_in_config(self.repo)
                if bad_git:
                    raise ApiError("forbidden", f"the repository's git config runs commands ({', '.join(bad_git)}); "
                                   "this service will not run git in it", 403)
            args = request.get("args") or {}
            if not isinstance(args, dict):
                raise ApiError("bad_request", "args must be an object")
            page = _i(args, "page", 1, 1, 100000)
            page_size = _i(args, "page_size", 50, 1, PAGE_SIZE_MAX)
            b = Q.Budget(**self.budget)
            # every log entry this request writes names the token that authenticated it (#267)
            auth = IP.AUTH.set({"authenticated": True, "via": "api", "token_id": tid, "role": role,
                                "name": getattr(self._local, "name", None)})
            with self._lock:
                try:
                    with IH.memoized(self.g):
                        result = fn(self, args, b)
                except Q.QueryLimit as e:
                    raise ApiError("limit", f"the question would visit too much of the graph: {e}", 422)
                except (Q.QueryError, forge.ForgeContractError) as e:
                    missing = str(e).startswith("no ")
                    raise ApiError("not_found" if missing else "bad_request", str(e),
                                   404 if missing else 400)
                finally:
                    IP.AUTH.reset(auth)
            meta = {"revision": self.g.revision, "visited": b.visited}
            if list_key and isinstance(result.get(list_key), list):
                items = result[list_key]
                start = (page - 1) * page_size
                result[list_key] = items[start:start + page_size]
                meta.update(page=page, page_size=page_size, total=len(items),
                            next_page=page + 1 if start + page_size < len(items) else None)
            return {"ok": True, "op": op, "result": result, "meta": meta, "request_id": rid}
        except ApiError as e:
            status = e.code
            cls = ERROR_CLASS.get(e.code)
            return {"ok": False, "op": op, "error": {"code": e.code, "message": e.message, "error_class": cls},
                    "status": e.status, "request_id": rid}
        except Exception as e:                          # never leak a traceback to a caller
            status = "internal"
            cls = REL.classify(e, stage="presentation" if "forge" in str(op) or "panel" in str(op) else "analysis")
            return {"ok": False, "op": op, "status": 500, "request_id": rid,
                    "error": {"code": "internal", "error_class": cls,
                              "message": f"internal error ({type(e).__name__}); quote request {rid}"}}
        finally:
            self._audit(tid, role, op, args, status, time.perf_counter() - t0, b, rid, cls)

    def _audit(self, tid, role, op, args, status, secs, b, rid=None, cls=None) -> None:
        REL.event("api", str(op), status, correlation_id=rid, duration_s=secs, error_class=cls, role=role,
                  campaign_id=(args.get("campaign_id") if isinstance(args, dict) and isinstance(
                      args.get("campaign_id"), str) else None))
        if self.audit_log is None:
            return
        safe = {k: v for k, v in args.items() if k != "record"} if isinstance(args, dict) else {}
        ids = {k: v for k, v in safe.items()
               if isinstance(v, (str, int)) and not isinstance(v, bool) and len(str(v)) <= 80}
        line = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "token": tid, "role": role,
                "op": op, "args_sha256": hashlib.sha256(json.dumps(safe, sort_keys=True, default=str)
                                                        .encode()).hexdigest(),
                "ids": ids, "record_digest": (args.get("record") or {}).get("record_digest")
                if isinstance(args, dict) and isinstance(args.get("record"), dict) else None,
                "outcome": status, "ms": round(secs * 1000, 2), "request_id": rid, "error_class": cls,
                "visited": b.visited if b else 0, "revision": self.g.revision}
        with self._lock, open(self.audit_log, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(line, sort_keys=True) + "\n")


def _depth(obj: Any, limit: int = MAX_JSON_DEPTH + 1) -> int:
    """Nesting depth of a decoded JSON value, counted iteratively and stopped past ``limit``."""
    deepest, stack = 0, [(obj, 1)]
    while stack:
        cur, d = stack.pop()
        deepest = max(deepest, d)
        if deepest > limit:
            return deepest
        if isinstance(cur, dict):
            stack.extend((v, d + 1) for v in cur.values())
        elif isinstance(cur, list):
            stack.extend((v, d + 1) for v in cur)
    return deepest


def wsgi_app(svc: GraphService):
    """POST / with ``Authorization: Bearer <token>`` and ``{"op":..., "args":{...}}``."""
    def app(environ, start_response):
        def reply(code: int, body: Dict[str, Any]):
            data = json.dumps(body, sort_keys=True).encode()
            start_response(f"{code} {'OK' if code == 200 else 'Error'}",
                           [("Content-Type", "application/json"), ("Content-Length", str(len(data))),
                            ("Cache-Control", "no-store")])
            return [data]
        if environ.get("REQUEST_METHOD") != "POST":
            return reply(405, {"ok": False, "error": {"code": "bad_request", "message": "POST only"}})
        try:
            n = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > MAX_REQUEST_BYTES:
            return reply(413, {"ok": False, "error": {"code": "too_large", "message": "bad length"}})
        auth = environ.get("HTTP_AUTHORIZATION", "")
        token = auth[7:] if auth.startswith("Bearer ") else None
        try:
            req = json.loads(environ["wsgi.input"].read(n) or b"null")
        except (ValueError, RecursionError):  # malformed or nested past Python's recursion limit
            req = None
        if req is not None and _depth(req) > MAX_JSON_DEPTH:
            req = None
        out = svc.handle(token, req, size=n, client=str(environ.get("REMOTE_ADDR") or "-"),
                         request_id=environ.get("HTTP_X_REQUEST_ID"))
        return reply(200 if out["ok"] else out.get("status", 400), out)
    return app
