"""AVA execution records (ava-evidence/1.x) into the graph.

Each record is validated and assessed with the Day 3 library on the way in
(``ava_evidence.validate`` and ``ava_evidence.trust``).  The graph keeps the
assessment as an Assessment node tied to the record's digest, so a reader can
always see how far a fact can be trusted, and nothing in the graph can make
it stronger:

* a record that is unsealed, altered or of an unknown major version is not
  ingested at all; it is reported as quarantined, as VOE's intake does
* the same execution_id with a different digest is a conflict, never an
  overwrite
* a bug report or coverage file is read only when its bytes still match the
  sha256 the record holds; otherwise the failures it lists are not ingested,
  and the report says why

What a record does not say is not added.  A record with no seed gets no Seed
edge; a record with no campaign_id gets no Campaign; a commit that is not in
the graph's git history gets a Commit node with only its sha.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from ava_evidence import manifest as m
from ava_evidence import trust as t
from ava_evidence import validate as v

from .. import schema as S
from .. import signature as sig
from ..store import GraphStore

READ_ROLES = ("input", "source", "config")
BUG_REPORT_NAMES = ("bug_report.json",)
COVERAGE_NAMES = ("coverage_summary.json",)
MAX_FAILURES_PER_REPORT = 500
MAX_REPORT_BYTES = 8_000_000


@dataclass
class IngestResult:
    execution_id: Optional[str]
    status: str                        # ingested | unchanged | quarantined | conflict
    reason: str = ""
    trust: Optional[str] = None
    failures: int = 0
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


def _prov(rec: Dict[str, Any]) -> str:
    return f"record:{rec['execution_id']}@{rec['record_digest']}"


def _read_checked(bases: Dict[str, Path], art: Dict[str, Any], limit: int) -> Optional[bytes]:
    """The artifact's bytes, only if they still hash to what the record says."""
    path = m.resolve_artifact(bases, art)
    if path is None or not path.is_file() or not art.get("sha256"):
        return None
    if path.stat().st_size > limit:
        return None
    data = path.read_bytes()
    return data if m.sha256_bytes(data) == art["sha256"] else None


def _repo_url(rec: Dict[str, Any]) -> str:
    return (rec.get("source") or {}).get("repo") or "unknown"


def ingest_record(g: GraphStore, rec: Dict[str, Any], bases: m.Bases = None,
                  store=None) -> IngestResult:
    eid = rec.get("execution_id") if isinstance(rec, dict) else None
    val = v.validate(rec, base_dir=bases, lookup=store.get if store is not None else None)
    if val.state == v.INVALID:
        codes = [f.code for f in val.findings if f.severity == "invalid"][:5]
        return IngestResult(eid, "quarantined", "record is not usable as a record: " + ", ".join(codes))
    existing = g.find("Execution", id=eid)
    if existing:
        old = g.nodes[existing]["props"].get("record_digest")
        if old and old != rec["record_digest"]:
            return IngestResult(eid, "conflict",
                                f"execution_id {eid} is already in the graph with digest {old[:12]}")
        if old == rec["record_digest"] and g.nodes[existing]["props"].get("ingest_complete") is not False:
            return IngestResult(eid, "unchanged", trust=g.nodes[existing]["props"].get("trust"))
        # same digest but an earlier ingest stopped half-way: run it again (every write is an upsert)
    a = t.assess(rec, base_dir=bases, store=store, validation=val)
    bdirs = m.base_dirs(bases)
    prov = [_prov(rec)]
    ex = rec.get("execution") or {}
    res = IngestResult(eid, "ingested", trust=a.overall)

    xid, _ = g.upsert_node("Execution", {"id": eid}, {
        "activity": rec.get("activity"), "producer": rec.get("producer"),
        "schema": rec.get("schema"), "record_digest": rec["record_digest"],
        "outcome": ex.get("outcome"), "exit_status": ex.get("exit_status"),
        "exit_semantics": ex.get("exit_semantics"), "observed_by": ex.get("observed_by"),
        "started_at": ex.get("started_at"), "ended_at": ex.get("ended_at"),
        "trust": a.overall, "trust_rule": a.rule, "stub": False, "ingest_complete": False})

    test = rec.get("test") or {}
    tid, _ = g.upsert_node("Test", {"id": str(test.get("id"))})
    g.upsert_edge("EXECUTION_RUNS_TEST", xid, tid, strength=S.RECORDED, provenance=prov)
    if rec.get("campaign_id"):
        cid, _ = g.upsert_node("Campaign", {"id": str(rec["campaign_id"])})
        g.upsert_edge("EXECUTION_IN_CAMPAIGN", xid, cid, strength=S.RECORDED, provenance=prov)
        g.upsert_edge("CAMPAIGN_CONTAINS_TEST", cid, tid, strength=S.RECORDED, provenance=prov)
    if test.get("config_sha256"):
        cfg = json.dumps(test.get("config") or {}, sort_keys=True)
        fid, _ = g.upsert_node("Configuration", {"sha256": test["config_sha256"]}, {"config": cfg})
        g.upsert_edge("EXECUTION_USES_CONFIGURATION", xid, fid, strength=S.RECORDED, provenance=prov)
    if rec.get("seed") is not None:
        sid, _ = g.upsert_node("Seed", {"value": str(rec["seed"])})
        g.upsert_edge("EXECUTION_USES_SEED", xid, sid, strength=S.RECORDED, provenance=prov)
    for tool in rec.get("tools") or []:
        if isinstance(tool, dict) and tool.get("name"):
            tvid, _ = g.upsert_node("ToolVersion", {"name": str(tool["name"]),
                                                    "version": str(tool.get("version"))})
            g.upsert_edge("EXECUTION_USES_TOOL", xid, tvid, strength=S.RECORDED, provenance=prov)

    src = rec.get("source") or {}
    commit_id = None
    if src.get("commit"):
        repo = _repo_url(rec)
        rid, _ = g.upsert_node("Repository", {"url": repo})
        rvid, _ = g.upsert_node("Revision", {"repo": repo, "commit": src["commit"],
                                             "dirty": src.get("dirty")},
                                {"dirty_paths": list(src.get("dirty_paths") or [])[:50]})
        g.upsert_edge("EXECUTION_AT_REVISION", xid, rvid, strength=S.RECORDED, provenance=prov)
        commit_id, _ = g.upsert_node("Commit", {"sha": src["commit"]})
        g.upsert_edge("REVISION_OF_COMMIT", rvid, commit_id, strength=S.RECORDED, provenance=prov)
        if src.get("dirty") is not False:
            res.notes.append("source tree was dirty or its state unknown: the commit alone "
                             "does not describe what ran")

    # evidence and the assessment that rests on it
    asid, _ = g.upsert_node("Assessment", {"execution": eid, "record_digest": rec["record_digest"]},
                            {"overall": a.overall, "rule": a.rule, "outcome": a.execution_outcome,
                             "completeness": a.evidence_completeness,
                             "integrity": a.evidence_integrity,
                             "reproducibility": a.reproducibility,
                             "independent": a.independent_verification,
                             "reasons": a.reasons[:20]})
    dprov = [f"derived:ava_evidence.trust.assess@{rec['record_digest']}"]
    g.upsert_edge("ASSESSMENT_OF_EXECUTION", asid, xid, strength=S.DERIVED, provenance=dprov)
    supported = {e.get("sha256") for e in a.evidence if e.get("sha256")}
    for art in rec.get("artifacts") or []:
        if not isinstance(art, dict) or not art.get("sha256"):
            continue
        evid, _ = g.upsert_node("Evidence", {"sha256": art["sha256"]},
                                {"path": art.get("path"), "size": art.get("size")})
        kind = "EXECUTION_READS_EVIDENCE" if art.get("role") in READ_ROLES \
            else "EXECUTION_PRODUCES_EVIDENCE"
        g.upsert_edge(kind, xid, evid, strength=S.RECORDED, provenance=prov,
                      props={"role": art.get("role"), "path": art.get("path"),
                             "base": art.get("base", "run")})
        if art["sha256"] in supported:
            g.upsert_edge("EVIDENCE_SUPPORTS_ASSESSMENT", evid, asid, strength=S.DERIVED,
                          provenance=dprov)

    if ex.get("exit_status") is None or ex.get("outcome") == "error" \
            or ex.get("observed_by") == "engine_error":
        kind = ex.get("error") or ("exit_outside_contract" if ex.get("outcome") == "error"
                                   else "no_exit_status")
        exid, _ = g.upsert_node("Exception", {"execution": eid, "kind": str(kind)},
                                {"exit_status": ex.get("exit_status")})
        g.upsert_edge("EXCEPTION_OCCURS_IN_EXECUTION", exid, xid, strength=S.RECORDED,
                      provenance=prov)

    for ref in rec.get("evidence_refs") or []:
        if isinstance(ref, dict) and ref.get("execution_id"):
            oid, _ = g.upsert_node("Execution", {"id": str(ref["execution_id"])})
            g.upsert_edge("EXECUTION_CITES_EXECUTION", xid, oid, strength=S.RECORDED,
                          provenance=prov, props={"record_digest": ref.get("record_digest")})
    of = (rec.get("reproduction") or {}).get("of")
    if of:
        oid, _ = g.upsert_node("Execution", {"id": str(of)})
        g.upsert_edge("EXECUTION_REPRODUCES_EXECUTION", xid, oid, strength=S.RECORDED,
                      provenance=prov)

    for art in rec.get("artifacts") or []:
        if not isinstance(art, dict) or art.get("role") != "output":
            continue
        name = str(art.get("path", "")).rsplit("/", 1)[-1]
        if name in BUG_REPORT_NAMES:
            res.failures += _ingest_bug_report(g, rec, art, bdirs, xid, commit_id, res)
        elif name in COVERAGE_NAMES:
            _ingest_coverage(g, rec, art, bdirs, xid, res)
    g.upsert_node("Execution", {"id": eid}, {"ingest_complete": True})
    return res


def _ingest_bug_report(g: GraphStore, rec, art, bdirs, xid, commit_id, res: IngestResult) -> int:
    data = _read_checked(bdirs, art, MAX_REPORT_BYTES)
    if data is None:
        res.notes.append(f"{art.get('path')}: not read (missing, too large or changed since "
                         f"the record); its failures are not in the graph")
        return 0
    try:
        doc = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        res.notes.append(f"{art.get('path')}: not JSON")
        return 0
    if not isinstance(doc, dict) or not isinstance(doc.get("mismatches"), list):
        res.notes.append(f"{art.get('path')}: no mismatches[] list")
        return 0
    g.upsert_node("Execution", {"id": rec["execution_id"]}, {
        "not_observed": [str(r) for r in (doc.get("incomplete_reasons") or [])][:50],
        "report_status": doc.get("status")})
    prov = [_prov(rec), f"file:{art.get('path')}@{art['sha256']}"]
    evid = S.node_id("Evidence", {"sha256": art["sha256"]})
    n = 0
    for i, mm in enumerate(doc["mismatches"][:MAX_FAILURES_PER_REPORT]):
        if not isinstance(mm, dict):
            continue
        s = sig.of_mismatch(mm)
        entry = mm.get("rtl_entry") or mm.get("iss_entry") or {}
        fid, _ = g.upsert_node("Failure", {"execution": rec["execution_id"], "index": i}, {
            "type": s["type"], "field": s["field"], "mnemonic": s["mnemonic"],
            "signature": s["signature"], "step": mm.get("step"), "pc": entry.get("pc"),
            "disasm": entry.get("disasm"), "instr": entry.get("instr"),
            "rtl_value": _str(mm.get("rtl_value")), "iss_value": _str(mm.get("iss_value")),
            "severity": mm.get("severity"), "description": mm.get("description")})
        g.upsert_edge("FAILURE_OCCURS_IN_EXECUTION", fid, xid, strength=S.RECORDED, provenance=prov)
        g.upsert_edge("FAILURE_REPORTED_IN_EVIDENCE", fid, evid, strength=S.RECORDED, provenance=prov)
        bid, _ = g.upsert_node("Bug", {"signature": s["signature"]},
                               {"type": s["type"], "field": s["field"], "mnemonic": s["mnemonic"]})
        g.upsert_edge("BUG_ASSOCIATED_WITH_FAILURE", bid, fid, strength=S.DERIVED,
                      provenance=[f"derived:signature@{s['signature']}"])
        if commit_id:
            g.upsert_edge("COMMIT_PRECEDES_FAILURE", commit_id, fid, strength=S.RECORDED,
                          provenance=[_prov(rec)])
        n += 1
    if len(doc["mismatches"]) > MAX_FAILURES_PER_REPORT:
        res.notes.append(f"{art.get('path')}: only the first {MAX_FAILURES_PER_REPORT} of "
                         f"{len(doc['mismatches'])} mismatches ingested")
    return n


def _ingest_coverage(g: GraphStore, rec, art, bdirs, xid, res: IngestResult) -> None:
    data = _read_checked(bdirs, art, MAX_REPORT_BYTES)
    if data is None:
        res.notes.append(f"{art.get('path')}: coverage not read (missing or changed)")
        return
    try:
        doc = json.loads(data.decode("utf-8"))
        covered, total = len(doc["covered_bins"]), len(doc["total_bins"])
    except (ValueError, UnicodeDecodeError, KeyError, TypeError):
        res.notes.append(f"{art.get('path')}: no covered_bins/total_bins")
        return
    cid, _ = g.upsert_node("Coverage", {"execution": rec["execution_id"], "metric": "functional_bins"},
                           {"covered": covered, "total": total})
    g.upsert_edge("EXECUTION_REPORTS_COVERAGE", xid, cid, strength=S.RECORDED,
                  provenance=[_prov(rec), f"file:{art.get('path')}@{art['sha256']}"])


def _str(x: Any) -> Optional[str]:
    return None if x is None else (x if isinstance(x, str) else json.dumps(x, sort_keys=True))


def find_records(root: Path) -> List[Path]:
    """Every ``execution_record.json`` under ``root``, and ``records/*.json`` of a store."""
    root = Path(root)
    found = sorted(root.rglob("execution_record.json"))
    store_dir = root / "records"
    if store_dir.is_dir():
        found += sorted(store_dir.glob("*.json"))
    return found
