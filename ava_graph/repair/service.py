"""The Day 16 loop as calls on one case directory.

    case = diagnose(repo, catalog_path, failing_cdir, case_root, baseline_cdir=..., baseline_rev=...)
    case = run_experiments(case, repo, engineer, budget_s=120)
    out = repair_group(case, group_id, repo, engineer, approved_by="Name")      # generate, screen, validate,
                                                                                # assess, VOE, review state
    panel = forge_panel(case)

A case directory holds one investigation and never changes the evidence it
was built from::

    case.json             manifest: revisions, campaign paths, digests of every file below
    triage.json           every non-passing result, classified (triage.py)
    correlation.json      pairwise relations, groups, regression status (correlate.py)
    localization.json     candidate regions per failure at the failing revision (localize.py)
    rootcause.json        ranked hypotheses per group (rootcause.py), updated by experiments
    experiments/          proposals, results and restore diffs (experiments.py)
    candidates/RP-*/      request, candidate, patch.diff, audit log, screen, validation, assessment

Nothing here pushes, merges or edits a tracked branch; every run happens in a
sandbox worktree, and a repair reaches APPROVED only through ``assess.decide``.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from ava_evidence import manifest as M

from ..planning import knowledge as K
from ..planning import revdiff as D
from . import assess as AS
from . import correlate as CO
from . import evidence as EV
from . import experiments as XP
from . import localize as LO
from . import repair as RP
from . import rootcause as RC
from . import triage as TR
from . import validate as VA

SCHEMA = "ava-repair-case/1.0"


def _save(case: Path, name: str, obj: Any) -> str:
    p = Path(case) / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
    return M.sha256_file(p)


def _load(case: Path, name: str) -> Any:
    return json.loads((Path(case) / name).read_text(encoding="utf-8"))


def _manifest(case: Path, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    case = Path(case)
    man = _load(case, "case.json") if (case / "case.json").exists() else {}
    man.update(extra or {})
    man["artifacts"] = {n: M.sha256_file(case / n) for n in ("triage.json", "correlation.json", "localization.json",
                                                            "rootcause.json") if (case / n).exists()}
    _save(case, "case.json", man)
    return man


def _context(repo: Path, catalog_path: str, rev: str) -> Dict[str, Any]:
    tree = D.GitTree(repo, rev)
    cat = json.loads(tree.read(catalog_path) or "{}")
    roots = cat["design"].get("roots") or [catalog_path.rsplit("/", 1)[0] + "/"]
    files = {p: tree.read(p) or "" for p in tree.paths(sorted(set(roots) | {catalog_path.rsplit("/", 1)[0] + "/"}))}
    return {"catalog": cat, "files": files, "model": K.build(cat, files), "commit": tree.commit}


def _history_entry(v: Dict[str, Any], revision: Optional[str]) -> Dict[str, Any]:
    """One earlier campaign for regression status: its results, each with the source hashes its record read."""
    recs = v.get("records") or {}
    rows = [dict(r, source_hashes=EV.source_hashes(recs.get(r.get("execution_id") or ""))) for r in
            v["analysis"].get("results") or []]
    return {"revision": revision, "results": rows, "voe": v["analysis"].get("voe") or {}}


def diagnose(repo: Path, catalog_path: str, failing_cdir: Path, case_root: Path, *,
             baseline_cdir: Optional[Path] = None, baseline_rev: Optional[str] = None,
             history: Optional[List[Dict[str, Any]]] = None, structure: bool = True) -> Path:
    repo = Path(repo)
    fv = EV.load_campaign(Path(failing_cdir), repo)
    frev = next((r.get("revision", {}).get("commit") for r in fv["analysis"].get("results") or []
                 if (r.get("revision") or {}).get("commit")), None)
    if not frev:
        raise ValueError("the failing campaign records no source commit")
    ctx = _context(repo, catalog_path, frev)
    cat, files, model = ctx["catalog"], ctx["files"], ctx["model"]
    base = None
    hk = None
    hist = list(history or [])
    if baseline_cdir is not None:
        bv = EV.load_campaign(Path(baseline_cdir), repo)
        brev = baseline_rev or next((r.get("revision", {}).get("commit") for r in bv["analysis"].get("results") or []
                                     if (r.get("revision") or {}).get("commit")), None)
        roots = sorted(set(cat["design"].get("roots") or []) | {catalog_path.rsplit("/", 1)[0] + "/"})
        diff = D.diff(D.GitTree(repo, brev), D.GitTree(repo, frev), roots)
        base = {"view": bv, "diff": diff, "revision": brev}
        hk = LO.hunks(repo, brev, frev, roots)
        hist.append(_history_entry(bv, brev))
    tri = TR.triage(fv, cat, model, base)
    cor = CO.correlate(tri["failures"], hist)
    st = None
    if structure:
        order = cat["design"]["sources"]
        st = LO.verilator_structure(files, cat["design"]["top"], order)
    locs = {f["failure_id"]: LO.localize(f, files, frev, model, hk, st) for f in tri["failures"]
            if f["category"] in ("DESIGN", "INCONCLUSIVE", "VERIFICATION")}
    fails = {f["failure_id"]: f for f in tri["failures"]}
    rctx = {"view": fv, "regression": cor["regression"], "baseline": base, "hunks": hk, "model": model,
            "owner": K.stage_owner(cat)}
    reports = [RC.analyse(g, fails, locs, rctx) for g in cor["groups"]]
    cid = "CASE-" + hashlib.sha256(f"{fv['campaign_id']}|{(base or {}).get('revision')}".encode()).hexdigest()[:12]
    case = Path(case_root) / cid
    case.mkdir(parents=True, exist_ok=True)
    _save(case, "triage.json", tri)
    _save(case, "correlation.json", cor)
    _save(case, "localization.json", {"structure": {k: v for k, v in (st or {}).items() if k != "modules"},
                                      "failures": locs})
    _save(case, "rootcause.json", {"schema": "ava-rootcause-set/1.0", "groups": reports})
    _manifest(case, {"schema": SCHEMA, "case_id": cid, "repo": str(repo), "catalog_path": catalog_path,
                     "failing_campaign": str(failing_cdir), "failing_revision": frev,
                     "baseline_campaign": str(baseline_cdir) if baseline_cdir else None,
                     "baseline_revision": (base or {}).get("revision")})
    return case


def _group_report(case: Path, gid: str) -> Dict[str, Any]:
    for r in _load(case, "rootcause.json")["groups"]:
        if r["group_id"] == gid:
            return r
    raise KeyError(gid)


def run_experiments(case: Path, repo: Path, engineer: str, *, budget_s: float = 120.0,
                    group_ids: Optional[List[str]] = None, executor_factory: Any = None,
                    allow_revert: bool = True) -> Dict[str, Any]:
    """``allow_revert=False`` plans no REVERT_REGION run, so no diagnosis rests on restoring the baseline."""
    case = Path(case)
    man = _load(case, "case.json")
    ctx = _context(Path(repo), man["catalog_path"], man["failing_revision"])
    tri = _load(case, "triage.json")
    fails = {f["failure_id"]: f for f in tri["failures"]}
    hk = LO.hunks(Path(repo), man["baseline_revision"], man["failing_revision"]) if man.get("baseline_revision") \
        else []
    measured = {}
    brtl = None
    if man.get("baseline_revision"):
        bt = D.GitTree(Path(repo), man["baseline_revision"])
        parts = []
        for pth in ctx["catalog"]["design"]["sources"]:
            old_t, new_t = ctx["files"].get(pth), bt.read(pth)
            if old_t is not None and new_t is not None and old_t != new_t:
                parts.append(RP.unified(pth, old_t, new_t))
        brtl = "".join(parts)
    rs = _load(case, "rootcause.json")
    done = []
    for i, rep in enumerate(rs["groups"]):
        if group_ids and rep["group_id"] not in group_ids:
            continue
        if rep.get("status") == "NOT_APPLICABLE":
            continue
        xctx = {"catalog": ctx["catalog"], "revision": man["failing_revision"], "hunks": hk, "files": ctx["files"],
                "baseline_revision": man.get("baseline_revision"), "measured": measured,
                "baseline_rtl_diff": brtl, "allow_revert": allow_revert,
                "ran": sorted({f["test"] for f in tri["failures"] if f.get("test")})}
        props = XP.propose(rep, fails, xctx)
        chosen = XP.choose(props, budget_s)
        _save(case, f"experiments/{rep['group_id']}-proposals.json",
              {"proposals": [{k: v for k, v in p.items() if k != "diff"} for p in props],
               "chosen": [p["experiment_id"] for p in chosen], "budget_s": budget_s})
        for p in chosen:
            res = XP.run(p, Path(repo), ctx["catalog"], case, engineer, executor_factory=executor_factory)
            rep = RC.apply_experiment(rep, res)
            done.append(res)
        rs["groups"][i] = rep
    _save(case, "rootcause.json", rs)
    _manifest(case)
    return {"case": str(case), "experiments": [{k: d.get(k) for k in ("experiment_id", "type", "summary",
                                                                     "verdicts")} for d in done],
            "groups": [{"group_id": r["group_id"], "status": r["status"], "top": r.get("top")} for r in rs["groups"]]}


def _basis(cdir: Path) -> Dict[str, Any]:
    rec = json.loads((Path(cdir) / "candidate.json").read_text(encoding="utf-8"))
    return {"strategy": rec.get("strategy"), "basis": rec.get("basis")}


def repair_group(case: Path, gid: str, repo: Path, engineer: str, *, approved_by: str, max_validations: int = 2,
                 max_screen: int = 12, executor_factory: Any = None, full_regression: bool = False,
                 allow_restore: bool = True, sandbox: str = "bwrap") -> Dict[str, Any]:
    case = Path(case)
    man = _load(case, "case.json")
    ctx = _context(Path(repo), man["catalog_path"], man["failing_revision"])
    tri = _load(case, "triage.json")
    fails = {f["failure_id"]: f for f in tri["failures"]}
    locs = _load(case, "localization.json")["failures"]
    rep = _group_report(case, gid)
    hk = LO.hunks(Path(repo), man["baseline_revision"], man["failing_revision"]) if man.get("baseline_revision") \
        else []
    req = RP.request(rep, fails, locs, ctx["files"], man["failing_revision"], hk, ctx["catalog"], ctx["model"])
    _save(case, f"requests/{req['request_id']}.json", req)
    gen = RP.generate(req, Path(repo), case / "candidates", ctx["files"], allow_restore=allow_restore)
    out = {"group_id": gid, "request_id": req["request_id"], "generation": gen["status"],
           "reason": gen.get("reason"), "engine": RP.ENGINE, "candidates": [], "screened": 0, "validated": 0,
           "restore": gen.get("restore")}
    if not gen["candidates"]:
        return out
    tests = sorted({fails[i]["test"] for i in rep["members"] if fails[i].get("test")})
    passed = []
    fresh = []
    for cdir in gen["candidates"]:
        st = RP.state(Path(cdir))
        if st == "GENERATED":
            fresh.append(cdir)
        else:
            out["candidates"].append({"candidate": Path(cdir).name, "state": st, **_basis(Path(cdir)),
                                      "note": "same diff already handled for another group; not re-validated"})
            if st in ("REQUIRES_HUMAN_REVIEW", "APPROVED"):
                out["for_review"] = Path(cdir).name
    if out.get("for_review"):
        return out
    gen = dict(gen, candidates=fresh)
    for cdir in gen["candidates"][:max_screen]:
        s = VA.screen(Path(cdir), Path(repo), ctx["catalog"], case / "screens", engineer, tests,
                      executor_factory=executor_factory)
        out["screened"] += 1
        out["candidates"].append({"candidate": Path(cdir).name, "screen": s["tests"], "screen_passed": s["passed"],
                                  **_basis(Path(cdir))})
        if s["passed"]:
            passed.append(cdir)
            if len(passed) >= max_validations:
                break
    for cdir in gen["candidates"][out["screened"]:]:
        RP.transition(Path(cdir), "system", "supersede", {"reason": "not screened: an earlier candidate passed "
                                                          "screening or the screening budget was spent"})
    approved_for_review = None
    for cdir in passed:
        v = VA.validate(Path(cdir), Path(repo), man["catalog_path"], case / "validations", engineer, tests,
                        approved_by=approved_by, executor_factory=executor_factory, full_regression=full_regression,
                        sandbox=sandbox)
        out["validated"] += 1
        voe = AS.verify(case, Path(cdir), Path(repo))
        a = AS.assess(case, Path(cdir), voe)
        row = next(c for c in out["candidates"] if c["candidate"] == Path(cdir).name)
        row.update(validation=v["outcome"], reasons=v["reasons"], voe=voe["vstate"], voe_findings=voe["findings"][:5])
        if v["outcome"] == "PATCH_VALIDATED_FOR_REVIEW" and voe["vstate"] == "VALIDATED" and approved_for_review is None:
            row["state"] = AS.ready_for_review(Path(cdir), a, voe)
            approved_for_review = cdir
        else:
            row["state"] = RP.state(Path(cdir))
    if approved_for_review:
        for c in out["candidates"]:
            d = case / "candidates" / c["candidate"]
            if str(d) != str(approved_for_review) and RP.state(d) not in RP.TERMINAL:
                RP.transition(d, "system", "supersede", {"by": Path(approved_for_review).name})
                c["state"] = "SUPERSEDED"
    out["for_review"] = Path(approved_for_review).name if approved_for_review else None
    _save(case, f"repairs/{gid}.json", out)
    return out


def forge_panel(case: Path) -> Dict[str, Any]:
    """What Forge shows for one case: every row points at a stored record of this case."""
    case = Path(case)
    man = _load(case, "case.json")
    tri, cor, rs = _load(case, "triage.json"), _load(case, "correlation.json"), _load(case, "rootcause.json")
    cands = []
    for d in sorted((case / "candidates").glob("RP-*")) if (case / "candidates").is_dir() else []:
        try:
            rec = RP.load(d)
        except RP.RepairError as exc:
            cands.append({"candidate": d.name, "state": "UNTRUSTED", "problem": str(exc)})
            continue
        val = json.loads((d / "validation.json").read_text(encoding="utf-8")) if (d / "validation.json").exists() else {}
        cands.append({"candidate": d.name, "state": rec["state"], "strategy": rec["strategy"],
                      "files": rec["changed_files"], "edit": rec["edit"], "validation": val.get("outcome"),
                      "diff": (d / "patch.diff").read_text(encoding="utf-8")})
    return {"panel": "ava-repair-forge/1.0", "case_id": man["case_id"], "failing_revision": man["failing_revision"],
            "baseline_revision": man.get("baseline_revision"),
            "failures": [{"failure_id": f["failure_id"], "stage": f["stage"], "category": f["category"],
                          "subcategory": f["subcategory"], "uncertainty": f["uncertainty"]["level"],
                          "raw": f["raw_evidence"], "regression": cor["regression"].get(f["failure_id"], {}).get("status")}
                         for f in tri["failures"]],
            "groups": cor["groups"],
            "diagnoses": [{"group_id": r["group_id"], "status": r["status"],
                           "hypotheses": [{"id": h["hypothesis_id"], "kind": h["kind"], "key": h["key"],
                                           "tier": h["tier"], "score": h["score"]["points"],
                                           "supporting": [e["detail"] for e in h["supporting"]][:6],
                                           "contradicting": [e["detail"] for e in h["contradicting"]][:6]}
                                          for h in r["hypotheses"][:6]]} for r in rs["groups"]],
            "candidates": cands,
            "actions": {"launch_experiment": "python -m ava_graph.repair experiments --case <dir> (on the runner)",
                        "request_repair": "python -m ava_graph.repair repair --case <dir> --group <G-..> "
                                          "--approved-by <name> (on the runner)",
                        "decide": "API op repair_decision (admin) or python -m ava_graph.repair decide",
                        "note": "the API runs nothing (Day 8 rule); approval records a decision and applies nothing"}}
