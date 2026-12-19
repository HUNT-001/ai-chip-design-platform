"""Day 10 demonstration workspace: set up, tour, clean.

    python -m ava_graph demo setup --workspace /tmp/ava-demo [--ibex-graph sample_graph.json(.gz)]
    python -m ava_graph demo tour  --workspace /tmp/ava-demo --out docs/day10/demo
    python -m ava_graph demo clean --workspace /tmp/ava-demo

``setup`` creates two synthetic projects from the same seed (``tinysoc-c`` for the main
workflow, ``tinysoc-c-faults`` for the failure-handling runs), optionally registers the
Ibex sample graph as genuine project data, and prints a reader token once (only its
sha256 is stored, in ``tokens.json``).

``tour`` runs the four scenarios of the Day 10 brief through ``workflow`` and writes
what each stage reported.  The approvals it records are named ``engineer:demo-tour``:
they exercise the approval checkpoints and are not a person's sign-off.  Everything
on tinysoc-c is synthetic (design, simulator, faults); the runs are real processes
with sealed records.  No Verilator, Spike, Vivado or hardware is used.
"""
from __future__ import annotations

import gzip
import json
import secrets
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

from . import api
from . import workflow as W

ENGINEER = "engineer:demo-tour"
MAIN, FAULTS, IBEX = "tinysoc-c", "tinysoc-c-faults", "ibex-sample"


def setup(ws: Path, seed: int = 7, ibex_graph: str = None) -> Dict[str, Any]:
    ws = Path(ws)
    if (ws / "projects").exists():
        raise W.WorkflowError(f"{ws} already holds a workspace; run `demo clean` first")
    t0 = time.monotonic()
    out: Dict[str, Any] = {"workspace": str(ws), "projects": []}
    for pid in (MAIN, FAULTS):
        p = W.init_demo(ws, seed=seed, pid=pid)
        out["projects"].append({"project_id": pid, "data_kind": p["data_kind"], "history": p["history"],
                                "setup_s": p["setup_s"]})
    if ibex_graph:
        src = Path(ibex_graph)
        tmp = Path(tempfile.mkdtemp(prefix="ava-ibex-"))
        try:
            if src.suffix == ".gz":
                plain = tmp / "sample_graph.json"
                with gzip.open(src, "rb") as fh:
                    plain.write_bytes(fh.read())
                src = plain
            p = W.register(ws, IBEX, src, name="Ibex sample campaign (Day 4 records: injected trace faults)",
                           data_kind="project")
            out["projects"].append({"project_id": IBEX, "data_kind": "project", "graph_stats": p["graph_stats"]})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    token = secrets.token_urlsafe(24)
    (ws / "tokens.json").write_text(json.dumps({api.hash_token(token): "reader"}, indent=1), encoding="utf-8")
    (ws / "README.txt").write_text(
        "AVA demo workspace (synthetic tinysoc-c projects; see docs/day10/DEMO_ENVIRONMENT_SETUP.md).\n"
        "Remove it with: python -m ava_graph demo clean --workspace <this directory>\n", encoding="utf-8")
    out["reader_token"] = token
    out["token_note"] = "shown once; tokens.json keeps only its sha256"
    out["setup_s"] = round(time.monotonic() - t0, 2)
    return out


def _stages(wf: Dict[str, Any]) -> List[Dict[str, Any]]:
    keep = ("stage", "status", "reason", "error", "duration_s", "summary", "blocked_by")
    return [{k: s[k] for k in keep if k in s} for s in wf["stages"]]


def _run_all(ws: Path, pid: str, objective: str, budget: float = None, inject=None,
             approve_patch: bool = True) -> Dict[str, Any]:
    W.start(ws, pid, objective, budget_fraction=budget, inject=inject or [])
    wf = W.run(ws, pid)
    if W._stage(wf, "approval")["status"] == "awaiting_approval":
        W.approve(ws, pid, ENGINEER, note="demo tour")
        wf = W.run(ws, pid)
    if approve_patch and W._stage(wf, "patch_validate")["status"] == "awaiting_approval":
        W.approve(ws, pid, ENGINEER, what="patch", note="demo tour")
        wf = W.run(ws, pid)
    return wf


def tour(ws: Path) -> Dict[str, Any]:
    ws = Path(ws)
    res: Dict[str, Any] = {"labels": ["synthetic tinysoc-c design and Python reference simulator",
                                      "runs are real processes with sealed ava-evidence/1.0 records",
                                      f"approvals are recorded as {ENGINEER}, not a person's sign-off",
                                      "no Verilator, Spike, Vivado or hardware was used"]}
    # A + B + D: verification, evidence, failure intelligence, controlled debugging
    ch = W.change(ws, MAIN, "alu_and")
    wf = _run_all(ws, MAIN, "Verify the alu_and change before merge")
    res["scenario_A_B_D"] = {"change": ch, "workflow_id": wf["workflow_id"], "stages": _stages(wf)}
    W.accept(ws, MAIN, ENGINEER)
    # C: intelligent planning from an RTL change, full and at half budget
    ch2 = W.change(ws, MAIN, "decode")
    W.start(ws, MAIN, "Plan verification of the decode change", budget_fraction=None)
    full = W.run(ws, MAIN, until="plan")
    W.start(ws, MAIN, "Plan verification of the decode change at 30% of its measured cost", budget_fraction=0.3)
    half = W.run(ws, MAIN, until="plan")
    res["scenario_C"] = {"change": ch2,
                         "full": {"risk": W._stage(full, "risk")["summary"], "plan": W._stage(full, "plan")["summary"]},
                         "limited_budget": {"plan": W._stage(half, "plan")["summary"]}}
    # failure handling on the second project
    W.change(ws, FAULTS, "alu_and")
    faults = {}
    for inj in ("tamper_record", "runner_unavailable", "analysis_error", "graph_unavailable"):
        wf = _run_all(ws, FAULTS, f"Failure handling: {inj}", inject=[inj], approve_patch=False)
        faults[inj] = {"workflow_id": wf["workflow_id"],
                       "stages": [{k: s.get(k) for k in ("stage", "status", "reason", "error")} for s in wf["stages"]]}
    res["failure_handling"] = faults
    # genuine project data, when registered
    if (W.project_dir(ws, IBEX) / "project.json").exists():
        W.start(ws, IBEX, "Look for regressions in the Ibex sample")
        wf = W.run(ws, IBEX)
        from .store import GraphStore
        from .intel import history as H
        g = GraphStore.load(W.project_dir(ws, IBEX) / "graph.json")
        ex = H.executions_of(g)
        outcomes: Dict[str, int] = {}
        for f in ex:
            outcomes[f["outcome"]] = outcomes.get(f["outcome"], 0) + 1
        res["ibex_sample"] = {"stages": [{k: s.get(k) for k in ("stage", "status", "reason")} for s in wf["stages"]],
                              "executions": len(ex), "outcomes": outcomes,
                              "regression_events": len(H.regression_events(g)),
                              "note": "no execution in this sample passes, so no regression can be claimed; "
                                      "the workflow stops at revision because the sample has no repository here"}
    return res


def _scrub(obj: Any, ws: Path) -> Any:
    return json.loads(json.dumps(obj, default=str).replace(str(Path(ws).resolve()), "<workspace>"))


def main_cli(a) -> int:
    ws = Path(a.workspace)
    try:
        if a.action == "setup":
            out = setup(ws, seed=a.seed, ibex_graph=a.ibex_graph)
            print(json.dumps(out, indent=1))
        elif a.action == "tour":
            t0 = time.monotonic()
            res = _scrub(tour(ws), ws)
            res["tour_s"] = round(time.monotonic() - t0, 2)
            if a.out:
                out = Path(a.out)
                out.mkdir(parents=True, exist_ok=True)
                (out / "tour.json").write_text(json.dumps(res, indent=1, sort_keys=True) + "\n", encoding="utf-8")
                view = _scrub(W.view_model(ws, MAIN), ws)
                (out / "workspace_view_tinysoc-c.json").write_text(json.dumps(view, indent=1, sort_keys=True) + "\n",
                                                                   encoding="utf-8")
            brief = {"A_B_D": {s["stage"]: s["status"] for s in res["scenario_A_B_D"]["stages"]},
                     "C_selected_full": len(res["scenario_C"]["full"]["plan"]["selected"]),
                     "C_selected_half": len(res["scenario_C"]["limited_budget"]["plan"]["selected"]),
                     "failure_handling": {k: {s["stage"]: s["status"] for s in v["stages"]
                                              if s["status"] not in ("completed", "not_started")}
                                          for k, v in res["failure_handling"].items()},
                     "tour_s": res["tour_s"]}
            print(json.dumps(brief, indent=1))
        elif a.action == "clean":
            print(json.dumps(W.clean(ws)))
        return 0
    except W.WorkflowError as exc:
        print(f"refused: {exc}")
        return 2
