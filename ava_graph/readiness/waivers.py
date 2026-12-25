"""Waivers: a hash-chained log of requests and decisions, folded into states at assessment time.

    log = WaiverLog(path)
    wid = log.request(requested_by, scope={"gaps": [...]} or {"objectives": [...]}, justification=...,
                      risk=..., evidence=[...], policy_version=..., review_by="2027-01-31")
    log.approve(wid, approved_by, note)   # refused when approved_by == requested_by
    log.reject(wid, by, note); log.revoke(wid, by, note)
    states = log.states(as_of, policy_version)   # waiver id -> state and whether it is in force

A waiver is in force only if: it was APPROVED by someone other than its requester, every
required field is present, its ``policy_version`` is the policy being assessed, and
``as_of`` is before its ``review_by`` date (otherwise EXPIRED).  A broken chain puts no
waiver in force.  Waivers never change a gap's class or a requirement's verification
state; they mark gaps ``waived`` and move a requirement to WAIVED, shown apart from
VERIFIED_WITH_EVIDENCE.

Identity: through the API, the requester and the approver are the holders of the admin
tokens that sent each request (a tokens file entry names its holder), so separation of
duties is between two tokens (#267).  Every log entry's ``auth`` says which: an API entry
carries the token id, and a CLI or library entry is labelled unauthenticated, because there
the name is only what was typed.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..intel import patch as LOG

STATES = ("REQUESTED", "APPROVED", "REJECTED", "EXPIRED", "REVOKED")
REQUIRED = ("waiver_id", "scope", "justification", "risk", "evidence", "requested_by", "policy_version",
            "review_by")
NAME = re.compile(r"^[\w .@'-]{1,80}$")


class WaiverError(ValueError):
    pass


def _day(s: Any) -> Optional[date]:
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


class WaiverLog:
    def __init__(self, path: Path):
        self.path = Path(path)

    def entries(self) -> List[Dict[str, Any]]:
        return LOG.read_log(self.path)

    def verify(self) -> Dict[str, Any]:
        return LOG.verify_log(self.path)

    def _append(self, actor: str, action: str, data: Dict[str, Any]) -> Dict[str, Any]:
        if not NAME.match(actor or ""):
            raise WaiverError("a waiver action needs a named person")
        if not self.verify()["ok"]:
            raise WaiverError("the waiver log's hash chain is broken; nothing more is recorded")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return LOG.append_log(self.path, actor, action, data)

    def request(self, requested_by: str, *, scope: Dict[str, List[str]], justification: str, risk: str,
                evidence: List[str], policy_version: str, review_by: str) -> str:
        if not (isinstance(scope, dict) and any(scope.get(k) for k in ("gaps", "objectives"))):
            raise WaiverError("scope must list gaps or objectives")
        if _day(review_by) is None:
            raise WaiverError("review_by must be a YYYY-MM-DD date")
        body = {"scope": {k: sorted(scope.get(k) or []) for k in ("gaps", "objectives")},
                "justification": justification, "risk": risk, "evidence": list(evidence),
                "requested_by": requested_by, "policy_version": policy_version, "review_by": review_by}
        wid = "WV-" + hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:12]
        if wid in self._fold():
            raise WaiverError(f"{wid} was already requested")
        self._append(requested_by, "request", dict(body, waiver_id=wid))
        return wid

    def _decide(self, wid: str, by: str, action: str, note: str) -> str:
        w = self._fold().get(wid)
        if w is None:
            raise WaiverError(f"no waiver {wid}")
        if action in ("approve", "reject") and w["status"] != "REQUESTED":
            raise WaiverError(f"{wid} is {w['status']}; only a REQUESTED waiver can be decided")
        if action == "revoke" and w["status"] not in ("REQUESTED", "APPROVED"):
            raise WaiverError(f"{wid} is {w['status']}; it cannot be revoked")
        if action == "approve" and by == w["requested_by"]:
            raise WaiverError("a waiver cannot be approved by the person who requested it")
        self._append(by, action, {"waiver_id": wid, "note": note})
        return self._fold()[wid]["status"]

    def approve(self, wid: str, by: str, note: str = "") -> str:
        return self._decide(wid, by, "approve", note)

    def reject(self, wid: str, by: str, note: str = "") -> str:
        return self._decide(wid, by, "reject", note)

    def revoke(self, wid: str, by: str, note: str = "") -> str:
        return self._decide(wid, by, "revoke", note)

    def _fold(self) -> Dict[str, Dict[str, Any]]:
        ws: Dict[str, Dict[str, Any]] = {}
        for e in self.entries():
            d = e.get("data") or {}
            wid = d.get("waiver_id")
            if e["action"] == "request":
                ws[wid] = dict(d, status="REQUESTED", requested_at=e["at"], history=[e["hash"]])
            elif wid in ws:
                w = ws[wid]
                w["history"].append(e["hash"])
                if e["action"] == "approve":
                    w.update(status="APPROVED", approved_by=e["actor"], approved_at=e["at"])
                elif e["action"] == "reject":
                    w.update(status="REJECTED", rejected_by=e["actor"], rejected_at=e["at"])
                elif e["action"] == "revoke":
                    w.update(status="REVOKED", revoked_by=e["actor"], revoked_at=e["at"])
        return ws

    def states(self, as_of: str, policy_version: str) -> Dict[str, Dict[str, Any]]:
        return states(self._fold(), self.verify(), as_of, policy_version)


def states(folded: Dict[str, Dict[str, Any]], chain: Dict[str, Any], as_of: str, policy_version: str
           ) -> Dict[str, Dict[str, Any]]:
    now = _day(as_of)
    out = {}
    for wid, w in sorted(folded.items()):
        st = w["status"]
        problems = [f"missing {k}" for k in REQUIRED if w.get(k) in (None, "", [], {})]
        if st == "APPROVED":
            if not w.get("approved_by") or not w.get("approved_at"):
                problems.append("approval has no approver or time")
            if w.get("approved_by") == w.get("requested_by"):
                problems.append("approved by its requester")
            rb = _day(w.get("review_by"))
            if rb is not None and now is not None and now >= rb:
                st = "EXPIRED"
        if w.get("policy_version") != policy_version:
            problems.append(f"granted under policy {w.get('policy_version')}, assessing {policy_version}")
        if not chain.get("ok"):
            problems.append("waiver log hash chain is broken")
        out[wid] = {"waiver_id": wid, "state": st, "in_force": st == "APPROVED" and not problems,
                    "problems": problems, "scope": w.get("scope") or {}, "requested_by": w.get("requested_by"),
                    "approved_by": w.get("approved_by"), "approved_at": w.get("approved_at"),
                    "review_by": w.get("review_by"), "policy_version": w.get("policy_version"),
                    "justification": w.get("justification"), "risk": w.get("risk"),
                    "evidence": w.get("evidence") or [], "history": w.get("history") or []}
    return out


def in_force_index(ws: Dict[str, Dict[str, Any]]) -> Dict[str, List[str]]:
    """gap id or objective id -> waiver ids in force."""
    out: Dict[str, List[str]] = {}
    for wid, w in ws.items():
        if not w["in_force"]:
            continue
        for k in ("gaps", "objectives"):
            for x in (w["scope"].get(k) or []):
                out.setdefault(x, []).append(wid)
    return out
