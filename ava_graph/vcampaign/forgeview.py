"""What Forge (AVA Triage for Jira) shows for a verification campaign, from the campaign's own files.

Forge is a separate repository; this module builds the documents the graph
API returns for it (``vcampaign_status``, ``vcampaign_results``), so a Forge
panel reads the same facts the CLI prints.  Each stage is shown in exactly
one of: PLANNED, QUEUED, RUNNING, COMPLETED, FAILED, SKIPPED, NOT_RUN,
TIMED_OUT, CANCELLED, INVALID_EVIDENCE.  Nothing here runs a tool: launching
stays outside the service (Day 8 rule: the API has no run operation).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..campaign import scheduler as S
from . import orchestrate as O

_FROM_RESULT = {"PASS": "COMPLETED", "FAIL": "COMPLETED", "ERROR": "FAILED", "TIMEOUT": "TIMED_OUT",
                "CANCELLED": "CANCELLED", "SKIPPED": "SKIPPED", "NOT_RUN": "NOT_RUN", "INCONCLUSIVE": "COMPLETED",
                "UNPROVEN": "COMPLETED", "INVALID": "INVALID_EVIDENCE", "INCOMPLETE": "FAILED"}


def stage_states(cdir: Path, analysis: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    plan = S.load(cdir)
    sched = S.state(cdir)
    rows = {}
    res = Path(cdir) / "results.json"
    if res.exists():
        for r in json.loads(res.read_text(encoding="utf-8")).get("results") or []:
            if r.get("final"):
                rows[r["test"]] = r
    by_stage: Dict[str, List[Dict[str, Any]]] = {}
    for r in (analysis or {}).get("results") or []:
        by_stage.setdefault(r["stage"], []).append(r)
    started = {d.name for d in (Path(cdir) / "work").glob("*")} if (Path(cdir) / "work").is_dir() else set()
    cid = plan["campaign_id"]
    out = []
    for s in plan["selected_tests"]:
        sid = s["test"]
        rs = by_stage.get(sid) or []
        if rs:
            worst = sorted({_FROM_RESULT[r["classification"]] for r in rs})
            state = "INVALID_EVIDENCE" if "INVALID_EVIDENCE" in worst else (
                "FAILED" if "FAILED" in worst else worst[0])
        elif sid in rows:
            state = {"pass": "COMPLETED", "fail": "COMPLETED", "blocked": "NOT_RUN",
                     "cancelled": "CANCELLED"}.get(rows[sid]["outcome"], "FAILED")
        elif sched == "STARTED":
            state = "RUNNING" if any(d.startswith(f"{cid}-{sid}-r") for d in started) else "QUEUED"
        elif sched in ("APPROVED", "QUEUED"):
            state = "QUEUED"
        elif sched == "CANCELLED":
            state = "CANCELLED"
        else:
            state = "PLANNED"
        out.append({"stage": sid, "kind": s.get("kind"), "state": state, "requires": s["requires"],
                    "tools": s.get("tools"), "tools_available": s.get("tools_available"),
                    "objectives": s.get("objectives"), "why": s.get("why"),
                    "results": [{"result_id": r["result_id"], "classification": r["classification"],
                                 "strength": r.get("strength"), "reason": r.get("reason"),
                                 "execution_id": r.get("execution_id")} for r in rs]})
    return out


def status(cdir: Path) -> Dict[str, Any]:
    cdir = Path(cdir)
    try:
        analysis = O.load_analysis(cdir) if (cdir / "analysis.json").exists() else None
    except O.CampaignError as exc:
        return {"campaign_id": cdir.name, "vstate": "UNTRUSTED", "problem": str(exc)}
    plan = S.load(cdir)
    doc = {"campaign_id": cdir.name, "vstate": O.vstate(cdir), "scheduler_state": S.state(cdir),
           "design": plan["vcampaign"]["design"], "plan": {"waves": plan["vcampaign"]["waves"],
                                                           "unavailable_tools": plan["vcampaign"]["unavailable_tools"],
                                                           "warnings": plan["vcampaign"]["warnings"]},
           "stages": stage_states(cdir, analysis), "audit_chain": S.LOG.verify_log(S._log(cdir)),
           "launch": "approve with campaign_decision; execution starts outside this service "
                     "(python -m ava_graph.vcampaign run)"}
    if analysis:
        a = analysis["assessment"]
        doc["assessment"] = {"overall": a["overall"], "rule": a["rule"], "dimensions": a["dimensions"],
                             "objectives": a["claims"]["objectives"],
                             "design_correctness": a["claims"]["design_correctness"],
                             "conflicts": [{"type": c["type"], "explanation": c["explanation"]}
                                           for c in analysis["conflicts"]]}
    return doc


def results(cdir: Path) -> Dict[str, Any]:
    a = O.load_analysis(Path(cdir))
    reproduce = {eid: f"python -m ava_graph.vcampaign reproduce {Path(cdir).name} {eid} --repo <checkout> --confirm"
                 for eid in a["records"]}
    return {"campaign_id": a["campaign_id"], "vstate": a["vstate"], "results": a["results"],
            "voe": a["voe"], "conflicts": a["conflicts"], "correlations": a["correlations"],
            "assessment": a["assessment"], "reproduce": reproduce}
