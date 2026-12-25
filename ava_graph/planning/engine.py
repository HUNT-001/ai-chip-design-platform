"""Adaptive campaign execution: run an approved Day 15 plan through the Day 14 orchestrator.

    run_dir = create(root, plan, model_meta)         # stores the plan, PLANNED
    approve(run_dir, "engineer", allow_expansion=True, expansion_budget_s=120)
    report = execute(run_dir, catalog, repo, executor, cache)

Each round:

1. every test not yet settled gets its cache identity; a verified cache hit is
   reused (``cache.Cache.lookup``), anything else is queued
2. the queued tests' stages become one ``ava-vcampaign/1.0`` spec, run by the
   Day 14 orchestrator (``vcampaign.orchestrate``: Day 8 scheduler, sealed
   records, VOE intake, normalisation, conflicts) through ``executor``
3. tests that reached verdicts are stored in the cache
4. the expansion rules (``EXPANSION``) look at the outcomes and may *add* tests;
   nothing they decide can remove a test, and a mandatory test is never skipped

The campaign stops on the first condition in ``STOP`` that holds.  Only
``OBJECTIVES_MET`` says the required objectives were met; an early stop never
does.  Every round, decision and stop is appended to a hash-chained audit log
(the Day 7 log), and the state is saved after each round, so an interrupted
campaign resumes without rerunning settled tests and without losing evidence.
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from ava_evidence import manifest as M

from ..intel import patch as LOG
from ..reliability import atomic_write_bytes
from . import cache as CA
from . import knowledge as K
from . import select as SEL

SCHEMA = "ava-vplan-run/1.0"
STATES = ("PLANNED", "APPROVED", "REJECTED", "RUNNING", "INTERRUPTED", "FINISHED")
EXPANSION = {
    "E1": "failure_expansion: a test failed; add unselected tests linked (declared or stronger) to its modules, "
          "to the modules that instantiate them, and to its objectives",
    "E2": "retry_no_verdict: a test ended without a verdict; run it once more (never counted as a pass)",
    "E3": "contradiction: results disagree on one check; add an independent engine for that objective",
    "E4": "risk_gap: a high-risk module has no selected test with a declared or stronger link; add the strongest",
}
STOP = {
    "MANDATORY_OBJECTIVE_FAILED": "a test verifying a required objective failed with valid evidence",
    "INVALID": "evidence of a selected test is invalid (VOE)",
    "CONTRADICTORY": "results disagree and expansion could not settle it",
    "BLOCKED": "the plan was blocked (mandatory tests over budget or tools unavailable)",
    "INCOMPLETE": "a mandatory test has no verdict (tool failure, timeout, missing tool)",
    "TIME_BUDGET_EXHAUSTED": "expansion stopped: the expansion budget is spent; what ran stands",
    "INTERRUPTED": "stopped before every selected test ran; resumable",
    "OBJECTIVES_MET": "every selected test reached a verdict, none failed, every required exposed objective "
                      "is addressed by a non-inferred test, evidence is valid",
    "UNRESOLVED_OBJECTIVES": "every selected test passed but some exposed required objective has no non-inferred test",
}


class RunError(RuntimeError):
    pass


def _log(d: Path) -> Path:
    return Path(d) / "audit.jsonl"


def _save(d: Path, name: str, obj: Any) -> str:
    raw = json.dumps(obj, indent=1, sort_keys=True, default=str).encode("utf-8")
    atomic_write_bytes(Path(d) / name, raw)
    return M.sha256_bytes(raw)


def _load(d: Path, name: str) -> Any:
    return json.loads((Path(d) / name).read_text(encoding="utf-8"))


def create(root: Path, plan: Dict[str, Any], impact: Dict[str, Any], risk: Dict[str, Any],
           actor: str = "ava-vplan") -> Path:
    d = Path(root) / plan["plan_id"]
    if d.exists():
        raise RunError(f"{d.name} exists")
    d.mkdir(parents=True)
    sha = _save(d, "plan.json", plan)
    _save(d, "impact.json", impact)
    _save(d, "risk.json", risk)
    _save(d, "state.json", {"schema": SCHEMA, "state": "PLANNED", "rounds": [], "settled": {}, "added": []})
    LOG.append_log(_log(d), actor, "planned", {"plan_sha256": sha, "status": plan["status"],
                                                "selected": plan["selected"]})
    return d


def state(d: Path) -> Dict[str, Any]:
    return _load(d, "state.json")


def approve(d: Path, engineer: str, *, allow_expansion: bool = True, expansion_budget_s: Optional[float] = None,
            note: str = "") -> str:
    if not engineer or not engineer.strip() or engineer.strip().lower().startswith("ava"):
        raise RunError("approval needs a named engineer")
    st = state(d)
    if st["state"] != "PLANNED":
        raise RunError(f"plan is {st['state']}")
    plan = _load(d, "plan.json")
    if plan["status"] == "BLOCKED":
        raise RunError("a BLOCKED plan cannot be approved: " + "; ".join(plan["status_reasons"]))
    st.update(state="APPROVED", approval={"engineer": engineer, "allow_expansion": bool(allow_expansion),
                                          "expansion_budget_s": expansion_budget_s, "note": note})
    _save(d, "state.json", st)
    LOG.append_log(_log(d), engineer, "approved", st["approval"])
    return "APPROVED"


def reject(d: Path, engineer: str, note: str = "") -> str:
    st = state(d)
    if st["state"] != "PLANNED":
        raise RunError(f"plan is {st['state']}")
    st["state"] = "REJECTED"
    _save(d, "state.json", st)
    LOG.append_log(_log(d), engineer, "rejected", {"note": note})
    return "REJECTED"


def vspec_for(tests: List[str], catalog: Dict[str, Any], name: str, required: List[str]) -> Dict[str, Any]:
    """One Day 14 campaign spec holding the stages of ``tests``."""
    by = {t["id"]: t for t in catalog["tests"]}
    objs = {o["id"]: o for o in catalog["objectives"]}
    stages, used = [], []
    for tid in tests:
        for st in by[tid]["stages"]:
            stages.append(json.loads(json.dumps(st)))
            used += st.get("objectives") or []
    used = sorted(set(used))
    return {"schema": "ava-vcampaign/1.0", "name": name[:120],
            "design": {"name": catalog["design"]["name"], "sources": catalog["design"]["sources"],
                       "params": catalog["design"].get("params") or {}},
            "objectives": [{"id": o, "claim": objs[o]["claim"], "required": o in required,
                            "needs": objs[o].get("needs", "any_strength")} for o in used],
            "stages": stages, "limits": catalog.get("limits") or {"workers": 2, "cpu": 2, "retries_on_error": 0}}


def test_outcomes(catalog: Dict[str, Any], tests: List[str], analysis: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """test -> {outcome: pass|fail|no_verdict, stages: {stage: classification}, voe: {...}}."""
    by = {t["id"]: t for t in catalog["tests"]}
    res: Dict[str, List[Dict[str, Any]]] = {}
    for r in analysis.get("results") or []:
        res.setdefault(r["stage"], []).append(r)
    voe = analysis.get("voe") or {}
    out = {}
    for tid in tests:
        cls, ex, dur = {}, [], 0.0
        for st in by[tid]["stages"]:
            rs = res.get(st["id"]) or [{"classification": "NOT_RUN"}]
            cls[st["id"]] = rs[-1]["classification"]
            for r in rs:
                if r.get("execution_id"):
                    ex.append(r["execution_id"])
                    dur += float(r.get("runtime_s") or r.get("duration_s") or 0.0)
        vals = set(cls.values())
        bad_voe = [e for e in ex if (voe.get(e) or {}).get("overall") in ("INVALID", "CONTRADICTORY")]
        if bad_voe:
            outcome = "invalid"
        elif "FAIL" in vals:
            outcome = "fail"
        elif vals <= {"PASS"}:
            outcome = "pass"
        else:
            outcome = "no_verdict"
        out[tid] = {"outcome": outcome, "stages": cls, "executions": ex, "duration_s": round(dur, 4),
                    "voe": {e: (voe.get(e) or {}).get("overall") for e in ex}}
    return out


def _expand(model: Dict[str, Any], plan: Dict[str, Any], imp: Dict[str, Any], rk: Dict[str, Any],
            settled: Dict[str, Dict[str, Any]], scheduled: set, conflicts: List[Dict[str, Any]],
            done_keys: set) -> List[Dict[str, Any]]:
    tests = model["tests"]
    mt = K.module_tests(model, "historical_failure")
    ot = K.objective_tests(model)
    parents = model["index"]["parents"]
    out: List[Dict[str, Any]] = []

    def add(rule: str, key: str, trigger: str, add_tests: List[str], why: str) -> None:
        new = [t for t in sorted(set(add_tests)) if t not in scheduled]
        if (rule, key) in done_keys or not new:
            return
        done_keys.add((rule, key))
        out.append({"decision_id": "XD-" + SEL.digest([plan["plan_id"], rule, key])[:10], "rule": rule,
                    "meaning": EXPANSION[rule], "trigger": trigger, "add_tests": new, "explanation": why})

    for tid, r in sorted(settled.items()):
        if r["outcome"] == "fail":
            mods = [m for m, b in K.test_modules(model, tid, "historical_failure").items() if b != "inferred"]
            ups = {p for m in mods for p in parents.get(m, [])}
            cand = {t for m in set(mods) | ups for t, b in mt.get(m, {}).items() if b != "inferred"}
            cand |= {t for o, ts in ot.items() if tid in ts for t, b in ts.items() if b != "inferred"}
            add("E1", tid, f"{tid} failed", sorted(cand - {tid}),
                f"a failure on {', '.join(mods) or tid}: tests linked to those modules, to "
                f"{', '.join(sorted(ups)) or 'no parent'} and to its objectives become diagnostic")
        if r["outcome"] == "no_verdict" and not r.get("retried"):
            out.append({"decision_id": "XD-" + SEL.digest([plan["plan_id"], "E2", tid, len(done_keys)])[:10],
                        "rule": "E2", "meaning": EXPANSION["E2"], "trigger": f"{tid} has no verdict",
                        "retry": [tid], "add_tests": [], "explanation": "one retry; a run without a verdict is "
                                                                        "never counted"})
            done_keys.add(("E2", tid))
    for c in conflicts:
        chk = c.get("check")
        formal = [t for t, tt in tests.items() if tt.get("kind") == "formal" and any(
            st.get("check") == chk for st in tt["stages"])]
        add("E3", f"{chk}", f"conflict on {chk}", formal, "an independent engine settles a disagreement")
    for row in rk["modules"]:
        if row["level"] != "high":
            continue
        mod = row["module"]
        have = [t for t in scheduled if K.test_modules(model, t).get(mod) not in (None, "inferred")]
        if not have:
            strong = sorted((t for t, b in mt.get(mod, {}).items() if b != "inferred"),
                            key=lambda t: K.BASIS_RANK[mt[mod][t]])
            add("E4", mod, f"high-risk {mod} has no strong-linked test", strong[:1],
                f"{mod} scores {row['score']} (high)")
    return out


def assess(model: Dict[str, Any], plan: Dict[str, Any], imp: Dict[str, Any],
           settled: Dict[str, Dict[str, Any]], conflicts: List[Dict[str, Any]], scheduled: set) -> Dict[str, Any]:
    ot = K.objective_tests(model)
    required = set((model.get("policy") or {}).get("required_objectives") or [])
    objs = {}
    for oid, o in imp["objectives"].items():
        vt = {t: b for t, b in ot.get(oid, {}).items() if t in settled}
        fails = [t for t in vt if settled[t]["outcome"] == "fail"]
        strong_pass = [t for t, b in vt.items() if b != "inferred" and settled[t]["outcome"] == "pass"]
        status = ("VIOLATED" if fails else "MET" if strong_pass else
                  "UNRESOLVED")
        objs[oid] = {"status": status, "required": oid in required, "exposure": o["exposure"],
                     "failing_tests": fails, "passing_tests": strong_pass,
                     "tests": vt, "criticality": o["criticality"]}
    mand = set(plan["mandatory"])
    pending = sorted(t for t in scheduled if t not in settled)
    no_verdict = sorted(t for t, r in settled.items() if r["outcome"] == "no_verdict")
    invalid = sorted(t for t, r in settled.items() if r["outcome"] == "invalid")
    failed = sorted(t for t, r in settled.items() if r["outcome"] == "fail")
    if plan["status"] == "BLOCKED":
        stop = "BLOCKED"
    elif invalid:
        stop = "INVALID"
    elif any(o["status"] == "VIOLATED" and o["required"] for o in objs.values()):
        stop = "MANDATORY_OBJECTIVE_FAILED"
    elif pending:
        stop = "INTERRUPTED"
    elif [t for t in no_verdict if t in mand]:
        stop = "INCOMPLETE"
    elif conflicts:
        stop = "CONTRADICTORY"
    elif failed:
        stop = "MANDATORY_OBJECTIVE_FAILED" if set(failed) & mand else "CONTRADICTORY"
    elif any(o["status"] != "MET" and o["required"] for o in objs.values()):
        stop = "UNRESOLVED_OBJECTIVES"
    elif no_verdict:
        stop = "INCOMPLETE"
    else:
        stop = "OBJECTIVES_MET"
    return {"stop": stop, "meaning": STOP[stop], "objectives": objs, "failed_tests": failed,
            "no_verdict": no_verdict, "invalid": invalid, "pending": pending,
            "design_correctness": "NOT_CLAIMED: tests passing on a subset of objectives is not a proof the design "
                                  "is correct",
            "success": stop == "OBJECTIVES_MET"}


def execute(d: Path, model: Dict[str, Any], catalog: Dict[str, Any], repo: Path,
            executor: Callable[[Dict[str, Any], str], Dict[str, Any]],
            cache: Optional[CA.Cache] = None, probe: Optional[Callable[[str], Dict[str, Any]]] = None,
            *, actor: str = "ava-vplan", max_rounds: int = 4, interrupt_after_round: Optional[int] = None,
            use_cache: bool = True) -> Dict[str, Any]:
    d = Path(d)
    st = state(d)
    if st["state"] not in ("APPROVED", "INTERRUPTED"):
        raise RunError(f"plan is {st['state']}; it runs only after an engineer approves it")
    plan, imp, rk = _load(d, "plan.json"), _load(d, "impact.json"), _load(d, "risk.json")
    appr = st["approval"]
    settled: Dict[str, Dict[str, Any]] = st["settled"]
    scheduled = set(plan["selected"]) | set(st.get("added") or [])
    done_keys = {tuple(k) for k in st.get("done_keys") or []}
    conflicts: List[Dict[str, Any]] = st.get("conflicts") or []
    exp_spent = float(st.get("expansion_spent_s") or 0.0)
    st["state"] = "RUNNING"
    _save(d, "state.json", st)
    LOG.append_log(_log(d), actor, "running", {"resumed": bool(st["rounds"])})
    rnd = len(st["rounds"])
    retry: List[str] = st.get("retry") or []
    while rnd < max_rounds:
        todo = sorted((t for t in scheduled if t not in settled), key=lambda t: (t not in plan["mandatory"], t))
        todo += [t for t in retry if t not in todo]
        if not todo:
            break
        t0 = time.monotonic()
        reused, run = {}, []
        idents = {}
        for tid in todo:
            if probe is not None:
                idents[tid] = CA.identity(model["tests"][tid], repo, catalog["design"], probe)
            hit = cache.lookup(idents[tid], repo) if (cache and use_cache and tid in idents and tid not in retry) \
                else {"decision": "SKIP", "reasons": ["cache not used"]}
            if hit["decision"] == "REUSE":
                reused[tid] = hit
                settled[tid] = {"outcome": hit["outcome"], "reused": True, "from": hit.get("reused_from"),
                                "key": hit["key"], "voe": {r["execution_id"]: r["voe"] for r in hit["results"].values()},
                                "stages": {s: r["outcome"] for s, r in hit["results"].items()},
                                "executions": [r["execution_id"] for r in hit["results"].values()],
                                "duration_s": 0.0}
            else:
                run.append(tid)
                settled.pop(tid, None)
            LOG.append_log(_log(d), actor, "cache", {"test": tid, "decision": hit["decision"],
                                                      "reasons": hit["reasons"][:3], "key": hit.get("key")})
        res: Dict[str, Dict[str, Any]] = {}
        campaign_id = None
        if run:
            spec = vspec_for(run, catalog, f"{plan['plan_id']} round {rnd + 1}",
                             [o for o, v in plan["objective_coverage"].items() if v["status"] == "addressed"])
            ex = executor(spec, f"{plan['plan_id']}-r{rnd + 1}-{uuid.uuid4().hex[:8]}")
            campaign_id = ex.get("campaign_id")
            res = test_outcomes(catalog, run, ex["analysis"])
            conflicts += [{"check": c.get("check"), "type": c.get("type"), "campaign": campaign_id}
                          for c in (ex["analysis"].get("conflicts") or [])]
            for tid in run:
                res[tid]["campaign"] = campaign_id
                res[tid]["retried"] = tid in retry
                settled[tid] = res[tid]
                if cache is not None and tid in idents and res[tid]["outcome"] in ("pass", "fail") \
                        and ex.get("records"):
                    stage_ids = {s["id"] for s in model["tests"][tid]["stages"]}
                    recs = [r for r in ex["records"].values() if (r.get("test") or {}).get("id") in stage_ids]
                    dirs = {r["execution_id"]: Path(ex["run_root"]) / r["execution_id"] for r in recs}
                    cache.put(idents[tid], tid, recs, dirs, campaign_id)
        retry = []
        elapsed = round(time.monotonic() - t0, 3)
        if rnd > 0:
            exp_spent += elapsed
        decisions = _expand(model, plan, imp, rk, settled, scheduled, conflicts, done_keys) \
            if appr.get("allow_expansion") else []
        budget_left = appr.get("expansion_budget_s")
        stop_expand = budget_left is not None and exp_spent >= float(budget_left)
        applied = []
        for dec in decisions:
            if stop_expand:
                dec["applied"] = False
                dec["not_applied_because"] = "expansion budget spent"
            else:
                dec["applied"] = True
                scheduled |= set(dec.get("add_tests") or [])
                st.setdefault("added", [])
                st["added"] = sorted(set(st["added"]) | set(dec.get("add_tests") or []))
                retry += dec.get("retry") or []
            applied.append(dec)
            LOG.append_log(_log(d), actor, "expansion", dec)
        rnd += 1
        st["rounds"].append({"round": rnd, "ran": run, "reused": sorted(reused), "campaign_id": campaign_id,
                             "elapsed_s": elapsed, "outcomes": {t: settled[t]["outcome"] for t in todo if t in settled},
                             "decisions": applied, "reuse_reasons": {t: reused[t]["reasons"] for t in reused}})
        st.update(settled=settled, done_keys=sorted(done_keys), conflicts=conflicts, retry=retry,
                  expansion_spent_s=exp_spent, expansion_budget_exhausted=stop_expand)
        _save(d, "state.json", st)
        if interrupt_after_round is not None and rnd >= interrupt_after_round and \
                any(t not in settled for t in scheduled) | bool(retry):
            st["state"] = "INTERRUPTED"
            _save(d, "state.json", st)
            LOG.append_log(_log(d), actor, "interrupted", {"round": rnd})
            return {"state": "INTERRUPTED", "round": rnd, "settled": sorted(settled),
                    "pending": sorted(t for t in scheduled if t not in settled)}
        if stop_expand and all(t in settled for t in scheduled):
            break
    a = assess(model, plan, imp, settled, conflicts, scheduled)
    if st.get("expansion_budget_exhausted") and a["stop"] == "OBJECTIVES_MET":
        a["notes"] = ["the expansion budget ran out after every scheduled test settled"]
    report = {"schema": SCHEMA, "plan_id": plan["plan_id"], "base": plan["base"], "target": plan["target"],
              "selected_initially": plan["selected"], "added_by_expansion": sorted(scheduled - set(plan["selected"])),
              "rounds": st["rounds"], "settled": settled, "assessment": a,
              "actual": {"tests_run": sum(1 for r in settled.values() if not r.get("reused")),
                         "tests_reused": sum(1 for r in settled.values() if r.get("reused")),
                         "wall_s": round(sum(r["elapsed_s"] for r in st["rounds"]), 3),
                         "tool_s": round(sum(r.get("duration_s") or 0.0 for r in settled.values()), 3)},
              "approval": appr}
    sha = _save(d, "report.json", report)
    st["state"] = "FINISHED"
    _save(d, "state.json", st)
    LOG.append_log(_log(d), actor, "finished", {"stop": a["stop"], "report_sha256": sha})
    return report


def history_entries(report: Dict[str, Any], impact: Dict[str, Any], revision: str) -> List[Dict[str, Any]]:
    """History lines (``ava-vplan-history/1.0``) for the tests a campaign ran (reused results are not re-added)."""
    changed = [m["module"] for m in impact["modules"]["direct"]]
    out = []
    for tid, r in sorted(report["settled"].items()):
        if r.get("reused"):
            continue
        out.append({"schema": K.HISTORY_SCHEMA, "test": tid, "revision": revision, "outcome": r["outcome"],
                    "duration_s": r.get("duration_s"), "execution": (r.get("executions") or [None])[-1],
                    "campaign": r.get("campaign"), "changed_modules": changed,
                    "signature": f"{tid}:{'+'.join(s for s, c in sorted(r['stages'].items()) if c == 'FAIL')}"
                    if r["outcome"] == "fail" else None})
    return out


def day14_executor(root: Path, repo: Path, engineer: str, probe: Optional[Callable[[str], Dict[str, Any]]] = None,
                   workers: Optional[int] = None, isolation: Optional[Dict[str, Any]] = None
                   ) -> Callable[[Dict[str, Any], str], Dict[str, Any]]:
    """Run a spec as a Day 14 campaign: create, approve (named engineer), run, analyse.

    ``isolation`` goes to every stage; without it the stages' default applies, which
    requires the sandbox (``vcampaign.stages.ISOLATION``)."""
    from ..vcampaign import orchestrate as VO
    from ..vcampaign import tools as T
    pr = probe or T.probe

    def run(spec: Dict[str, Any], nonce: str) -> Dict[str, Any]:
        cdir = VO.create(Path(root), spec, actor="ava-vplan", probe=pr, nonce=nonce)
        VO.approve(cdir, engineer, note=f"approved through Day 15 plan ({nonce})")
        analysis = VO.run(cdir, Path(repo), probe=pr, workers=workers, isolation=isolation)
        return {"campaign_id": analysis["campaign_id"], "analysis": analysis, "records": VO.load_records(cdir),
                "run_root": VO.run_root(cdir), "cdir": cdir}
    return run
