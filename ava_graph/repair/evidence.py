"""Read one Day 14 campaign as evidence: results, records, executions and their logs.

``load_campaign(cdir, repo)`` collects what the later steps read, without
re-running anything:

* ``analysis``: the Day 14 analysis (normalised results, VOE intake, conflicts)
* ``records``: the sealed records by execution id
* ``executions``: the Day 13 normalised executions (error class, lifecycle, VOE state)
* ``run_root``: where each execution's working directory is

Log text is read only through ``log_text``, which returns a file's text only
when its bytes still match the sha256 the record holds (the Day 14 rule), so
an edited log cannot change a triage or a diagnosis.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from ava_evidence import manifest as M

from ..vcampaign import normalize as N

SIM_MISMATCH = re.compile(r"MISMATCH\s+(?:(\w+)\s+)?op=(\d+)\s+a=([0-9a-fxzXZ]{8})\s+b=([0-9a-fxzXZ]{8})"
                          r"(?:\s+(?:y|got)=([0-9a-fxzXZ]+))?(?:\s+(?:g|want)=([0-9a-fxzXZ]+))?")
GENERIC_MISMATCH = re.compile(r"^(?:MISMATCH|ERROR|FAIL)\b[^\n]{0,200}$", re.M)
ASSERT_AT = re.compile(r"(?:Assert(?:ion)? failed in \S+?:?\s*|%Error:\s*)([\w./-]+\.s?vh?):(\d+)")
LOGS = ("sim.log", "bmc.log", "induction.log", "yosys.log")


def load_campaign(cdir: Path, repo: Path) -> Dict[str, Any]:
    from ..eda import executions as EX
    from ..vcampaign import orchestrate as O
    cdir = Path(cdir)
    analysis = O.load_analysis(cdir)
    records = O.load_records(cdir)
    try:
        exes = {e["execution_id"]: e for e in EX.campaign_executions(cdir, repo)["executions"] if e.get("execution_id")}
    except Exception as exc:  # noqa: BLE001 - a missing Day 13 view lowers certainty, it does not stop triage
        exes = {"__error__": {"error": f"{type(exc).__name__}: {exc}"[:200]}}
    return {"cdir": str(cdir), "campaign_id": analysis.get("campaign_id"), "analysis": analysis, "records": records,
            "executions": exes, "run_root": str(O.run_root(cdir)), "spec": O.load_spec(cdir)}


def work_dir(view: Dict[str, Any], eid: Optional[str]) -> Optional[Path]:
    if not eid or not view.get("run_root"):
        return None
    p = Path(view["run_root"]) / eid
    return p if p.is_dir() else None


def log_text(view: Dict[str, Any], eid: Optional[str]) -> str:
    """Every hash-checked log of one execution, joined (empty if none can be trusted)."""
    if eid and eid in (view.get("_unchecked_logs") or {}):
        return view["_unchecked_logs"][eid]      # handmade views in unit tests only; never hash-checked
    rec = (view.get("records") or {}).get(eid or "")
    work = work_dir(view, eid)
    if not rec or work is None:
        return ""
    parts = []
    for name in ("stdout.txt", "stderr.txt"):
        t = N._read(rec, work, f".evidence_logs/{eid}/{name}")
        if t:
            parts.append(t)
    for p in LOGS:
        t = N._read(rec, work, p)
        if t:
            parts.append(t)
    return "\n".join(parts)


def mismatches(text: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Mismatch lines a self-checking testbench printed: op, operands, observed and expected values."""
    out = []
    for m in SIM_MISMATCH.finditer(text or ""):
        out.append({"testcase": m.group(1), "op": int(m.group(2)), "a": m.group(3).lower(), "b": m.group(4).lower(),
                    "observed": (m.group(5) or "").lower() or None, "expected": (m.group(6) or "").lower() or None,
                    "line": m.group(0)[:200]})
        if len(out) >= limit:
            break
    return out


def has_unknown_bits(values: List[Optional[str]]) -> bool:
    return any(v and re.search(r"[xz]", v) for v in values)


def tool_locations(text: str) -> List[Dict[str, Any]]:
    """file:line references a tool printed (an assertion location, a compiler error)."""
    seen, out = set(), []
    for m in ASSERT_AT.finditer(text or ""):
        k = (m.group(1), int(m.group(2)))
        if k not in seen:
            seen.add(k)
            out.append({"path": m.group(1), "line": int(m.group(2)), "text": m.group(0)[:200]})
    return out


def source_hashes(rec: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Repo-relative source paths the record hashed, with their sha256."""
    return {a["path"]: a["sha256"] for a in (rec or {}).get("artifacts") or []
            if a.get("role") == "source" and a.get("base") == "repo" and a.get("sha256")}


def record_ok(rec: Optional[Dict[str, Any]]) -> bool:
    return bool(rec) and rec.get("record_digest") == M.record_digest(rec)


def provenance(rec: Optional[Dict[str, Any]], eid: Optional[str]) -> str:
    """The graph's provenance string for one record."""
    if rec and eid:
        return f"record:{eid}@{rec.get('record_digest')}"
    return f"derived:no-record-{eid or 'none'}"
