"""Campaign lifecycle and execution: states, approval, dependencies, resources, retries,
cancellation, artifacts and provenance.

States: PLANNED -> APPROVED -> QUEUED -> STARTED -> COMPLETED | FAILED | CANCELLED,
and BLOCKED when a campaign cannot start (a runner or resource it needs is not
available).  Every transition is an entry in ``audit.jsonl``, a hash chain
(tamper-evident, not signed), and the state is read back from that log.

* ``create`` stores a plan; it runs nothing.
* ``approve`` needs a named engineer.  A plan that needs an external runner
  needs ``allow_external=True`` in the approval as well.
* ``run`` executes an approved campaign through the runner the caller passes:
  stages in dependency order, tasks in parallel up to ``workers`` and the
  catalog's resource pool, retries only for runs that ended without a verdict,
  dependents of a failed prerequisite blocked, adaptive rules between rounds.
* Each run's sealed record is kept under ``records/``; ``results.json`` holds
  measured durations, outcomes and record digests.

COMPLETED means every task reached a verdict or was blocked by a failed
prerequisite; it says nothing about whether the tests passed.  FAILED means
some run never reached a verdict after its retries.
"""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..intel import patch as LOG  # the Day 7 hash-chained audit log
from . import adaptive as A
from . import common as C

STATES = ("PLANNED", "APPROVED", "QUEUED", "STARTED", "COMPLETED", "FAILED", "CANCELLED", "BLOCKED")
TRANSITIONS = {
    ("PLANNED", "approve"): "APPROVED", ("PLANNED", "cancel"): "CANCELLED",
    ("APPROVED", "queue"): "QUEUED", ("APPROVED", "cancel"): "CANCELLED",
    ("QUEUED", "start"): "STARTED", ("QUEUED", "block"): "BLOCKED", ("QUEUED", "cancel"): "CANCELLED",
    ("STARTED", "complete"): "COMPLETED", ("STARTED", "fail"): "FAILED", ("STARTED", "cancel"): "CANCELLED",
    ("STARTED", "block"): "BLOCKED",
    ("BLOCKED", "approve"): "APPROVED", ("BLOCKED", "cancel"): "CANCELLED",
    ("FAILED", "approve"): "APPROVED",
}
Runner = Callable[[Dict[str, Any]], Tuple[Dict[str, Any], Path]]


class CampaignError(RuntimeError):
    pass


def _log(cdir: Path) -> Path:
    return Path(cdir) / "audit.jsonl"


def create(root: Path, plan: Dict[str, Any], actor: str = "ava") -> Path:
    if plan.get("state") != "PLANNED":
        raise CampaignError("only a PLANNED campaign can be created")
    cdir = Path(root) / plan["campaign_id"]
    if cdir.exists():
        raise CampaignError(f"campaign {plan['campaign_id']} already exists")
    (cdir / "records").mkdir(parents=True)
    raw = json.dumps(plan, indent=1, sort_keys=True).encode("utf-8")
    (cdir / "campaign.json").write_bytes(raw)
    LOG.append_log(_log(cdir), actor, "create", {"state": "PLANNED", "plan_sha256": LOG._sha(raw)})
    return cdir


def load(cdir: Path) -> Dict[str, Any]:
    cdir = Path(cdir)
    raw = (cdir / "campaign.json").read_bytes()
    entries = LOG.read_log(_log(cdir))
    v = LOG.verify_log(_log(cdir))
    if not v["ok"]:
        raise CampaignError(f"audit log broken at entry {v['broken_at']}")
    if not entries or entries[0]["data"].get("plan_sha256") != LOG._sha(raw):
        raise CampaignError("campaign.json does not match the digest recorded at creation")
    return json.loads(raw)


def state(cdir: Path) -> str:
    st = "PLANNED"
    for e in LOG.read_log(_log(cdir)):
        st = e["data"].get("state", st)
    return st


def transition(cdir: Path, actor: str, action: str, data: Optional[Dict[str, Any]] = None) -> str:
    load(cdir)
    cur = state(cdir)
    nxt = TRANSITIONS.get((cur, action))
    if nxt is None:
        raise CampaignError(f"cannot {action} a campaign in state {cur}")
    if action == "approve" and not (actor and actor.strip() and actor != "ava"):
        raise CampaignError("approval needs a named engineer")
    LOG.append_log(_log(cdir), actor, action, {**(data or {}), "from": cur, "state": nxt})
    return nxt


def approve(cdir: Path, engineer: str, allow_external: bool = False, note: str = "") -> str:
    return transition(cdir, engineer, "approve", {"allow_external": bool(allow_external), "note": note})


def cancel(cdir: Path, actor: str, reason: str = "") -> str:
    cur = state(cdir)
    if cur == "STARTED":
        (Path(cdir) / "CANCEL").write_bytes(reason.encode("utf-8"))
        return cur  # the running scheduler sees the flag and stops launching tasks
    return transition(cdir, actor, "cancel", {"reason": reason})


def _approval(cdir: Path) -> Dict[str, Any]:
    ap = [e for e in LOG.read_log(_log(cdir)) if e["action"] == "approve"]
    return ap[-1] if ap else {}


def status(cdir: Path) -> Dict[str, Any]:
    plan = load(cdir)
    res = Path(cdir) / "results.json"
    return {"campaign_id": plan["campaign_id"], "state": state(cdir),
            "audit": LOG.read_log(_log(cdir)), "audit_chain": LOG.verify_log(_log(cdir)),
            "results": json.loads(res.read_text(encoding="utf-8")) if res.exists() else None}


def _eid(cid: str, test: str, n: int, attempt: int) -> str:
    return f"{cid}-{test}-r{n}-a{attempt}".replace("/", "_")


def run(cdir: Path, runner: Runner, *, actor: str = "ava-scheduler", workers: int = 2,
        adaptive: bool = True, max_rounds: int = 3, cancel_after: Optional[int] = None,
        on_record: Optional[Callable[[Dict[str, Any], Path], None]] = None) -> Dict[str, Any]:
    """Execute an APPROVED campaign.  ``cancel_after`` (tests only) cancels after N finished runs."""
    cdir = Path(cdir)
    plan = load(cdir)
    if state(cdir) != "APPROVED":
        raise CampaignError(f"campaign is {state(cdir)}; it runs only after an engineer approves it")
    transition(cdir, actor, "queue")
    appr = _approval(cdir)
    pool = dict(plan["resource_requirements"]["pool"])
    tasks_spec = {s["test"]: s for s in plan["selected_tests"]}
    if getattr(runner, "external", False) and not appr.get("data", {}).get("allow_external"):
        transition(cdir, actor, "block", {"reason": "the runner is external and the approval does not allow it"})
        return status(cdir)
    too_big = [t for t, s in tasks_spec.items() if any(v > pool.get(k, v) for k, v in s["resources"].items())]
    if too_big:
        transition(cdir, actor, "block", {"reason": f"resources exceed the pool for {too_big}"})
        return status(cdir)
    transition(cdir, actor, "start", {"workers": workers, "approved_by": appr.get("actor")})

    results: List[Dict[str, Any]] = []
    decisions: List[Dict[str, Any]] = []
    lock = threading.Lock()
    free = dict(pool)
    t0 = time.monotonic()
    retries = int(plan["execution_constraints"].get("retries_on_error", 1))
    cancelled = False
    finished = 0

    def requires(t: str) -> List[str]:
        return [r for r in tasks_spec.get(t, {}).get("requires", []) if r in tasks_spec]

    def run_one(task: Dict[str, Any]) -> Dict[str, Any]:
        for attempt in range(retries + 1):
            eid = _eid(plan["campaign_id"], task["test"], task["n"], attempt)
            t = {**task, "execution_id": eid, "campaign_id": plan["campaign_id"]}
            started = time.monotonic() - t0
            try:
                rec, work = runner(t)
                oc = (rec.get("execution") or {}).get("outcome")
                err = None
            except Exception as exc:  # noqa: BLE001 - an infrastructure error is recorded, then retried
                rec, work, oc, err = None, None, "error", f"{type(exc).__name__}: {exc}"
            ended = time.monotonic() - t0
            row = {"test": task["test"], "repeat": task["n"], "attempt": attempt, "execution_id": eid,
                   "outcome": oc if oc in ("pass", "fail") else "error", "round": task["round"],
                   "started_s": round(started, 4), "ended_s": round(ended, 4),
                   "duration_s": (rec or {}).get("execution", {}).get("duration_s"),
                   "record_digest": (rec or {}).get("record_digest"), "error": err or (
                       None if oc in ("pass", "fail") else f"no verdict (outcome {oc})"),
                   "final": True}
            if rec is not None:
                (cdir / "records" / f"{eid}.json").write_bytes(json.dumps(rec, indent=1, sort_keys=True).encode("utf-8"))
                row["run_dir"] = str(work)
                if on_record:
                    on_record(rec, work)
            if row["outcome"] != "error" or attempt == retries:
                return row
            row["final"] = False
            with lock:
                results.append(row)
                LOG.append_log(_log(cdir), actor, "retry", {"test": task["test"], "execution": eid,
                                                            "reason": row["error"]})
        return row  # pragma: no cover

    def outcome_of(test: str) -> Optional[str]:
        rs = [r for r in results if r["test"] == test and r["final"]]
        want = sum(1 for q in queue_all if q["test"] == test)
        if len(rs) < want:
            return None
        if any(r["outcome"] in ("fail", "error", "blocked", "cancelled") for r in rs):
            return "bad"
        return "pass"

    queue_all: List[Dict[str, Any]] = []
    for s in plan["selected_tests"]:
        for n in range(1, s["repeats"] + 1):
            queue_all.append({"test": s["test"], "n": n, "seed": s.get("seed") or 1, "config": s.get("config"),
                              "round": 0, "resources": s["resources"]})
    pending = list(queue_all)
    for rnd in range(max_rounds + 1):
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            running: Dict[Any, Dict[str, Any]] = {}
            while pending or running:
                if (cdir / "CANCEL").exists() or (cancel_after is not None and finished >= cancel_after):
                    cancelled = True
                launched = False
                if not cancelled:
                    for task in list(pending):
                        deps = [outcome_of(r) for r in requires(task["test"])]
                        if any(d == "bad" for d in deps):
                            pending.remove(task)
                            bad = [r for r in requires(task["test"]) if outcome_of(r) == "bad"]
                            results.append({"test": task["test"], "repeat": task["n"], "attempt": 0,
                                            "execution_id": None, "outcome": "blocked", "round": task["round"],
                                            "reason": f"prerequisite {', '.join(bad)} failed", "final": True})
                            continue
                        if any(d is None for d in deps) or len(running) >= max(1, workers):
                            continue
                        need = {k: v for k, v in task["resources"].items() if k in pool}
                        if any(free[k] < v for k, v in need.items()):
                            continue
                        for k, v in need.items():
                            free[k] -= v
                        pending.remove(task)
                        running[ex.submit(run_one, task)] = task
                        launched = True
                if cancelled:
                    for task in pending:
                        results.append({"test": task["test"], "repeat": task["n"], "attempt": 0,
                                        "execution_id": None, "outcome": "cancelled", "round": task["round"],
                                        "final": True})
                    pending = []
                if not running:
                    if pending and not launched:
                        raise CampaignError("scheduler stalled: tasks wait on prerequisites that never finish")
                    continue
                done, _ = wait(list(running), return_when=FIRST_COMPLETED)
                for fut in done:
                    task = running.pop(fut)
                    for k, v in task["resources"].items():
                        if k in pool:
                            free[k] += v
                    with lock:
                        results.append(fut.result())
                    finished += 1
        if cancelled or not adaptive or rnd == max_rounds:
            break
        new = A.decide(plan, results, decisions)
        add: List[Dict[str, Any]] = []
        for d in new:
            mod = A.apply(plan, d)
            e = LOG.append_log(_log(cdir), "ava-adaptive", "adapt", {k: d[k] for k in (
                "decision_id", "rule", "rule_name", "trigger", "previous_state", "new_information",
                "modification", "explanation")})
            d["audit_ref"] = {"seq": e["seq"], "hash": e["hash"]}
            decisions.append(d)
            for t, k in mod["add_runs"].items():
                base = max([q["n"] for q in queue_all if q["test"] == t] or [0])
                for i in range(1, k + 1):
                    add.append({"test": t, "n": base + i, "seed": tasks_spec.get(t, {}).get("seed") or 1,
                                "config": tasks_spec.get(t, {}).get("config"), "round": rnd + 1,
                                "resources": tasks_spec.get(t, {}).get("resources") or {}})
            for t in mod["add_tests"]:
                if t not in tasks_spec:
                    tasks_spec[t] = {"test": t, "requires": [], "resources": {"tinysim": 1} if "tinysim" in pool else {},
                                     "seed": 1, "config": None, "priority": "high"}
                add.append({"test": t, "n": 1, "seed": 1, "config": None, "round": rnd + 1,
                            "resources": tasks_spec[t]["resources"]})
        if not add:
            break
        queue_all += add
        pending = add

    wall = round(time.monotonic() - t0, 4)
    final = [r for r in results if r["final"]]
    run_sum = round(sum(r.get("duration_s") or 0.0 for r in final), 4)
    errors = [r for r in final if r["outcome"] == "error"]
    summary = {
        "campaign_id": plan["campaign_id"], "runs": len([r for r in final if r["execution_id"]]),
        "passed": sum(r["outcome"] == "pass" for r in final), "failed": sum(r["outcome"] == "fail" for r in final),
        "errors": len(errors), "blocked": sorted({r["test"] for r in final if r["outcome"] == "blocked"}),
        "cancelled": sorted({r["test"] for r in final if r["outcome"] == "cancelled"}),
        "retried": [r["execution_id"] for r in results if not r["final"]],
        "failing_tests": sorted({r["test"] for r in final if r["outcome"] == "fail"}),
        "measured_wall_s": wall, "measured_run_sum_s": run_sum,
        "estimated_sequential_s": plan["estimated_duration"]["sequential_s"],
        "estimated_parallel_s": plan["estimated_duration"]["parallel_s"],
        "parallel_efficiency": round(run_sum / (wall * max(1, workers)), 3) if wall else None,
        "decisions": decisions, "results": results,
        "unmet": sorted({r["test"] for r in final if r["outcome"] in ("blocked", "cancelled", "error")}),
        "note": "wall time includes process start-up and record sealing; run_sum is the sum of the records' "
                "own measured durations"}
    (cdir / "results.json").write_bytes(json.dumps(summary, indent=1, sort_keys=True, default=str).encode("utf-8"))
    if cancelled:
        LOG.append_log(_log(cdir), actor, "cancel", {"from": "STARTED", "state": "CANCELLED",
                                                     "reason": "cancel requested", "results": summary["runs"]})
    elif errors:
        transition(cdir, actor, "fail", {"errors": [r["execution_id"] for r in errors]})
    else:
        transition(cdir, actor, "complete", {"runs": summary["runs"], "failing": summary["failing_tests"],
                                             "blocked": summary["blocked"]})
    return status(cdir)
