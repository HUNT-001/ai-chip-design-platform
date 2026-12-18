"""Adapter between the verification graph and AVA Triage for Jira (Forge).

The Forge app (HUNT-001/ava-triage-forge) is a separate repository and is not
changed by this module.  Its one inbound contract is:

    POST <webtrigger ava-ingest>?run=<run id>    header x-ava-token
    body: an AVA bug_report.json

It groups a report's mismatches into findings by signature
``sha256("type|field|mnemonic")[:12]``, labels each Jira issue
``ava-sig-<signature>``, stores ``{sig, type, field, mnemonic}`` in the issue
property ``ava``, and keys a test by ``sha256("reprocmd|rtl_log basename")[:16]``.

This adapter speaks that contract from the graph's side:

* ``findings`` and ``test_key`` reproduce Forge's grouping exactly (the
  contract test runs Forge's own JavaScript on the same reports and compares)
* ``context_for_signature`` is what an investigation of one Forge issue can
  read from the graph: every failure with that signature, the executions and
  their trust, the tests, the commits, the annotated modules and the
  root-cause verdict of the latest failure, each part marked by strength
* ``forge_event`` turns an ingested execution's bug report into the exact
  request Forge's webtrigger accepts, so a graph update and a Forge update
  can come from the same sealed record

* ``parse_ci`` and ``forge_body`` follow Forge's optional ``ci`` object
  (Forge 482501a, ``src/core/ci.js``): ``forge_event`` names the commit the
  execution ran at, and ``forge_body`` adds it to the sealed report it sends,
  so the Jira issue links back to that commit

What is still missing on the Forge side (documented in FORGE_GRAPH_INTEGRATION.md):
Forge keeps no record digest (it drops ``ci`` keys it does not know), so a
report that reaches Forge cannot be traced to its sealed execution record
from Forge alone.  The graph only takes sealed records; the adapter reports a
bare report as ``not_ingested`` rather than inventing one.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional

from . import queries as Q
from . import rootcause as R
from . import signature as sig
from .store import GraphStore

RUN_ID_RE = re.compile(r"^[\w.:-]{1,80}$", re.ASCII)
MAX_REPORT_BYTES = 2_000_000                      # Forge's MAX_REPORT_BYTES


class ForgeContractError(ValueError):
    pass


# Forge's optional ``ci`` object (src/core/ci.js at 482501a).  Same fields,
# limits, patterns and messages; a key Forge does not know is dropped.
CI_PROVIDERS = ("bitbucket", "github")
MAX_CI_BYTES = 2048
_CI_TEXT = r"[\w.\-/ +@#:()\[\]]+"
CI_FIELDS = (
    ("provider", 16, r"[a-z]+"),
    ("workspace", 100, r"[\w.-]+"),
    ("repo_full_name", 200, r"[\w.-]+/[\w.-]+"),
    ("commit", 64, r"(?i:[0-9a-f]{7,64})"),
    ("branch", 250, _CI_TEXT),
    ("pr_id", 12, r"\d+"),
    ("pipeline_uuid", 64, r"[{}\w-]+"),
    ("build_number", 12, r"\d+"),
)
_CI_RE = {k: re.compile(rx, re.ASCII) for k, _, rx in CI_FIELDS}


def _js_len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2           # String.length counts UTF-16 units


def _js_bytes(v: Any) -> int:
    return len(json.dumps(v, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def parse_ci(raw: Any) -> Optional[Dict[str, str]]:
    """Forge's ``parseCi``: a clean ``ci`` object, ``None`` when there is none."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ForgeContractError("ci must be an object")
    if _js_bytes(raw) > MAX_CI_BYTES * 4:
        raise ForgeContractError("ci is too large")
    out: Dict[str, str] = {}
    for key, most, _ in CI_FIELDS:
        v = raw.get(key)
        if v is None or v == "":
            continue
        if (isinstance(v, (int, float)) and not isinstance(v, bool) and float(v).is_integer()
                and 0 <= v <= 2 ** 53 - 1):
            v = str(int(v))                       # Number.isSafeInteger, then String()
        if not isinstance(v, str):
            raise ForgeContractError(f"ci.{key} must be a string")
        if _js_len(v) > most:
            raise ForgeContractError(f"ci.{key} is longer than {most} characters")
        if not _CI_RE[key].fullmatch(v):
            raise ForgeContractError(f"ci.{key} has characters that are not allowed")
        out[key] = v
    if not out:
        return None
    if "branch" in out and any(p in ("..", ".") for p in out["branch"].split("/")):
        raise ForgeContractError("ci.branch has characters that are not allowed")
    if "provider" in out and out["provider"] not in CI_PROVIDERS:
        raise ForgeContractError(f"ci.provider must be one of {', '.join(CI_PROVIDERS)}")
    if _js_bytes(out) > MAX_CI_BYTES:
        raise ForgeContractError("ci is too large")
    return out


def parse_report(body: bytes) -> Dict[str, Any]:
    """Forge's ``parseReport`` rules, so a report Forge would reject is rejected here too."""
    if not body:
        raise ForgeContractError("empty body")
    if len(body) > MAX_REPORT_BYTES:
        raise ForgeContractError("report too large")
    try:
        d = json.loads(body)
    except ValueError:
        raise ForgeContractError("body is not JSON") from None
    if not isinstance(d, dict):
        raise ForgeContractError("not an AVA bug_report.json")
    if "mismatches" not in d and d.get("passed") is True:
        d["mismatches"] = []
    if not isinstance(d.get("mismatches"), list) or (
            not isinstance(d.get("status"), str) and not isinstance(d.get("passed"), bool)):
        raise ForgeContractError("not an AVA bug_report.json (needs status or passed, and mismatches[])")
    if d.get("passed") is True and d["mismatches"]:
        raise ForgeContractError("report says passed but lists mismatches")
    if not isinstance(d.get("status"), str):
        d["status"] = "passed" if d.get("passed") else "failed"
    ci = parse_ci(d.get("ci"))
    if ci:
        d["ci"] = ci
    else:
        d.pop("ci", None)
    return d


def test_key(report: Dict[str, Any]) -> str:
    log = re.split(r"[\\/]", str(report.get("rtl_log") or ""))[-1]
    repro = report.get("reprocmd")
    return hashlib.sha256(f"{'' if repro is None else repro}|{log}".encode()).hexdigest()[:16]


def labels(f: Dict[str, Any]) -> List[str]:
    raw = ["ava", f"ava-{f['type'].lower()}", f"ava-instr-{f['mnemonic']}", f"ava-sig-{f['sig']}"]
    return [re.sub(r"[^a-zA-Z0-9_.-]", "-", x) for x in raw]


def findings(report: Dict[str, Any]) -> List[Dict[str, Any]]:
    """One entry per distinct signature, in first-seen order, as Forge's ``findings``."""
    by: Dict[str, Dict[str, Any]] = {}
    for m in report.get("mismatches") or []:
        s = sig.of_mismatch(m)
        f = by.setdefault(s["signature"], {"sig": s["signature"], "type": s["type"],
                                           "field": s["field"], "mnemonic": s["mnemonic"],
                                           "occurrences": 0})
        f["occurrences"] += 1
    out = list(by.values())
    for f in out:
        f["labels"] = labels(f)
    return out


def check_run_id(run_id: str) -> str:
    if not isinstance(run_id, str) or not RUN_ID_RE.match(run_id):
        raise ForgeContractError("run id must be 1-80 chars of [A-Za-z0-9_.:-]")
    return run_id


def forge_event(g: GraphStore, execution_id: str) -> Dict[str, Any]:
    """The webtrigger request for an execution already in the graph.

    The body is the bug report the record sealed, re-read only if its bytes
    still match the record's sha256 (the graph keeps the sha, not the bytes, so
    the caller passes the file); here we return what to send and how to check
    it.  The run id is the execution id, which Forge's run-id rule accepts."""
    xid = g.find("Execution", id=execution_id)
    if not xid:
        raise ForgeContractError(f"no execution {execution_id} in the graph")
    reports = [e for e in g.out_edges(xid, "EXECUTION_PRODUCES_EVIDENCE")
               if (e["props"].get("path") or "").endswith("bug_report.json")]
    if len(reports) != 1:
        raise ForgeContractError("the execution has no single bug_report.json output")
    check_run_id(execution_id)
    ci, ci_note = ci_for_execution(g, xid)
    return {"method": "POST", "query": {"run": execution_id}, "headers": ["x-ava-token"],
            "body_path": reports[0]["props"].get("path"),
            "body_sha256": g.nodes[reports[0]["dst"]]["props"]["sha256"],
            "trust": g.nodes[xid]["props"].get("trust"),
            "ci": ci, "ci_note": ci_note,
            "note": "build the body with forge_body(), which checks body_sha256 first"}


_GITHUB_REMOTE = re.compile(
    r"(?:https://github\.com/|ssh://git@github\.com/|git@github\.com:)"
    r"([\w.-]+/[\w.-]+?)(?:\.git)?/?", re.ASCII)


def ci_for_execution(g: GraphStore, xid: str):
    """The ``ci`` object for an execution: the commit it ran at, and the GitHub
    repository when the record's remote is one.  Only from the recorded
    revision; a dirty or unknown tree gives no commit, because the commit alone
    would not describe what ran.  Returns ``(ci or None, reason)``."""
    revs = list(g.out_edges(xid, "EXECUTION_AT_REVISION"))
    if not revs:
        return None, "the record names no source revision"
    rev = g.nodes[revs[0]["dst"]]["props"]
    commit = rev.get("commit")
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{7,64}", commit):
        return None, "the record names no commit"
    if rev.get("dirty") is not False:
        return None, "the source tree was dirty or its state unknown, so the commit does not describe what ran"
    ci: Dict[str, str] = {"commit": commit}
    m = _GITHUB_REMOTE.fullmatch(str(rev.get("repo") or ""))
    if m:
        ci = {"provider": "github", "repo_full_name": m.group(1), **ci}
    try:
        return parse_ci(ci), "commit from the record's clean source revision"
    except ForgeContractError as exc:
        return None, f"not sent: {exc}"


def forge_body(event: Dict[str, Any], report_bytes: bytes) -> bytes:
    """The request body for ``event``: the sealed bug report, checked against
    the record's sha256, with the event's ``ci`` added.  Refuses a report whose
    bytes changed, one Forge would reject, and one that already carries a
    different ``ci``."""
    if hashlib.sha256(report_bytes).hexdigest() != event.get("body_sha256"):
        raise ForgeContractError("the report's bytes no longer match the sealed record")
    parse_report(report_bytes)
    if not event.get("ci"):
        return report_bytes
    d = json.loads(report_bytes)
    own = parse_ci(d.get("ci")) if "ci" in d else None
    if own is not None and own != event["ci"]:
        raise ForgeContractError("the report already carries a different ci")
    d["ci"] = event["ci"]
    body = json.dumps(d, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    if len(body) > MAX_REPORT_BYTES:
        raise ForgeContractError("report too large")
    parse_report(body)
    return body


def context_for_signature(g: GraphStore, signature: str, budget: Optional[Q.Budget] = None,
                          baseline_outcomes=("pass",)) -> Dict[str, Any]:
    """What the graph knows about the Forge issue labelled ``ava-sig-<signature>``."""
    if not re.fullmatch(r"[0-9a-f]{12}", signature or ""):
        raise ForgeContractError("a Forge signature is 12 lowercase hex characters")
    b = budget or Q.Budget()
    bid = g.find("Bug", signature=signature)
    if not bid:
        return {"signature": signature, "known": False,
                "missing": ["no failure with this signature has been ingested from a sealed record"]}
    fids = g.out(bid, "BUG_ASSOCIATED_WITH_FAILURE")
    b.tick(len(fids))
    rows = []
    for f in fids:
        x, _ = Q.execution_of_failure(g, f)
        c, _, _ = Q.revision_of(g, x)
        xp = g.nodes[x]["props"]
        rows.append({"failure": f, "execution": xp["id"], "trust": xp.get("trust"),
                     "test": (lambda t: g.nodes[t]["props"]["id"] if t else None)(
                         (g.out(x, "EXECUTION_RUNS_TEST") or [None])[0]),
                     "commit": g.nodes[c]["props"]["sha"] if c else None,
                     "committed_utc": g.nodes[c]["props"].get("committed_utc") if c else None,
                     "modules": sorted(g.nodes[m]["props"]["name"]
                                       for m in g.out(f, "FAILURE_AFFECTS_MODULE"))})
    rows.sort(key=lambda r: (r["committed_utc"] or "", r["execution"]))
    latest = rows[-1]
    rc = R.report(g, latest["failure"], baseline_outcomes, b)
    p = g.nodes[fids[0]]["props"]
    mods = sorted({m for r in rows for m in r["modules"]})
    return {
        "signature": signature, "known": True,
        "finding": {"type": p.get("type"), "field": p.get("field"), "mnemonic": p.get("mnemonic"),
                    "label": f"ava-sig-{signature}"},
        "confirmed": {
            "failures": len(rows),
            "executions": len({r["execution"] for r in rows}),
            "tests": sorted({r["test"] for r in rows if r["test"]}),
            "first_seen": {k: rows[0][k] for k in ("execution", "commit", "committed_utc")},
            "last_seen": {k: latest[k] for k in ("execution", "commit", "committed_utc")},
            "commits": sorted({r["commit"] for r in rows if r["commit"]})[:50],
        },
        "inferred": {"modules": mods, "basis": "design annotation (instruction to module)"} if mods else {},
        "root_cause_of_latest": rc["11_ranking_method"]["verdict"],
        "authority": Q.weakest_authority(r["trust"] for r in rows),
        "visited": b.visited, "truncated": b.truncated,
    }


# ── Day 7: the debugging panel payload (ava-debug/1.0) ──────────────────
# Forge keeps app storage values small; the panel payload is capped and says so.
DEBUG_SCHEMA = "ava-debug/1.0"
MAX_PANEL_BYTES = 120_000
MAX_DIFF_CHARS = 8_000
PATCH_ID_RE = re.compile(r"^P-[0-9a-f]{12}$")


def _patches_for(patch_root, failure: str) -> List[Dict[str, Any]]:
    from pathlib import Path
    from .intel import patch as P
    out = []
    root = Path(patch_root) if patch_root else None
    if not root or not root.is_dir():
        return out
    for pdir in sorted(p for p in root.iterdir() if PATCH_ID_RE.match(p.name)):
        try:
            rec = P.load(pdir)
        except P.PatchError as exc:
            out.append({"patch_id": pdir.name, "state": "UNTRUSTED", "problem": str(exc)})
            continue
        if failure not in rec["failure_ids"]:
            continue
        val = {}
        if (pdir / "validation.json").exists():
            val = json.loads((pdir / "validation.json").read_text(encoding="utf-8"))
        diff = (pdir / "patch.diff").read_text(encoding="utf-8")
        steps = val.get("steps", {})
        out.append({
            "patch_id": rec["patch_id"], "state": rec["state"], "origin": rec["origin"],
            "source_revision": rec["source_revision"][:12], "modified_files": rec["modified_files"],
            "hypothesis": rec["root_cause_hypothesis"], "explanation": rec["defect_explanation"],
            "before_after": rec["before_after"],
            "diff": diff[:MAX_DIFF_CHARS], "diff_truncated": len(diff) > MAX_DIFF_CHARS,
            "validation": {"status": val.get("status", "PATCH_NOT_TESTED"),
                           "progress": sorted(k for k in steps if k[:1].isdigit()),
                           "new_failures": steps.get("7_new_failures"),
                           "results": [{"test": r["test"], "group": r["group"],
                                        "before": (r.get("control") or {}).get("outcome"),
                                        "after": (r.get("patched") or {}).get("outcome")}
                                       for r in steps.get("6_comparison", [])],
                           "hardware_executed": False},
            "risks": rec["possible_side_effects"]
            + ([] if steps.get("2_elaboration", {}).get("executed") else
               ["no HDL elaboration ran in the validating environment"] if val else []),
            "audit": [{"seq": e["seq"], "at": e["at"], "actor": e["actor"], "action": e["action"]}
                      for e in P.read_log(pdir / "audit.jsonl")],
            "audit_chain_ok": P.verify_log(pdir / "audit.jsonl")["ok"],
            "next_actions": sorted(a for (s, a) in P.TRANSITIONS if s == rec["state"] and a in P.ENGINEER_ACTIONS),
        })
    return out


def debug_panel(g: GraphStore, signature: str, patch_root=None, budget: Optional[Q.Budget] = None
                ) -> Dict[str, Any]:
    """Everything the Forge issue ``ava-sig-<signature>`` can show about debugging its latest failure.

    Read-only: the engineer's decisions (approve validation, accept, reject) go
    through the API op ``patch_decision`` with an admin token, never through this payload."""
    from .intel import debug as D
    ctx = context_for_signature(g, signature, budget)
    if not ctx["known"]:
        return {"schema": DEBUG_SCHEMA, **ctx}
    bid = g.find("Bug", signature=signature)
    fids = g.out(bid, "BUG_ASSOCIATED_WITH_FAILURE")
    latest = max(fids, key=lambda f: (g.nodes[Q.execution_of_failure(g, f)[0]]["props"].get("started_at") or "", f))
    rep = D.debug_failure(g, latest, budget)
    s = rep["steps"]
    doc = {
        "schema": DEBUG_SCHEMA, "signature": signature, "label": f"ava-sig-{signature}",
        "original_execution": {"execution": rep["execution"], "test": rep["test"], "commit": rep["commit"]},
        "failure": {"id": latest, "signatures": s["1_execution_and_evidence"]["signatures"]},
        "provenance": s["2_provenance"],
        "evidence": s["1_execution_and_evidence"]["evidence"][:20],
        "conclusion": rep["conclusion"],
        "hypotheses": s["6_hypotheses"],
        "diagnostic_tests": s["8_diagnostic_tests"],
        "patches": _patches_for(patch_root, latest),
        "checkpoints": ["engineer approves validation before any test runs on a patch",
                        "engineer accepts or rejects after validation; nothing is pushed or merged by AVA"],
    }
    raw = json.dumps(doc)
    if len(raw.encode()) > MAX_PANEL_BYTES:
        doc["hypotheses"] = [{k: h[k] for k in ("id", "kind", "tier")} for h in doc["hypotheses"]]
        doc["evidence"] = doc["evidence"][:5]
        doc["truncated"] = True
    return doc


# ── Day 8: the campaign panel (read-only; approval goes through the API op ``campaign_decision``) ──
CAMPAIGN_SCHEMA = "ava-forge-campaign/1.0"


def campaign_panel(plan: Dict[str, Any], status: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """What a Forge issue can show about a planned or executed verification campaign.

    ``plan`` is a ``campaign.planner.plan`` manifest; ``status`` the scheduler's
    ``status`` for it, when the campaign has been created.  Nothing here approves
    or runs a campaign: an engineer approves with the admin-only API op
    ``campaign_decision``, and execution happens outside this service."""
    res = (status or {}).get("results") or {}
    doc = {
        "schema": CAMPAIGN_SCHEMA, "campaign_id": plan["campaign_id"],
        "state": (status or {}).get("state", plan.get("state")),
        "why": {"objective": plan["objective"], "risk": plan["risk"]["overall"],
                "assessment": plan["risk"]["assessment_id"]},
        "changes": {"files": plan["steps"]["1_modules"]["files"],
                    "config_changes": sorted((plan["objective"].get("config_changes") or {}))},
        "modules_at_risk": plan["risk"]["modules"],
        "selected_tests": [{"test": s["test"], "priority": s["priority"], "stage": s["stage"], "repeats": s["repeats"],
                            "why": s["reasons"][:3], "estimated_s": s["estimated_s"]} for s in plan["selected_tests"]],
        "excluded_tests": plan["excluded_tests"],
        "trade_offs": plan["budget"]["trade_offs"],
        "unmet_requirements": (plan["risk"]["missing_information"]
                               + [f"cost unmeasured: {t}" for t in plan["estimated_duration"]["unmeasured_tests"]]
                               + ([f"over budget: {plan['budget']['if_cut_to_budget']}"] if plan["budget"]["over_budget"] else [])
                               + [f"not run: {t}" for t in res.get("unmet", [])]),
        "estimated_duration": plan["estimated_duration"],
        "results": None if not res else {k: res.get(k) for k in (
            "runs", "passed", "failed", "errors", "blocked", "cancelled", "failing_tests", "measured_wall_s",
            "measured_run_sum_s", "parallel_efficiency")},
        "adaptive_decisions": [{k: d.get(k) for k in ("rule", "rule_name", "trigger", "modification", "explanation",
                                                       "audit_ref")} for d in res.get("decisions", [])],
        "evidence": {"audit_chain": (status or {}).get("audit_chain"),
                     "records": [r["execution_id"] for r in res.get("results", []) if r.get("record_digest")][:50]},
        "checkpoints": ["an engineer approves the campaign before any test runs",
                        "external runners need an approval that names them",
                        "nothing is pushed, merged or deployed by AVA"],
    }
    if len(json.dumps(doc, default=str).encode()) > MAX_PANEL_BYTES:
        doc["excluded_tests"] = doc["excluded_tests"][:10]
        doc["evidence"]["records"] = doc["evidence"]["records"][:10]
        doc["truncated"] = True
    return doc
