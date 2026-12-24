"""Day 14 campaign directories read back into one evidence index.

    idx = load([cdir, ...])             # analysis digest checked against the campaign audit log
    idx["executions"][eid]              # record digest, repo sources with sha256, tools, revision, VOE
    idx["results"]                      # every normalized result, with its campaign
    idx["problems"]                     # campaigns or records that could not be used, and why

Nothing is re-run and nothing is re-classified: the classification, strength and VOE
assessment are the ones Day 14 sealed.  A record whose digest no longer matches is
kept out of the index and listed under ``problems``; it never counts as evidence.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from ava_evidence import manifest as M

SCHEMA = "ava-readiness-evidence/1.0"


def _sources(rec: Dict[str, Any]) -> Dict[str, Optional[str]]:
    return {a["path"]: a.get("sha256") for a in rec.get("artifacts") or []
            if a.get("role") == "source" and a.get("base") == "repo"}


def _tools(rec: Dict[str, Any]) -> Dict[str, Optional[str]]:
    return {t.get("name"): t.get("version") for t in rec.get("tools") or [] if t.get("name") != "python"}


def execution_entry(rec: Dict[str, Any], cid: str, cdir: Optional[Path], voe: Optional[Dict[str, Any]]
                    ) -> Dict[str, Any]:
    src = rec.get("source") or {}
    test = rec.get("test") or {}
    return {"execution_id": rec["execution_id"], "campaign_id": cid, "stage": test.get("id"),
            "record_digest": rec.get("record_digest"), "config_sha256": test.get("config_sha256"),
            "config": test.get("config") or {}, "seed": rec.get("seed"),
            "revision": {"commit": src.get("commit"), "dirty": src.get("dirty")},
            "sources": _sources(rec), "tools": _tools(rec),
            "outputs": {a["path"]: a.get("sha256") for a in rec.get("artifacts") or []
                        if a.get("role") in ("output", "log") and a.get("base", "run") == "run"},
            "work": str(Path(cdir) / "work" / rec["execution_id"]) if cdir else None,
            "ended_at": (rec.get("execution") or {}).get("ended_at"),
            "upstream": [u.get("execution_id") for u in (rec.get("lineage") or {}).get("upstream") or []],
            "voe": {k: (voe or {}).get(k) for k in ("overall", "rule", "integrity", "completeness",
                                                     "reproducibility", "accepted")}}


def load(cdirs: Sequence[Path]) -> Dict[str, Any]:
    from ..vcampaign import orchestrate as VO
    idx: Dict[str, Any] = {"schema": SCHEMA, "campaigns": {}, "executions": {}, "results": [], "problems": [],
                           "conflicts": []}
    for cdir in sorted(Path(c) for c in cdirs):
        try:
            an = VO.load_analysis(cdir)
        except (OSError, ValueError, VO.CampaignError) as exc:
            idx["problems"].append({"campaign_dir": cdir.name, "problem": f"analysis not usable: {exc}"[:300]})
            continue
        cid = an["campaign_id"]
        recs = VO.load_records(cdir)
        idx["campaigns"][cid] = {"dir": str(cdir), "vstate": an.get("vstate"), "spec_sha256": an.get("spec_sha256"),
                                 "overall": (an.get("assessment") or {}).get("overall"),
                                 "design": an["spec"]["design"]["name"]}
        good = set()
        for eid, dig in sorted((an.get("records") or {}).items()):
            rec = recs.get(eid)
            if rec is None:
                idx["problems"].append({"execution_id": eid, "problem": "record named by the analysis is missing"})
                continue
            if rec.get("record_digest") != dig or M.record_digest(rec) != dig:
                idx["problems"].append({"execution_id": eid, "problem": "record does not match its digest"})
                continue
            good.add(eid)
            idx["executions"][eid] = execution_entry(rec, cid, cdir, (an.get("voe") or {}).get(eid))
        for r in an.get("results") or []:
            if r.get("execution_id") and r["execution_id"] not in good:
                continue
            idx["results"].append(dict(r))
        idx["conflicts"] += [dict(c, campaign_id=cid) for c in an.get("conflicts") or []]
    return idx


def merge(*idxs: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"schema": SCHEMA, "campaigns": {}, "executions": {}, "results": [], "problems": [],
                           "conflicts": []}
    for i in idxs:
        out["campaigns"].update(i.get("campaigns") or {})
        out["executions"].update(i.get("executions") or {})
        out["results"] += i.get("results") or []
        out["problems"] += i.get("problems") or []
        out["conflicts"] += i.get("conflicts") or []
    return out
