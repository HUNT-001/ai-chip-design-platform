"""Normalized executions for a whole campaign, and graph ingestion with them.

``campaign_executions`` turns every kept record of a campaign into an
``ava-eda-execution/1`` result (``contract.normalize_execution``), adds a
not-run entry for each stage that has no record, and checks every result
against its record (``contract.check_execution``).  A result that its record
does not back is reported in ``refused`` and never written as accepted.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from ava_evidence import manifest as M

from ..store import GraphStore
from ..vcampaign import orchestrate as O
from . import contract as C
from . import graph as EG


def campaign_executions(cdir: Path, repo: Path, observed: str = "real") -> Dict[str, Any]:
    cdir = Path(cdir)
    spec = O.load_spec(cdir)
    stages = {s["id"]: s for s in spec["stages"]}
    records = O.load_records(cdir)
    by_stage: Dict[str, List[Dict[str, Any]]] = {}
    for rec in records.values():
        by_stage.setdefault((rec.get("test") or {}).get("id"), []).append(rec)
    rows = {r.get("test_id") or r.get("test"): r for r in O._rows(cdir)}
    cid = next((r.get("campaign_id") for r in records.values() if r.get("campaign_id")), cdir.name)
    out, refused = [], []
    for sid, stage in stages.items():
        recs = sorted(by_stage.get(sid, []), key=lambda r: (r.get("execution") or {}).get("started_at") or "")
        if not recs:
            n = C.not_run_execution(stage, rows.get(sid) or {}, cid)
            errs = C.check_execution(n, None)
            (refused if errs else out).append({**n, "check": errs} if errs else n)
            continue
        for rec in recs:
            work = O.run_root(cdir) / rec["execution_id"]
            n = C.normalize_execution(rec, work if work.is_dir() else None, stage, spec, repo=Path(repo),
                                      records=records, observed=observed)
            errs = C.check_execution(n, rec)
            if errs:
                refused.append({**n, "check": errs})
            else:
                out.append(n)
    return {"schema": "ava-eda-executions/1", "campaign_id": cid, "executions": out, "refused": refused}


def write(cdir: Path, doc: Dict[str, Any]) -> Path:
    p = Path(cdir) / "executions.json"
    p.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return p


def ingest(g: GraphStore, cdir: Path, repo: Path) -> Dict[str, Any]:
    """Day 14's campaign ingestion, then the lifecycle and counterexample annotations."""
    base = O.ingest(g, cdir, repo)
    doc = campaign_executions(cdir, repo)
    ann = EG.annotate(g, doc["executions"], O.load_analysis(cdir)["results"])
    return {**base, "eda": ann, "refused": len(doc["refused"])}


def digest(doc: Dict[str, Any]) -> str:
    return M.sha256_bytes(M.canonical_json(doc))
