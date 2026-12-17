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

What is missing on the Forge side (documented in FORGE_GRAPH_INTEGRATION.md):
the webtrigger takes a bare bug_report.json, with no execution record, no
record digest and no commit.  A report that arrives that way cannot become an
Execution in the graph, because the graph only takes sealed records; the
adapter reports such a report as ``not_ingested`` rather than inventing one.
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
    return {"method": "POST", "query": {"run": execution_id}, "headers": ["x-ava-token"],
            "body_path": reports[0]["props"].get("path"),
            "body_sha256": g.nodes[reports[0]["dst"]]["props"]["sha256"],
            "trust": g.nodes[xid]["props"].get("trust"),
            "note": "send the file only if its sha256 matches body_sha256"}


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
