"""The verification campaign lifecycle, end to end.

    cdir = create(root, spec, actor)                 CREATED -> VALIDATED -> PLANNED
    approve(cdir, "engineer name")                   (the Day 8 approval, unchanged)
    run(cdir, repo)                                  QUEUED -> RUNNING -> ANALYZING -> final
    analysis = analyze(cdir, repo)                   re-runnable on the kept records
    ingest(g, cdir, repo)                            into the verification graph

The vstate history is kept in the scheduler's own audit log (``audit.jsonl``,
the Day 9 hash chain) as ``vstate`` entries, so one tamper-evident log holds
both the scheduler's states and the campaign's.  ``analysis.json`` holds the
normalized results, VOE's per-execution assessments, conflicts, correlations
and the campaign assessment; its sha256 is in the final vstate entry.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from ava_evidence import manifest as M

from ..campaign import scheduler as S
from ..ingest import records as IR
from ..reliability import atomic_write_bytes
from ..store import GraphStore
from . import assess as A
from . import correlate as C
from . import graphx as GX
from . import normalize as N
from . import planner as P
from . import spec as SP
from . import stages as ST
from . import tools as T

ANALYSIS_SCHEMA = "ava-vcampaign-analysis/1.0"


class CampaignError(RuntimeError):
    pass


def _vlog(cdir: Path, actor: str, vstate: str, **data: Any) -> None:
    S._append(Path(cdir), actor, "vstate", {"vstate": vstate, **data})


def vstate(cdir: Path) -> str:
    """The campaign's state: the last vstate entry, or the scheduler's state where it is newer."""
    st = None
    for e in S.LOG.read_log(S._log(Path(cdir))):
        if e["action"] == "vstate":
            st = e["data"]["vstate"]
        elif e["data"].get("state") == "CANCELLED":
            st = "CANCELLED"
    return st or "CREATED"


def validate_only(spec: Dict[str, Any]) -> Dict[str, Any]:
    errs = SP.validate(spec)
    return {"vstate": "INVALID" if errs else "VALIDATED", "errors": errs}


def create(root: Path, spec: Dict[str, Any], actor: str = "ava-vcampaign",
           probe: Callable[[str], Dict[str, Any]] = T.probe, nonce: Optional[str] = None) -> Path:
    """Validate and plan.  An invalid spec raises SpecError listing every problem; nothing is created."""
    errs = SP.validate(spec)
    if errs:
        raise SP.SpecError("; ".join(errs))
    plan = P.plan(spec, probe=probe, nonce=nonce)
    cdir = S.create(Path(root), plan, actor)
    raw = json.dumps(spec, indent=1, sort_keys=True).encode("utf-8")
    atomic_write_bytes(cdir / "vspec.json", raw)
    sha = M.sha256_bytes(raw)
    _vlog(cdir, actor, "CREATED", spec_sha256=sha)
    _vlog(cdir, actor, "VALIDATED", errors=[])
    _vlog(cdir, actor, "PLANNED", waves=plan["vcampaign"]["waves"],
          unavailable_tools=plan["vcampaign"]["unavailable_tools"])
    return cdir


def load_spec(cdir: Path) -> Dict[str, Any]:
    raw = (Path(cdir) / "vspec.json").read_bytes()
    created = [e for e in S.LOG.read_log(S._log(Path(cdir))) if e["action"] == "vstate"
               and e["data"]["vstate"] == "CREATED"]
    if not created or created[0]["data"]["spec_sha256"] != M.sha256_bytes(raw):
        raise CampaignError("vspec.json does not match the digest recorded at creation")
    return json.loads(raw)


def approve(cdir: Path, engineer: str, note: str = "") -> str:
    return S.approve(Path(cdir), engineer, note=note)


def cancel(cdir: Path, actor: str, reason: str = "") -> str:
    st = S.cancel(Path(cdir), actor, reason)
    _vlog(cdir, actor, "CANCELLED", reason=reason)
    return st


def run_root(cdir: Path) -> Path:
    return Path(cdir) / "work"


def run(cdir: Path, repo: Path, *, actor: str = "ava-vcampaign", workers: Optional[int] = None,
        probe: Callable[[str], Dict[str, Any]] = T.probe, isolation: Optional[Dict[str, Any]] = None,
        cancel_after: Optional[int] = None, history_root: Optional[Path] = None,
        runner_wrap: Optional[Callable] = None) -> Dict[str, Any]:
    """Run an approved campaign, then analyse it.  Returns the analysis."""
    cdir = Path(cdir)
    spec = load_spec(cdir)
    if S.state(cdir) != "APPROVED":
        raise CampaignError(f"campaign is {S.state(cdir)}; it runs only after an engineer approves it")
    plan = S.load(cdir)
    w = workers or int(plan["execution_constraints"].get("max_parallel", 2))
    runner = ST.make_runner(spec, Path(repo), run_root(cdir), cdir, probe=probe, isolation=isolation)
    if runner_wrap is not None:
        runner = runner_wrap(runner)
    _vlog(cdir, actor, "QUEUED")
    _vlog(cdir, actor, "RUNNING", workers=w)
    try:
        S.run(cdir, runner, actor=actor, workers=w, adaptive=False, cancel_after=cancel_after)
    except Exception as exc:  # noqa: BLE001 - analysis still runs on whatever records were kept
        _vlog(cdir, actor, "RUNNING", error=f"{type(exc).__name__}: {exc}"[:300])
    return analyze(cdir, repo, actor=actor, history_root=history_root)


def _rows(cdir: Path) -> List[Dict[str, Any]]:
    p = Path(cdir) / "results.json"
    if not p.exists():
        return []
    return [r for r in json.loads(p.read_text(encoding="utf-8")).get("results") or [] if r.get("final")]


def load_records(cdir: Path) -> Dict[str, Dict[str, Any]]:
    out = {}
    for p in sorted((Path(cdir) / "records").glob("*.json")):
        rec = json.loads(p.read_bytes())
        out[rec["execution_id"]] = rec
    return out


def history(root: Path, design: str, exclude: str) -> List[Dict[str, Any]]:
    """Results of earlier analysed campaigns on the same design (for regression correlation)."""
    out = []
    for p in sorted(Path(root).glob("CP-*/analysis.json")):
        if p.parent.name == exclude:
            continue
        try:
            a = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if a.get("spec", {}).get("design", {}).get("name") == design:
            out += a.get("results") or []
    return out


def analyze(cdir: Path, repo: Path, *, actor: str = "ava-vcampaign",
            history_root: Optional[Path] = None) -> Dict[str, Any]:
    cdir = Path(cdir)
    spec = load_spec(cdir)
    plan = S.load(cdir)
    cid = plan["campaign_id"]
    _vlog(cdir, actor, "ANALYZING")
    records = load_records(cdir)
    rows = _rows(cdir)
    by_stage = {s["id"]: s for s in spec["stages"]}
    results: List[Dict[str, Any]] = []
    used = set()
    bases: Dict[str, Dict[str, Path]] = {}
    for st in spec["stages"]:
        srows = [r for r in rows if r["test"] == st["id"]]
        if not srows:
            results.append(N.not_run(st, cid, spec, {"outcome": "not_run", "reason": "no scheduler row"}))
            continue
        for row in srows:
            eid = row.get("execution_id")
            rec = records.get(eid) if eid else None
            if rec is None:
                results.append(N.not_run(st, cid, spec, row))
                continue
            used.add(eid)
            work = run_root(cdir) / eid
            bases[eid] = {"run": work, "repo": Path(repo)}
            results += N.normalize(rec, work, by_stage[st["id"]], spec, records)
    recs = {e: records[e] for e in sorted(used)}
    trust = A.voe_intake(cdir / "voe_store", list(recs.values()), bases)
    conflicts = C.conflicts(results, trust)
    notes = C.no_verification(results, spec)
    hist = history(history_root, spec["design"]["name"], cid) if history_root else []
    correlations = C.correlations(results, hist)
    assessment = A.assess(spec, results, trust, conflicts, notes, recs)
    final = A.final_state(spec, S.state(cdir), assessment, results)
    analysis = {"schema": ANALYSIS_SCHEMA, "campaign_id": cid, "vstate": final,
                "scheduler_state": S.state(cdir), "spec": spec, "spec_sha256": plan["vcampaign"]["spec_sha256"],
                "results": results, "voe": trust, "conflicts": conflicts, "correlations": correlations,
                "assessment": assessment, "records": {e: r["record_digest"] for e, r in recs.items()},
                "history_results": len(hist)}
    raw = json.dumps(analysis, indent=1, sort_keys=True, default=str).encode("utf-8")
    atomic_write_bytes(cdir / "analysis.json", raw)
    _vlog(cdir, actor, final, analysis_sha256=M.sha256_bytes(raw), overall=assessment["overall"])
    return analysis


def load_analysis(cdir: Path) -> Dict[str, Any]:
    raw = (Path(cdir) / "analysis.json").read_bytes()
    last = [e for e in S.LOG.read_log(S._log(Path(cdir))) if e["action"] == "vstate"
            and e["data"].get("analysis_sha256")]
    if not last or last[-1]["data"]["analysis_sha256"] != M.sha256_bytes(raw):
        raise CampaignError("analysis.json does not match the digest in the audit log")
    return json.loads(raw)


def ingest(g: GraphStore, cdir: Path, repo: Path) -> Dict[str, Any]:
    cdir = Path(cdir)
    analysis = load_analysis(cdir)
    records = {e: r for e, r in load_records(cdir).items() if e in analysis["records"]}
    bases = {e: {"run": run_root(cdir) / e, "repo": Path(repo)} for e in records}
    url = IR._repo_url(next(iter(records.values()))) if records else None
    return GX.ingest_campaign(g, analysis, records, bases, repo_url=url)


def reproduce(cdir: Path, execution_id: str, repo: Path, out: Path, confirm: bool = False,
              timeout: Optional[float] = 600) -> Dict[str, Any]:
    """Re-run one stage from its recorded command (ava_evidence.repro), in a fresh directory."""
    from ava_evidence import repro as R
    cdir = Path(cdir)
    rec = load_records(cdir).get(execution_id)
    if rec is None:
        return {"of": execution_id, "ran": False, "refused": "no such execution in this campaign"}
    pkg = R.build_package(rec, {"run": run_root(cdir) / execution_id, "repo": Path(repo)}, Path(out) / "package")
    res = R.reproduce(Path(out) / "package", Path(out) / "attempt", repo=Path(repo), confirm=confirm, timeout=timeout)
    return {**res, "package_status": pkg["status"], "package_gaps": pkg["gaps"]}


def summary(analysis: Dict[str, Any]) -> Dict[str, Any]:
    a = analysis["assessment"]
    return {"campaign_id": analysis["campaign_id"], "vstate": analysis["vstate"], "overall": a["overall"],
            "rule": a["rule"], "objectives": a["claims"]["objectives"],
            "results": {r["result_id"]: r["classification"] for r in analysis["results"]},
            "conflicts": [(c["type"], c["check"]) for c in analysis["conflicts"]],
            "correlations": [c["type"] for c in analysis["correlations"]],
            "design_correctness": a["claims"]["design_correctness"]}


def spec_from_file(path: Path) -> Dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def find(root: Path) -> Sequence[Path]:
    return sorted(p for p in Path(root).glob("CP-*") if (p / "vspec.json").exists())
