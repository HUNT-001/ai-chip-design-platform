"""The end-to-end engineering workflow (Day 10): one project, sixteen stages, each with its own state.

    python -m ava_graph workflow init-demo --workspace W            # synthetic tinysoc-c project
    python -m ava_graph workflow register --workspace W --project ibex-sample --graph sample_graph.json
    python -m ava_graph workflow change --workspace W --project tinysoc-c --scenario alu_and
    python -m ava_graph workflow start --workspace W --project tinysoc-c --objective "..."
    python -m ava_graph workflow approve --workspace W --project tinysoc-c --by "name"
    python -m ava_graph workflow run --workspace W --project tinysoc-c
    python -m ava_graph workflow show --workspace W --project tinysoc-c

Stages (``STAGES``) run in order.  Each ends in one status:

* ``completed``            the stage did its work; ``summary`` says what came of it
* ``partial``              it ran, but some inputs were rejected (named in ``summary``)
* ``failed``               it ran and failed; ``error`` holds the failure class and message
* ``blocked``              a prerequisite stage did not complete (``blocked_by``) or an input is missing
* ``unavailable``          a component it needs is not available here (named in ``error``)
* ``awaiting_approval``    it needs a named engineer (``approve`` or ``approve-patch``)
* ``skipped``              nothing to do, with the reason (no failure means no root cause)
* ``not_started``

Nothing is skipped silently and no stage reports success for work it did not do.
The workflow only composes modules that already exist (risk, planner, scheduler,
ava_evidence, ingest, intel, patch, patch_validation, forge); it adds state,
ordering and failure handling.  State lives in ``<workspace>/projects/<id>/``:

    project.json        what the project is, and whether its data is synthetic
    graph.json          the verification graph snapshot (derived; rebuildable from records)
    workflow.json       the current workflow, stage by stage
    campaigns/ patches/ runs/ reports/
    labels/             the fixture generator's ground truth, never read by any stage

The tinysoc-c design and simulator are synthetic (``campaign.bench``).  Records
are real ``ava-evidence/1.0`` records of real processes; they say nothing about
real silicon, Verilator, Spike, Vivado or an FPGA.
"""
from __future__ import annotations

import json
import re
import os
import shutil
import stat
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from ava_evidence import trust as TR
from ava_evidence import validate as V

from . import forge
from . import reliability as REL
from .campaign import bench as B
from .campaign import benchmark as BM
from .campaign import planner as P
from .campaign import risk as RK
from .campaign import scheduler as S
from .intel import debug as D
from .intel import history as H
from .intel import holdout as HO
from .intel import patch as PA
from .intel import patch_validation as PV
from .intel import recommend as RC
from .store import GraphStore

SCHEMA = "ava-workflow/1.0"
STAGES = [
    ("project", "Register or select the project"),
    ("revision", "Identify the repository and RTL revision"),
    ("objective", "Record the verification objective"),
    ("risk", "Risk analysis of the change"),
    ("plan", "Plan and prioritize the campaign"),
    ("approval", "Engineer reviews and approves the campaign"),
    ("execute", "AVA scheduler runs the supported tests"),
    ("provenance", "Collect provenance for every run"),
    ("evidence", "VOE validates the evidence"),
    ("graph", "Ingest runs and evidence into the verification graph"),
    ("regression", "Regression intelligence on the results"),
    ("root_cause", "Root-cause investigation of failures"),
    ("recommend", "Recommend further diagnostic tests"),
    ("patch_propose", "Propose a patch in isolation"),
    ("patch_validate", "Validate the patch in isolated worktrees"),
    ("workspace", "Publish the results to the engineering workspace"),
]
NAMES = [s for s, _ in STAGES]
DEPENDS = {"revision": ["project"], "objective": ["project"], "risk": ["revision", "objective"],
           "plan": ["risk"], "approval": ["plan"], "execute": ["approval"], "provenance": ["execute"],
           "evidence": ["execute"], "graph": ["evidence"], "regression": ["graph"], "root_cause": ["regression"],
           "recommend": ["graph"], "patch_propose": ["root_cause"], "patch_validate": ["patch_propose"]}
OK = ("completed", "partial")
INJECT = ("tamper_record", "graph_unavailable", "runner_unavailable", "analysis_error")
SCENARIOS = {  # controlled changes to the synthetic design; the expected effect is a label, not an input
    "alu_and": ({"alu_and": "a | b"}, "alu_and changed from a & b to a | b: t-and should regress"),
    "shifter": ({"shifter": "a >> (b & 31)"}, "shifter changed from << to >>: t-sll should regress"),
    "decode": ({"decode": "a ^ 0"}, "decode rewritten to an equivalent expression: every reader of decode is "
                                     "affected, nothing should fail"),
    "readme": ({}, "documentation only: low risk, nothing should regress"),
}


class WorkflowError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    REL.atomic_write_bytes(path, (json.dumps(obj, indent=1, sort_keys=True, default=str) + "\n").encode("utf-8"))


def _read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _safe_id(s: str) -> str:
    if not isinstance(s, str) or not re.fullmatch(r"[A-Za-z0-9][\w.-]{0,63}", s):
        raise WorkflowError(f"bad project id {s!r}: letters, digits, '.', '_', '-'; at most 64")
    return s


def project_dir(ws: Path, pid: str) -> Path:
    return Path(ws).resolve() / "projects" / _safe_id(pid)


def projects(ws: Path) -> List[Dict[str, Any]]:
    out = []
    for p in sorted((Path(ws) / "projects").glob("*/project.json")):
        try:
            out.append(_read_json(p))
        except (OSError, ValueError) as e:
            out.append({"project_id": p.parent.name, "error": f"unreadable project.json: {type(e).__name__}"})
    return out


# --- projects ----------------------------------------------------------------------------------

def init_demo(ws: Path, seed: int = 7, pid: str = "tinysoc-c") -> Dict[str, Any]:
    """Create the synthetic demo project: a fixture git repo with history and a graph that holds
    passing baselines (two clean campaigns, then three fault episodes, each reverted)."""
    pdir = project_dir(ws, pid)
    if (pdir / "project.json").exists():
        raise WorkflowError(f"project {pid} already exists in {ws}; run `demo clean` first")
    pdir.mkdir(parents=True)
    t0 = time.monotonic()
    h = BM.history(seed, pdir / "work")
    repo = h["repo"]
    g = B.ingest(h["runs"], repo)
    g.save(pdir / "graph.json")
    head = B.SC._git(repo, "rev-parse", "HEAD")
    proj = {"schema": SCHEMA, "project_id": pid, "name": "tinysoc-c (synthetic demo design)",
            "repo_url": B.REPO_URL, "repo_path": str(repo), "design": B.DESIGN, "data_kind": "synthetic",
            "baseline_revision": head, "verified_revision": head, "seed": seed, "created": _now(),
            "history": {"executions": len(h["runs"]), "campaigns": 8, "commits": int(B.SC._git(
                repo, "rev-list", "--count", "HEAD"))},
            "runner": "fixture", "notes": ["synthetic design and Python reference simulator",
                                           "records are real ava-evidence/1.0 records of real processes",
                                           "no Verilator, Spike, Vivado or hardware is used"]}
    _write_json(pdir / "project.json", proj)
    _write_json(pdir / "labels" / "history.json", {
        "note": "what the generator did; no workflow stage reads this directory",
        "episodes": ["h-shift (shifter mutated, then reverted)", "h-mul (mul truncated to 16 bits, then reverted)",
                     "h-lsu (lsu mutated, then reverted)"]})
    proj["setup_s"] = round(time.monotonic() - t0, 2)
    return proj


def register(ws: Path, pid: str, graph: Path, name: str = "", data_kind: str = "project",
             repo: Optional[Path] = None) -> Dict[str, Any]:
    """Register an existing graph (for example the Day 4 Ibex sample) as an analysis-only project."""
    pdir = project_dir(ws, pid)
    if (pdir / "project.json").exists():
        raise WorkflowError(f"project {pid} already exists")
    g = GraphStore.load(Path(graph))
    pdir.mkdir(parents=True)
    g.save(pdir / "graph.json")
    proj = {"schema": SCHEMA, "project_id": pid, "name": name or pid, "data_kind": data_kind,
            "repo_url": None, "repo_path": str(repo) if repo else None, "baseline_revision": None,
            "verified_revision": None, "runner": None, "created": _now(), "graph_stats": g.stats(),
            "notes": ["registered from an existing graph snapshot; no runner here"]}
    _write_json(pdir / "project.json", proj)
    return proj


def change(ws: Path, pid: str, scenario: str) -> Dict[str, Any]:
    """Commit one controlled change to the synthetic design.  The expected effect goes to labels/."""
    pdir = project_dir(ws, pid)
    proj = _read_json(pdir / "project.json")
    if proj.get("data_kind") != "synthetic" or not proj.get("repo_path"):
        raise WorkflowError("controlled changes are only for the synthetic demo project")
    if scenario not in SCENARIOS:
        raise WorkflowError(f"unknown scenario; known: {sorted(SCENARIOS)}")
    mods, label = SCENARIOS[scenario]
    repo = Path(proj["repo_path"])
    files = {f"rtl/{m}.sv": HO.rtl_text(m, e) for m, e in mods.items()} or {
        "README.md": "tinysoc-c\n\nnotes for the demo change\n"}
    step = int(B.SC._git(repo, "rev-list", "--count", "HEAD")) + 1
    sha = B.commit(repo, files, step, f"demo change: {scenario}")
    lab = pdir / "labels" / "changes.json"
    doc = _read_json(lab) if lab.exists() else {"note": "expected effects; no workflow stage reads this", "changes": []}
    doc["changes"].append({"commit": sha, "scenario": scenario, "files": sorted(files), "expected": label})
    _write_json(lab, doc)
    return {"commit": sha, "files": sorted(files), "scenario": scenario}


# --- workflow state ----------------------------------------------------------------------------

def _blank(pid: str, objective: str, budget_fraction: Optional[float], inject: List[str]) -> Dict[str, Any]:
    return {"schema": SCHEMA, "workflow_id": REL.new_id("WF"), "project_id": pid, "objective": objective,
            "created": _now(), "budget_fraction": budget_fraction, "inject": inject,
            "approvals": {}, "stages": [{"stage": n, "title": t, "status": "not_started"} for n, t in STAGES]}


def start(ws: Path, pid: str, objective: str, budget_fraction: Optional[float] = None,
          inject: Optional[List[str]] = None) -> Dict[str, Any]:
    pdir = project_dir(ws, pid)
    if not (pdir / "project.json").exists():
        wf = _blank(pid, objective, budget_fraction, inject or [])
        wf["stages"][0].update(status="blocked", error={"error_class": "component_unavailable",
                                                         "message": f"no project {pid} in this workspace"})
        return wf
    bad = [i for i in inject or [] if i not in INJECT]
    if bad:
        raise WorkflowError(f"unknown injection {bad}; known: {list(INJECT)}")
    if budget_fraction is not None and not (0 < budget_fraction <= 1):
        raise WorkflowError("budget_fraction must be in (0, 1]")
    wf = _blank(pid, objective, budget_fraction, inject or [])
    _save(ws, wf)
    return wf


def reset(ws: Path, pid: str, stage: str) -> Dict[str, Any]:
    """Set ``stage`` and every later stage back to not_started (after a fix, to run them again).
    Campaigns, records and patches already written stay on disk."""
    if stage not in NAMES:
        raise WorkflowError(f"unknown stage; known: {NAMES}")
    wf = load(ws, pid)
    for s in wf["stages"][NAMES.index(stage):]:
        for k in ("summary", "error", "reason", "blocked_by", "started", "finished", "duration_s"):
            s.pop(k, None)
        s["status"] = "not_started"
    wf["inject"] = []
    _save(ws, wf)
    return wf


def load(ws: Path, pid: str) -> Dict[str, Any]:
    p = project_dir(ws, pid) / "workflow.json"
    if not p.exists():
        raise WorkflowError(f"no workflow for {pid}; run `workflow start` first")
    return _read_json(p)


def _save(ws: Path, wf: Dict[str, Any]) -> None:
    pdir = project_dir(ws, wf["project_id"])
    _write_json(pdir / "workflow.json", wf)
    _write_json(pdir / "workflows" / f"{wf['workflow_id']}.json", wf)


def _stage(wf: Dict[str, Any], name: str) -> Dict[str, Any]:
    return wf["stages"][NAMES.index(name)]


def approve(ws: Path, pid: str, by: str, what: str = "campaign", note: str = "") -> Dict[str, Any]:
    """Record a named engineer's approval of the campaign or of patch validation."""
    if not isinstance(by, str) or not by.strip() or len(by) > 120:
        raise WorkflowError("an approval needs the engineer's name")
    if what not in ("campaign", "patch"):
        raise WorkflowError("approve what: campaign or patch")
    wf = load(ws, pid)
    st = _stage(wf, "approval" if what == "campaign" else "patch_validate")
    if st["status"] != "awaiting_approval":
        raise WorkflowError(f"nothing is waiting for a {what} approval (stage is {st['status']})")
    wf["approvals"][what] = {"by": by.strip(), "note": note, "time": _now()}
    st["status"] = "not_started"
    _save(ws, wf)
    return wf


# --- running -----------------------------------------------------------------------------------

class _Ctx:
    def __init__(self, ws: Path, wf: Dict[str, Any]):
        self.ws = Path(ws)
        self.wf = wf
        self.pdir = project_dir(ws, wf["project_id"])
        self.proj: Dict[str, Any] = _read_json(self.pdir / "project.json") \
            if (self.pdir / "project.json").exists() else {}
        self._g: Optional[GraphStore] = None
        self.data = wf.setdefault("data", {})
        self.rdir = self.pdir / "reports" / wf["workflow_id"]

    @property
    def repo(self) -> Optional[Path]:
        return Path(self.proj["repo_path"]) if self.proj.get("repo_path") else None

    def graph(self) -> GraphStore:
        if self._g is None:
            path = self.pdir / "graph.json"
            if "graph_unavailable" in self.wf["inject"]:
                raise REL.ComponentUnavailable("graph snapshot unreadable (injected for the demo)")
            self._g = GraphStore.load(path)
        return self._g

    def rel(self, p: Path) -> str:
        return str(Path(p).resolve().relative_to(self.pdir))


class _Unavailable(Exception):
    pass


class _Blocked(Exception):
    pass


class _Await(Exception):
    pass


def run(ws: Path, pid: str, until: Optional[str] = None) -> Dict[str, Any]:
    """Run every stage that can run now, in order; stop at an approval or at ``until``."""
    wf = load(ws, pid)
    ctx = _Ctx(ws, wf)
    lock = REL.FileLock(ctx.pdir / "workflow.lock", stale_after_s=600)
    try:
        lock.acquire("workflow")
    except REL.LockHeld as e:
        raise WorkflowError(f"a workflow run is already in progress: {e}")
    try:
        for name in NAMES:
            st = _stage(wf, name)
            if st["status"] in OK or st["status"] in ("skipped", "failed", "blocked", "unavailable"):
                continue
            bad = [d for d in DEPENDS.get(name, []) if _stage(wf, d)["status"] not in OK]
            if bad:
                if any(_stage(wf, d)["status"] in ("awaiting_approval", "not_started", "running") for d in bad):
                    break
                up = _stage(wf, bad[0])
                if up["status"] == "skipped":
                    why = up.get("reason") or (up.get("summary") or {}).get("reason")
                    st.update(status="skipped", reason=f"{bad[0]} was skipped: {why}")
                else:
                    st.update(status="blocked", blocked_by=bad, reason=f"{bad[0]} is {up['status']}")
                _save(ws, wf)
                continue
            t0 = time.monotonic()
            for k in ("summary", "error", "reason", "blocked_by"):
                st.pop(k, None)
            st.update(status="running", started=_now())
            _save(ws, wf)
            try:
                summary = FUNCS[name](ctx)
                status = summary.pop("_status", "completed") if isinstance(summary, dict) else "completed"
                st.update(status=status, summary=summary)
                if status == "skipped":
                    st["reason"] = summary.get("reason")
            except _Await as e:
                st.update(status="awaiting_approval", reason=str(e))
            except _Unavailable as e:
                st.update(status="unavailable", error={"error_class": "component_unavailable", "message": str(e)})
            except _Blocked as e:
                st.update(status="blocked", reason=str(e))
            except Exception as e:  # the stage failed; later stages see it and block, nothing is faked
                cls = REL.classify(e, stage=_CLASS_STAGE.get(name, "analysis"))
                st.update(status="failed", error={"error_class": cls, "message": f"{type(e).__name__}: {e}"[:400],
                                                  "where": traceback.extract_tb(e.__traceback__)[-1].name})
            st["finished"] = _now()
            st["duration_s"] = round(time.monotonic() - t0, 3)
            REL.event("workflow", name, st["status"], correlation_id=wf["workflow_id"],
                      duration_s=st["duration_s"], error_class=(st.get("error") or {}).get("error_class"))
            _save(ws, wf)
            if st["status"] == "awaiting_approval" or name == until:
                break
        return wf
    finally:
        lock.release()


_CLASS_STAGE = {"execute": "scheduler", "provenance": "evidence", "evidence": "evidence", "graph": "ingest",
                "workspace": "presentation", "patch_validate": "execution"}


def _project(c: _Ctx) -> Dict[str, Any]:
    p = c.pdir / "project.json"
    if not p.exists():
        raise _Blocked(f"no project {c.wf['project_id']}")
    c.proj = _read_json(p)
    return {"project_id": c.proj["project_id"], "name": c.proj["name"], "data_kind": c.proj["data_kind"],
            "repo_url": c.proj.get("repo_url"), "runner": c.proj.get("runner")}


def _load_proj(c: _Ctx) -> None:
    if not c.proj:
        c.proj = _read_json(c.pdir / "project.json")


def _revision(c: _Ctx) -> Dict[str, Any]:
    _load_proj(c)
    if not c.repo or not (c.repo / ".git").exists():
        raise _Blocked("no repository for this project: risk, planning and execution need one")
    head = B.SC._git(c.repo, "rev-parse", "HEAD")
    dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=c.repo, capture_output=True,
                                text=True, check=True).stdout.strip())
    base = c.proj.get("verified_revision")
    files = B.SC._git(c.repo, "diff", "--name-only", base, head).split() if base and base != head else []
    c.data.update(head=head, base=base, changed_files=files)
    out = {"head": head, "verified_revision": base, "dirty": dirty, "changed_files": files}
    if dirty:
        out["_status"] = "partial"
        out["note"] = "the working tree has uncommitted changes; runs will record dirty=True"
    return out


def _objective(c: _Ctx) -> Dict[str, Any]:
    o = c.wf.get("objective") or ""
    if not o.strip():
        raise _Blocked("no verification objective was given")
    return {"objective": o, "budget_fraction": c.wf.get("budget_fraction")}


def _risk(c: _Ctx) -> Dict[str, Any]:
    _load_proj(c)
    files = c.data.get("changed_files") or []
    if not files:
        raise _Blocked("no change between the verified revision and HEAD: nothing to assess")
    r = RK.assess(c.graph(), files=files)
    _write_json(c.rdir / "risk_assessment.json", r)
    c.data["risk_id"] = r["assessment_id"]
    return {k: r[k] for k in ("assessment_id", "overall", "affected_modules", "interpretation",
                              "missing_information")}


def _plan(c: _Ctx) -> Dict[str, Any]:
    files = c.data["changed_files"]
    g = c.graph()
    cons: Dict[str, Any] = {"max_parallel": 2}
    # the statement and workflow id are part of the objective, so each workflow gets its own campaign id
    obj = {"kind": "transitive_dependents", "files": files, "statement": c.wf["objective"],
           "workflow_id": c.wf["workflow_id"]}
    full = P.plan(g, obj, catalog=B.CATALOG, constraints=cons, source_revision=c.data["head"])
    plan = full
    frac = c.wf.get("budget_fraction")
    if frac and frac < 1:
        budget = round(full["estimated_duration"]["sequential_s"] * frac, 4)
        plan = P.plan(g, obj, catalog=B.CATALOG, constraints=dict(cons, budget_s=budget),
                      source_revision=c.data["head"])
    root = c.pdir / "campaigns"
    root.mkdir(exist_ok=True)
    cdir = S.create(root, plan)
    c.data["campaign_dir"] = c.rel(cdir)
    _write_json(c.rdir / "campaign_plan.json", plan)
    if plan is not full:
        _write_json(c.rdir / "campaign_plan_unbudgeted.json", full)
    return {"campaign_id": plan["campaign_id"], "selected": [
        {"test": s["test"], "priority": s["priority"], "stage": s["stage"], "estimated_s": s["estimated_s"],
         "why": s.get("reasons") or s.get("why")} for s in plan["selected_tests"]],
        "excluded": plan["excluded_tests"], "budget": plan["budget"],
        "estimated_duration": plan["estimated_duration"],
        "unbudgeted_selected": len(full["selected_tests"]) if plan is not full else None}


def _approval(c: _Ctx) -> Dict[str, Any]:
    a = c.wf["approvals"].get("campaign")
    if not a:
        raise _Await("the campaign waits for a named engineer: `workflow approve --by NAME`")
    cdir = c.pdir / c.data["campaign_dir"]
    S.approve(cdir, a["by"], note=a.get("note") or "approved in the workflow")
    return {"approved_by": a["by"], "time": a["time"], "campaign_state": S.state(cdir)}


def _execute(c: _Ctx) -> Dict[str, Any]:
    _load_proj(c)
    if c.proj.get("runner") != "fixture" or "runner_unavailable" in c.wf["inject"]:
        raise _Unavailable("no runner for this design here (the synthetic fixture runner is the only one "
                           "available in this environment; Verilator/Spike runs happen on the laptop)")
    cdir = c.pdir / c.data["campaign_dir"]
    runs: List[Dict[str, str]] = []

    def keep(rec, work):
        runs.append({"execution_id": rec["execution_id"], "run_dir": c.rel(work)})
    st = S.run(cdir, B.make_runner(c.pdir / "runs", c.repo), workers=2, on_record=keep)
    res = st["results"] or {}
    c.data["runs"] = runs
    out = {"campaign_state": st["state"], "audit_chain": st["audit_chain"],
           **{k: res.get(k) for k in ("runs", "passed", "failed", "blocked", "failing_tests", "retried",
                                      "measured_wall_s", "estimated_sequential_s")}}
    if st["state"] != "COMPLETED":
        out["_status"] = "failed"
    if "tamper_record" in c.wf["inject"] and runs:
        victim = c.pdir / runs[0]["run_dir"] / "bug_report.json"
        if victim.exists():
            victim.write_text(victim.read_text(encoding="utf-8") + " ", encoding="utf-8")
            out["injected"] = f"edited an output of {runs[0]['execution_id']} after sealing (demo)"
    return out


def _records(c: _Ctx) -> List[Tuple[Dict[str, Any], Path]]:
    cdir = c.pdir / c.data["campaign_dir"]
    by_id = {r["execution_id"]: c.pdir / r["run_dir"] for r in c.data.get("runs", [])}
    out = []
    for p in sorted((cdir / "records").glob("*.json")):
        rec = _read_json(p)
        out.append((rec, by_id.get(rec.get("execution_id"), Path("/nonexistent"))))
    return out


REQUIRED_PROVENANCE = ("source.commit", "source_hashes", "test.id", "test.config_sha256", "tools", "seed",
                       "execution.exit_status", "environment", "artifacts")


def _get(rec: Dict[str, Any], dotted: str) -> Any:
    if dotted == "source_hashes":
        return [a for a in rec.get("artifacts") or [] if isinstance(a, dict) and a.get("role") == "source"
                and a.get("sha256")]
    cur: Any = rec
    for k in dotted.split("."):
        cur = cur.get(k) if isinstance(cur, dict) else None
    return cur


def _provenance(c: _Ctx) -> Dict[str, Any]:
    rows, incomplete = [], 0
    for rec, _ in _records(c):
        missing = [f for f in REQUIRED_PROVENANCE if _get(rec, f) in (None, [], {})]
        incomplete += bool(missing)
        rows.append({"execution_id": rec.get("execution_id"), "test": _get(rec, "test.id"),
                     "commit": (_get(rec, "source.commit") or "")[:12] or None,
                     "dirty": _get(rec, "source.dirty"), "seed": rec.get("seed"),
                     "tools": [f"{t.get('name')} {t.get('version')}" for t in rec.get("tools") or []],
                     "isolation": _get(rec, "execution.isolation"), "missing": missing})
    if not rows:
        raise _Blocked("the campaign produced no records")
    _write_json(c.rdir / "provenance.json", rows)
    return {"records": len(rows), "complete": len(rows) - incomplete, "incomplete": incomplete,
            "required": list(REQUIRED_PROVENANCE), "_status": "partial" if incomplete else "completed"}


def _evidence(c: _Ctx) -> Dict[str, Any]:
    rows, valid = [], []
    for rec, work in _records(c):
        a = TR.assess(rec, base_dir=work if work.exists() else None)
        rows.append({"execution_id": a.execution_id, "outcome": a.execution_outcome,
                     "validation": a.validation.get("state"), "integrity": a.evidence_integrity,
                     "trust": a.overall, "rule": a.rule, "reasons": a.reasons[:6]})
        if a.overall not in (TR.INVALID,) and a.evidence_integrity != "BROKEN":
            valid.append(a.execution_id)
    if not rows:
        raise _Blocked("no records to validate")
    _write_json(c.rdir / "evidence_assessment.json", rows)
    c.data["valid_executions"] = valid
    counts: Dict[str, int] = {}
    for r in rows:
        counts[r["trust"]] = counts.get(r["trust"], 0) + 1
    rejected = [r["execution_id"] for r in rows if r["execution_id"] not in valid]
    return {"records": len(rows), "trust_states": counts, "rejected": rejected,
            "_status": "partial" if rejected else "completed"}


def _graph(c: _Ctx) -> Dict[str, Any]:
    g = c.graph()
    before = g.stats()
    keep = set(c.data.get("valid_executions") or [])
    runs = [(r, w) for r, w in _records(c) if r.get("execution_id") in keep]
    if not runs:
        raise _Blocked("no valid records to ingest")
    B.ingest(runs, c.repo, g)
    g.save(c.pdir / "graph.json")
    after = g.stats()
    return {"ingested": len(runs), "excluded_invalid": len(_records(c)) - len(runs),
            "nodes": [before.get("nodes"), after.get("nodes")], "edges": [before.get("edges"), after.get("edges")],
            "revision": g.revision}


def _campaign_execs(c: _Ctx) -> List[str]:
    return [r["execution_id"] for r in c.data.get("runs", []) if r["execution_id"] in
            set(c.data.get("valid_executions") or [])]


def _regression(c: _Ctx) -> Dict[str, Any]:
    if "analysis_error" in c.wf["inject"]:
        raise RuntimeError("regression analysis raised (injected for the demo)")
    g = c.graph()
    mine = set(_campaign_execs(c))
    events = [e for e in H.regression_events(g) if e["failing"] in mine]
    failing = sorted({f["execution"] for f in H.executions_of(g) if f["execution"] in mine
                      and f["outcome"] == "fail"})
    no_base = sorted({H.facts(g, g.find("Execution", id=x))["test"] for x in failing}
                     - {e["test"] for e in events})
    c.data["failing_executions"] = failing
    _write_json(c.rdir / "regression_events.json", events)
    return {"campaign_executions": len(mine), "failing_executions": len(failing),
            "regressions": [{k: e[k] for k in ("test", "baseline", "failing", "cause", "repo_files_changed")}
                            for e in events],
            "failures_without_passing_baseline": no_base}


def _root_cause(c: _Ctx) -> Dict[str, Any]:
    failing = c.data.get("failing_executions") or []
    if not failing:
        c.wf["data"]["reports"] = []
        return {"_status": "skipped", "reason": "no failing execution in this campaign"}
    g = c.graph()
    seen, reps = set(), []
    for x in failing:
        test = H.facts(g, g.find("Execution", id=x))["test"]
        if test in seen or len(reps) >= 3:
            continue
        seen.add(test)
        fid = g.find("Failure", execution=x, index=0)
        if fid is None:
            continue
        rep = D.debug_failure(g, fid)
        name = f"investigation_{test}.json"
        _write_json(c.rdir / name, rep)
        (c.rdir / f"investigation_{test}.md").write_text(D.render_markdown(rep), encoding="utf-8")
        reps.append(name)
    c.data["reports"] = reps
    summ = []
    for name in reps:
        rep = _read_json(c.rdir / name)
        con = rep["conclusion"]
        summ.append({"report": name, "failure": rep.get("failure"), "test": rep.get("test"),
                     "kind": con.get("kind"), "tier": con.get("tier"), "commit": (con.get("commit") or "")[:12] or None,
                     "files": con.get("files") or rep["steps"]["4_revision_changes"].get("changed_files_read"),
                     "missing_evidence": con.get("missing_evidence")})
    return {"investigations": summ}


def _recommend(c: _Ctx) -> Dict[str, Any]:
    r = RC.recommend_tests(c.graph(), files=c.data.get("changed_files") or [])
    _write_json(c.rdir / "recommendations.json", r)
    recs = r.get("recommendations") or []
    return {"recommendations": [{k: x.get(k) for k in ("test", "priority", "addresses", "diagnostic_value",
                                                       "diagnostic_value_why")} for x in recs[:10]],
            "total": len(recs), "executed": False}


def _patch_propose(c: _Ctx) -> Dict[str, Any]:
    reps = c.data.get("reports") or []
    if not reps:
        return {"_status": "skipped", "reason": "no investigation report to act on"}
    old = c.data.get("patch_dir")
    if old and (c.pdir / old / "patch.json").exists():  # a re-run keeps the proposal it already made
        rec = PA.load(c.pdir / old)
        return {"patch_id": rec["patch_id"], "reused": True, "origin": rec.get("origin"),
                "files": rec.get("modified_files"), "hypothesis": rec.get("root_cause_hypothesis"),
                "diff": (c.pdir / old / "patch.diff").read_text(encoding="utf-8"), "state": rec["state"]}
    g = c.graph()
    tried = []
    for name in reps:
        rep = _read_json(c.rdir / name)
        res = PA.propose(g, rep, c.repo, c.pdir / "patches", actor="ava-workflow")
        if res.get("proposed"):
            c.data["patch_dir"] = c.rel(Path(res["dir"]))
            diff = (Path(res["dir"]) / "patch.diff").read_text(encoding="utf-8")
            return {"patch_id": res["patch_id"], "from": name, "origin": res["record"].get("origin"),
                    "files": res["record"].get("modified_files"),
                    "hypothesis": res["record"].get("root_cause_hypothesis"),
                    "diff": diff, "state": PA.load(Path(res["dir"]))["state"]}
        tried.append({"report": name, "why": res.get("why"), "suggestion": res.get("suggestion")})
    return {"_status": "skipped", "reason": "no investigation reached a commit conclusion strong enough "
                                            "for a source patch", "tried": tried}


def _patch_validate(c: _Ctx) -> Dict[str, Any]:
    a = c.wf["approvals"].get("patch")
    if not a:
        raise _Await("patch validation waits for a named engineer: `workflow approve --what patch --by NAME`")
    pdir = c.pdir / c.data["patch_dir"]
    if PA.load(pdir)["state"] == "PROPOSED":
        PA.transition(pdir, f"engineer:{a['by']}", "approve_validation", {"note": "workflow"})
    rundir = c.pdir / "runs" / "validation"

    def runner(tree: Path, test: str, eid: str, setup: Dict[str, Any]):
        cfg = {k: v for k, v in (setup.get("config") or {}).items() if k not in ("design", "bench")}
        tool = (setup.get("tools") or {}).get(B.TOOL, "3.0")
        return B.run_test(rundir, Path(tree), eid, "k-validate", test, seed=setup.get("seed") or 1,
                          tool=tool, config=cfg or None)
    before = PA.refs_snapshot(c.repo)
    v = PV.validate(pdir, c.repo, c.graph(), runner, lambda runs, repo: B.ingest(runs, repo),
                    elaborate=HO.elaborate)
    after = PA.refs_snapshot(c.repo)
    _write_json(c.rdir / "patch_validation.json", v)
    steps = v.get("steps") or {}
    comp = steps.get("6_comparison") or []
    out = {"status": v.get("status"), "approved_by": a["by"], "repository_refs_unchanged": before == after,
           "hardware_executed": v.get("hardware_executed"), "note": v.get("note"),
           "applies": (steps.get("1_applicability") or {}).get("applies"),
           "elaboration": {k: (steps.get("2_elaboration") or {}).get(k) for k in ("executed", "ok", "tool")},
           "comparisons": [{"test": x["test"], "group": x.get("group"),
                            "control": (x.get("control") or {}).get("outcome"),
                            "patched": (x.get("patched") or {}).get("outcome"),
                            "status": (x.get("comparison") or {}).get("status")} for x in comp],
           "new_failures": steps.get("7_new_failures"),
           "provenance": {k: (steps.get("8_provenance") or {}).get(k) for k in ("runs", "not_run", "weak_or_dirty")}}
    if v.get("status") in ("PATCH_REJECTED", "TESTS_FAILED"):
        out["_status"] = "failed"
    elif v.get("status") in ("PARTIALLY_VALIDATED", "PATCH_NOT_TESTED"):
        out["_status"] = "partial"
    return out


def _workspace(c: _Ctx) -> Dict[str, Any]:
    counts: Dict[str, int] = {}
    for s in c.wf["stages"]:
        if s["stage"] != "workspace":
            counts[s["status"]] = counts.get(s["status"], 0) + 1
    view = view_model(c.ws, c.wf["project_id"], c.wf)
    _write_json(c.rdir / "workspace_view.json", view)
    return {"stage_status_counts": counts, "view": f"reports/{c.wf['workflow_id']}/workspace_view.json"}


FUNCS: Dict[str, Callable[[_Ctx], Dict[str, Any]]] = {
    "project": _project, "revision": _revision, "objective": _objective, "risk": _risk, "plan": _plan,
    "approval": _approval, "execute": _execute, "provenance": _provenance, "evidence": _evidence,
    "graph": _graph, "regression": _regression, "root_cause": _root_cause, "recommend": _recommend,
    "patch_propose": _patch_propose, "patch_validate": _patch_validate, "workspace": _workspace}


def accept(ws: Path, pid: str, by: str) -> Dict[str, Any]:
    """After a completed workflow, an engineer may move the project's verified revision to HEAD."""
    wf = load(ws, pid)
    if _stage(wf, "evidence")["status"] not in OK or _stage(wf, "graph")["status"] not in OK:
        raise WorkflowError("the revision can be accepted only after evidence and graph stages completed")
    pdir = project_dir(ws, pid)
    proj = _read_json(pdir / "project.json")
    proj["verified_revision"] = wf["data"]["head"]
    proj.setdefault("accepted", []).append({"revision": wf["data"]["head"], "by": by, "time": _now(),
                                            "workflow": wf["workflow_id"]})
    _write_json(pdir / "project.json", proj)
    return proj


# --- read model for the workspace UI ------------------------------------------------------------

def _maybe(rdir: Path, name: str) -> Any:
    p = rdir / name
    if not p.exists():
        return None
    try:
        return _read_json(p)
    except (OSError, ValueError):
        return {"error": f"{name} is unreadable"}


def workflows(ws: Path, pid: str) -> List[Dict[str, Any]]:
    out = []
    for p in sorted((project_dir(ws, pid) / "workflows").glob("WF-*.json")):
        try:
            d = _read_json(p)
        except (OSError, ValueError):
            out.append({"workflow_id": p.stem, "error": "unreadable"})
            continue
        counts: Dict[str, int] = {}
        for s in d["stages"]:
            counts[s["status"]] = counts.get(s["status"], 0) + 1
        out.append({"workflow_id": d["workflow_id"], "objective": d.get("objective"), "created": d.get("created"),
                    "inject": d.get("inject"), "status_counts": counts})
    return sorted(out, key=lambda x: x.get("created") or "")


def view_model(ws: Path, pid: str, wf: Optional[Dict[str, Any]] = None,
               workflow_id: Optional[str] = None, graph_stats: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Everything the workspace shows for one project and one workflow, read from disk.  A missing
    piece is ``None`` (not yet produced), never an empty list or a zero standing in for it."""
    pdir = project_dir(ws, pid)
    proj = _read_json(pdir / "project.json")
    if wf is None and workflow_id:
        if not re.fullmatch(r"WF-[0-9a-f]{16}", workflow_id) or not (pdir / "workflows" / f"{workflow_id}.json").exists():
            raise WorkflowError(f"no workflow {workflow_id} in {pid}")
        wf = _read_json(pdir / "workflows" / f"{workflow_id}.json")
    if wf is None:
        wf = _read_json(pdir / "workflow.json") if (pdir / "workflow.json").exists() else None
    rdir = pdir / "reports" / (wf["workflow_id"] if wf else "-")
    camp = None
    if wf and (wf.get("data") or {}).get("campaign_dir"):
        cdir = pdir / wf["data"]["campaign_dir"]
        try:
            st = S.status(cdir)
            plan = S.load(cdir)
            camp = {"campaign_id": st["campaign_id"], "state": st["state"], "audit_chain": st["audit_chain"],
                    "audit": [{k: e.get(k) for k in ("at", "actor", "action", "seq")} for e in st["audit"]],
                    "results": st["results"], "panel": forge.campaign_panel(plan, st)}
        except Exception as e:  # shown as an error state, not hidden
            camp = {"error": f"campaign unreadable: {type(e).__name__}: {e}"}
    patch = None
    if wf and (wf.get("data") or {}).get("patch_dir"):
        pd = pdir / wf["data"]["patch_dir"]
        try:
            rec = PA.load(pd)
            patch = {"patch_id": rec.get("patch_id"), "state": rec.get("state"), "files": rec.get("modified_files"),
                     "hypothesis": rec.get("root_cause_hypothesis"), "origin": rec.get("origin"), "diff": (pd / "patch.diff").read_text(encoding="utf-8"),
                     "log_chain": PA.verify_log(pd / "audit.jsonl") if (pd / "audit.jsonl").exists() else None,
                     "validation": _maybe(rdir, "patch_validation.json")}
        except Exception as e:
            patch = {"error": f"patch unreadable: {type(e).__name__}: {e}"}
    investigations = []
    for name in (wf or {}).get("data", {}).get("reports") or []:
        investigations.append(_maybe(rdir, name))
    gs = graph_stats
    if gs is None:  # the workspace passes stats from its cache; loading a large graph costs a second
        try:
            gs = GraphStore.load(pdir / "graph.json").stats()
        except Exception as e:
            gs = {"error": f"graph unreadable: {type(e).__name__}"}
    head = None
    if proj.get("repo_path") and Path(proj["repo_path"]).exists():
        try:
            log = B.SC._git(Path(proj["repo_path"]), "log", "-n", "8", "--format=%H%x09%cI%x09%s")
            head = [dict(zip(("commit", "time", "subject"), ln.split("\t"))) for ln in log.splitlines()]
        except Exception:
            head = None
    return {"schema": "ava-workspace-view/1.0", "generated": _now(), "project": proj, "revisions": head,
            "graph": gs, "workflow": wf, "workflows": workflows(ws, pid), "campaign": camp,
            "risk": _maybe(rdir, "risk_assessment.json"),
            "plan": _maybe(rdir, "campaign_plan.json"), "plan_unbudgeted": _maybe(rdir, "campaign_plan_unbudgeted.json"),
            "provenance": _maybe(rdir, "provenance.json"), "evidence": _maybe(rdir, "evidence_assessment.json"),
            "regressions": _maybe(rdir, "regression_events.json"), "investigations": investigations or None,
            "recommendations": _maybe(rdir, "recommendations.json"), "patch": patch,
            "labels_hidden": (pdir / "labels").exists()}


def clean(ws: Path) -> Dict[str, Any]:
    """Remove a demo workspace (only a directory that holds ``projects/`` and nothing unexpected)."""
    ws = Path(ws).resolve()
    if not (ws / "projects").is_dir():
        raise WorkflowError(f"{ws} is not a workspace (no projects/)")
    extra = [p.name for p in ws.iterdir() if p.name not in ("projects", "tokens.json", "audit.txt", "README.txt")]
    if extra:
        raise WorkflowError(f"refusing to delete {ws}: it holds other files {extra[:5]}")
    _rmtree(ws)
    return {"removed": str(ws)}


def _rmtree(path: Path) -> None:
    """rmtree that also removes read-only files (git objects), which Windows refuses to delete."""
    def retry(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=retry)
    else:
        shutil.rmtree(path, onerror=retry)
