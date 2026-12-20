"""E2: AVA campaign lifecycle under normal runs and injected faults.

    python -m research.day11.exp_ava --out DIR [--reps 5] [--seed 701]

"AVA" here is the campaign execution layer the platform ships today
(``ava_graph.campaign.scheduler`` with the fixture runner); the legacy
``ava_patched.py`` loop needs Spike/Verilator, which this environment does not
have, so it is not run (see the laptop experiment list).

Cases (expected outcome fixed before the run):

normal_w1          COMPLETED; one record per planned run; unique execution ids;
                   audit chain intact.  Also measures scheduler overhead:
                   wall time minus the sum of the runner's own durations.
normal_w2          as normal_w1 with two workers (parallel efficiency).
runner_exception   the runner raises on one task -> that task has no verdict;
                   the campaign must not be COMPLETED with that task counted.
no_verdict_record  the runner returns a record with no exit status for one
                   task, every attempt -> FAILED after retries; never a pass.
tampered_record    the runner returns a record whose digest no longer matches
                   -> not counted as a verdict.
concurrent_run     a second ``run`` while the first holds the campaign -> refused;
                   no extra executions.
interrupt_resume   cancel after some runs is not an interrupt, so the harness
                   kills the run by making the runner raise SystemExit after k
                   runs, then ``recover`` -> BLOCKED, re-approve, run again ->
                   COMPLETED, and each verified record from the first run is
                   reused, not re-executed.
"""
from __future__ import annotations

import argparse
import collections
import copy
import json
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

from ava_evidence import manifest as M
from ava_graph.campaign import bench as B
from ava_graph.campaign import benchmark as BM
from ava_graph.campaign import planner as P
from ava_graph.campaign import scheduler as S

from . import common as C

ENGINEER = "engineer:day11-harness"


class Boom(RuntimeError):
    pass


def make_plan(g) -> Dict[str, Any]:
    files = ["rtl/alu_add.sv", "rtl/shifter.sv", "rtl/lsu.sv"]
    return P.plan(g, {"kind": "changed_module", "files": files, "config_changes": {}},
                  catalog=B.CATALOG, constraints={"max_parallel": 2})


def planned_runs(plan) -> int:
    return sum(s.get("repeats", 1) for s in plan["selected_tests"])


def records(cdir: Path) -> List[Dict[str, Any]]:
    return [json.loads(p.read_bytes()) for p in sorted((cdir / "records").glob("*.json"))]


def run_case(case: str, root: Path, repo: Path, plan: Dict[str, Any], rep: int) -> Dict[str, Any]:
    cdir = S.create(root / f"{case}-{rep}", copy.deepcopy(plan))
    S.approve(cdir, ENGINEER)
    base = B.make_runner(root / f"exec-{case}-{rep}", repo)
    calls = collections.Counter()
    target = plan["selected_tests"][0]["test"]
    durations: List[float] = []

    def runner(task):
        calls[task["test"]] += 1
        if case == "runner_exception" and task["test"] == target:
            raise Boom("injected runner failure")
        if case == "interrupt_resume" and box.get("kill") and sum(calls.values()) > box["kill"]:
            raise SystemExit("injected kill")
        t0 = time.perf_counter()
        rec, rd = base(task)
        durations.append(time.perf_counter() - t0)
        if case == "no_verdict_record" and task["test"] == target:
            rec = copy.deepcopy(rec)
            rec["execution"]["exit_status"] = None
            rec["execution"]["outcome"] = None
            rec["execution"]["observed_by"] = None
            rec = M.seal(rec)
        if case == "tampered_record" and task["test"] == target:
            rec = copy.deepcopy(rec)
            rec["execution"]["outcome"] = "pass" if rec["execution"].get("outcome") == "fail" else "fail"
        return rec, rd
    runner.kind, runner.external = "fixture", False  # type: ignore[attr-defined]
    box: Dict[str, Any] = {}
    out: Dict[str, Any] = {"case": case, "rep": rep, "planned_runs": planned_runs(plan), "target": target}
    t0 = time.perf_counter()
    try:
        if case == "concurrent_run":
            slow_box = {"go": threading.Event()}

            def slow(task):
                slow_box["go"].wait(5)
                return runner(task)
            slow.kind, slow.external = "fixture", False  # type: ignore[attr-defined]
            th = threading.Thread(target=lambda: box.setdefault("first", S.run(cdir, slow, workers=1)))
            th.start()
            time.sleep(0.3)
            try:
                S.run(cdir, runner, workers=1)
                out["second_run"] = "accepted"
            except S.CampaignError as e:
                out["second_run"] = f"refused: {str(e)[:80]}"
            slow_box["go"].set()
            th.join(60)
            st = box.get("first")
        elif case == "interrupt_resume":
            box["kill"] = max(1, planned_runs(plan) // 2)
            try:
                S.run(cdir, runner, workers=1, adaptive=False)
            except BaseException as e:  # noqa: BLE001 - the injected kill
                out["first_run_error"] = type(e).__name__
            out["state_after_kill"] = S.state(cdir)
            kept_before = len(records(cdir))
            if out["state_after_kill"] in ("QUEUED", "STARTED"):
                out["recover"] = S.recover(cdir, ENGINEER, stale_after_s=0.0)["state"]
            S.approve(cdir, ENGINEER)
            box["kill"] = None
            before = sum(calls.values())
            st = S.run(cdir, runner, workers=1, adaptive=False)
            out["records_before_resume"] = kept_before
            out["runner_calls_on_resume"] = sum(calls.values()) - before
        else:
            st = S.run(cdir, runner, workers=2 if case == "normal_w2" else 1,
                       adaptive=case.startswith("normal") is False)
    except Exception as e:  # noqa: BLE001 - recorded as the outcome
        out["exception"] = f"{type(e).__name__}: {str(e)[:200]}"
        st = None
    out["wall_s"] = round(time.perf_counter() - t0, 4)
    out["state"] = S.state(cdir)
    recs = records(cdir)
    ids = [r.get("execution_id") for r in recs]
    out["records"] = len(recs)
    out["duplicate_execution_ids"] = len(ids) - len(set(ids))
    out["runner_calls"] = sum(calls.values())
    out["runner_sum_s"] = round(sum(durations), 4)
    try:
        out["audit_chain_ok"] = bool(S.status(cdir).get("audit_chain", {}).get("ok"))
    except Exception:  # noqa: BLE001
        out["audit_chain_ok"] = None
    if st:
        r = st.get("results") or {}
        out["results"] = {k: r.get(k) for k in ("runs", "failing_tests", "blocked", "measured_wall_s",
                                               "measured_run_sum_s", "parallel_efficiency")}
        verdicts = collections.Counter()
        for x in r.get("tasks", r.get("results", [])) if isinstance(r.get("tasks", r.get("results")), list) else []:
            verdicts[(x.get("test"), x.get("outcome"))] += 1
        out["target_outcomes"] = [x.get("outcome") for x in (r.get("results") or []) if isinstance(x, dict)
                                  and x.get("test") == target] if isinstance(r.get("results"), list) else None
    return out


EXPECT = {
    "normal_w1": lambda o: o["state"] == "COMPLETED" and o["duplicate_execution_ids"] == 0 and o["audit_chain_ok"],
    "normal_w2": lambda o: o["state"] == "COMPLETED" and o["duplicate_execution_ids"] == 0 and o["audit_chain_ok"],
    "runner_exception": lambda o: o["state"] != "COMPLETED" or "pass" not in (o.get("target_outcomes") or []),
    "no_verdict_record": lambda o: o["state"] == "FAILED" and "pass" not in (o.get("target_outcomes") or []),
    "tampered_record": lambda o: o["state"] != "COMPLETED" or not (o.get("target_outcomes") or []),
    "concurrent_run": lambda o: str(o.get("second_run", "")).startswith("refused") and o["duplicate_execution_ids"] == 0,
    "interrupt_resume": lambda o: o["state"] == "COMPLETED" and o["duplicate_execution_ids"] == 0
    and o.get("runner_calls_on_resume", 99) <= o["planned_runs"] - o.get("records_before_resume", 0) + 1,
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--seed", type=int, default=701)
    a = ap.parse_args(argv)
    tmp = B.tmpdir("ava-day11-ava-")
    t0 = time.perf_counter()
    try:
        h = BM.history(a.seed, tmp)
        g = B.ingest(h["runs"], h["repo"])
        plan = make_plan(g)
        rows = [run_case(c, tmp / "campaigns", h["repo"], plan, r) for r in range(a.reps) for c in EXPECT]
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    summary = {}
    for c, ok in EXPECT.items():
        rs = [r for r in rows if r["case"] == c]
        summary[c] = {"correct": C.rate(sum(bool(ok(r)) for r in rs), len(rs)),
                      "states": dict(collections.Counter(r["state"] for r in rs))}
    w1 = [r for r in rows if r["case"] == "normal_w1"]
    over = [(r["wall_s"] - r["runner_sum_s"]) / max(1, r["runner_calls"]) for r in w1]
    summary["overhead_per_run_s_w1"] = C.bootstrap_mean(over)
    summary["runner_share_of_wall_w1"] = C.bootstrap_mean([r["runner_sum_s"] / r["wall_s"] for r in w1])
    res = {"experiment": "E2-ava-lifecycle", "category": "synthetic controlled fixture",
           "revision": C.git_rev(), "environment": C.environment(), "reps": a.reps, "seed": a.seed,
           "plan_tests": [(s["test"], s.get("repeats", 1), s["priority"]) for s in plan["selected_tests"]],
           "summary": summary, "rows": rows, "seconds": round(time.perf_counter() - t0, 1)}
    C.write_json(Path(a.out) / "e2_ava.json", res)
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
