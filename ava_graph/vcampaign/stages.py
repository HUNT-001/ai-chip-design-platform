"""Stage kinds and the runner the Day 8 scheduler calls for each stage.

A stage is one tool invocation.  Its command, inputs and outputs are fixed
by its kind; its arguments come from the campaign spec.  The runner:

* gives every execution its own work directory, ``<run_root>/<execution_id>``,
  so two stages (or two campaigns) never share a build or output directory
* copies what a stage needs from the stage it depends on, after re-hashing
  the file against the upstream record; a mismatch stops the stage
* runs the command through ``ava_evidence.manifest.run_and_record`` with a
  timeout and the allow-listed environment and resource limits, so the
  sealed record holds the command, the tool versions, the source revision,
  the hashes of every input, source, output and log, and the exit status
* records a stage whose tool is not on PATH without running anything: no
  exit status, outcome ``error``, ``error: tool unavailable: <tool>``

The runner never decides a verdict.  The outcome is the observed exit status
of the stage's driver (see drivers/README.md); normalize.py re-reads the raw
tool output and flags any disagreement.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from ava_evidence import manifest as M

from . import tools as T
from ..eda import config as CFG

DRIVERS = "ava_graph/vcampaign/drivers"
# Every stage runs under bubblewrap (ava_evidence/sandbox.py), and is refused where none is usable.
# Running without one takes an explicit {"sandbox": "unsafe-no-sandbox"}, which the record keeps (#265).
ISOLATION = {"cpu_s": 900, "memory_mb": 4096, "file_mb": 512, "sandbox": "bwrap"}


def sandboxed(isolation: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """``isolation`` with the sandbox required unless it names a mode itself."""
    iso = dict(isolation or {})
    iso.setdefault("sandbox", ISOLATION["sandbox"])
    return iso


class StageError(ValueError):
    pass


def _defines(args: Dict[str, Any]) -> List[str]:
    return [f"-D{k}={int(v)}" for k, v in sorted((args.get("defines") or {}).items())]


def _repo(paths: List[str]) -> List[str]:
    return [f"{M.REPO_PREFIX}{p}" for p in paths]


# kind -> (tools it needs, activity, exit semantics, upstream kinds it may consume)
KINDS: Dict[str, Dict[str, Any]] = {
    "verilator_build": {"tools": ["verilator"], "activity": "simulation", "exit": "posix",
                        "role": "build", "consumes": []},
    "verilator_run": {"tools": ["verilator"], "activity": "simulation", "exit": "ava",
                      "role": "simulation", "consumes": ["verilator_build"]},
    "icarus_build": {"tools": ["iverilog"], "activity": "simulation", "exit": "posix",
                     "role": "build", "consumes": []},
    "icarus_run": {"tools": ["iverilog"], "activity": "simulation", "exit": "ava",
                   "role": "simulation", "consumes": ["icarus_build"]},
    "cocotb_build": {"tools": ["cocotb-config", "verilator"], "activity": "simulation", "exit": "ava",
                     "role": "build", "consumes": []},
    "cocotb_test": {"tools": ["cocotb-config", "verilator"], "activity": "simulation", "exit": "ava",
                    "role": "simulation", "consumes": ["cocotb_build"]},
    "formal": {"tools": ["yosys", "yosys-smtbmc", "z3"], "activity": "formal", "exit": "ava",
               "role": "formal", "consumes": []},
}
REQUIRED_ARGS = {
    "verilator_build": ("top", "sources"), "verilator_run": (),
    "icarus_build": ("top", "sources"), "icarus_run": (),
    "cocotb_build": ("top", "sources"), "cocotb_test": ("top", "test_dir", "test_module"),
    "formal": ("top", "sources", "mode", "depth"),
}


def command_for(stage: Dict[str, Any]) -> Dict[str, Any]:
    """The command, repo sources, local inputs and outputs of one stage (nothing runs)."""
    kind, a = stage["kind"], stage.get("args") or {}
    py = M.PYTHON_PLACEHOLDER
    if kind == "verilator_build":
        if a.get("coverage"):
            # Day 18: a coverage build.  Verilator 5.020's generated --main never writes coverage.dat, so the
            # build links drivers/vl_cov_main.cpp (same run loop, then writes the database) instead.
            main = f"{DRIVERS}/vl_cov_main.cpp"
            cmd = ["verilator", "--cc", "--exe", "--build", "--timing", "-Wno-fatal", "--coverage", "--prefix", "Vtb",
                   "--top-module", a["top"], "-Mdir", "obj", *_defines(a), *_repo(a["sources"]),
                   f"{M.REPO_PREFIX}{main}", "-o", "Vtb"]
            return {"command": cmd, "repo_sources": [*a["sources"], main], "inputs": ["build.json"],
                    "outputs": ["obj/Vtb"], "write": {"build.json": a}}
        cmd = ["verilator", "--binary", "--timing", "-Wno-fatal", "--top-module", a["top"], "-Mdir", "obj",
               *_defines(a), *_repo(a["sources"]), "-o", "Vtb"]
        return {"command": cmd, "repo_sources": a["sources"], "inputs": ["build.json"], "outputs": ["obj/Vtb"],
                "write": {"build.json": a}}
    if kind == "verilator_run":
        seed = int(stage["seed"])
        cmd = [py, f"{M.REPO_PREFIX}{DRIVERS}/sim_drive.py", "sim.log", "./Vtb", f"+verilator+seed+{seed}"]
        out = {"command": cmd, "repo_sources": [f"{DRIVERS}/sim_drive.py"], "inputs": ["Vtb"],
               "outputs": ["sim.log"], "copy": {"verilator_build": {"obj/Vtb": "Vtb"}}}
        if a.get("coverage"):  # a --coverage binary writes coverage.dat in its working directory at exit
            out["optional_outputs"] = ["coverage.dat"]
        return out
    if kind == "icarus_build":
        cmd = ["iverilog", "-g2012", "-s", a["top"], *_defines(a), "-o", "tb.vvp", *_repo(a["sources"])]
        return {"command": cmd, "repo_sources": a["sources"], "inputs": ["build.json"], "outputs": ["tb.vvp"],
                "write": {"build.json": a}}
    if kind == "icarus_run":
        cmd = [py, f"{M.REPO_PREFIX}{DRIVERS}/sim_drive.py", "sim.log", "vvp", "-n", "tb.vvp"]
        return {"command": cmd, "repo_sources": [f"{DRIVERS}/sim_drive.py"], "inputs": ["tb.vvp"],
                "outputs": ["sim.log"], "copy": {"icarus_build": {"tb.vvp": "tb.vvp"}}}
    if kind == "cocotb_build":
        cmd = [py, f"{M.REPO_PREFIX}{DRIVERS}/cocotb_drive.py", "build", "verilator", a["top"], "params.json",
               "sim_build", *_repo(a["sources"])]
        return {"command": cmd, "repo_sources": [*a["sources"], f"{DRIVERS}/cocotb_drive.py"],
                "inputs": ["params.json"], "outputs": [f"sim_build/{a['top']}"], "output_dirs": ["sim_build"],
                "write": {"params.json": a.get("params") or {}}}
    if kind == "cocotb_test":
        seed = int(stage["seed"])
        plus = [f"+{k}={v}" for k, v in sorted((a.get("plusargs") or {}).items())]
        cmd = [py, f"{M.REPO_PREFIX}{DRIVERS}/cocotb_drive.py", "test", "verilator", a["top"], "sim_build",
               f"{M.REPO_PREFIX}{a['test_dir']}", a["test_module"], str(seed), "results.xml", *plus]
        return {"command": cmd,
                "repo_sources": [f"{a['test_dir']}/{a['test_module']}.py", f"{DRIVERS}/cocotb_drive.py"],
                "inputs": [f"sim_build/{a['top']}"], "outputs": ["results.xml"],
                "optional_outputs": ["results.canonical.json"],
                "copy": {"cocotb_build": {"sim_build": "sim_build"}}}
    if kind == "formal":
        cmd = [py, f"{M.REPO_PREFIX}{DRIVERS}/formal_drive.py", a["mode"], str(int(a["depth"])),
               a.get("solver", "z3"), a["top"], "params.json", *_repo(a["sources"])]
        return {"command": cmd, "repo_sources": [*a["sources"], f"{DRIVERS}/formal_drive.py"],
                "inputs": ["params.json"], "outputs": ["formal_result.json", "yosys.log"],
                "optional_outputs": ["bmc.log", "induction.log", "cex.vcd"],
                "write": {"params.json": a.get("params") or {}}}
    raise StageError(f"unknown stage kind {kind!r}")


def _upstream(cdir: Path, run_root: Path, stage_id: str) -> Tuple[Dict[str, Any], Path]:
    """The newest verdict record of ``stage_id`` in this campaign, digest checked."""
    best: Optional[Tuple[str, Dict[str, Any]]] = None
    for p in sorted((Path(cdir) / "records").glob("*.json")):
        try:
            rec = json.loads(p.read_bytes())
        except (OSError, ValueError):
            continue
        if (rec.get("test") or {}).get("id") != stage_id:
            continue
        if rec.get("record_digest") != M.record_digest(rec):
            raise StageError(f"record {p.name} of {stage_id} does not match its digest")
        if (rec.get("execution") or {}).get("outcome") == "pass":
            best = (p.name, rec)
    if best is None:
        raise StageError(f"no passing record of prerequisite {stage_id}")
    rec = best[1]
    return rec, Path(run_root) / rec["execution_id"]


def _copy_verified(rec: Dict[str, Any], work_up: Path, src_rel: str, dst: Path) -> None:
    src = work_up / src_rel
    arts = {a.get("path"): a for a in rec.get("artifacts") or [] if a.get("role") == "output"}
    checked = [p for p in arts if p == src_rel or p.startswith(src_rel.rstrip("/") + "/")]
    if not checked:
        raise StageError(f"{src_rel} is not an output of {rec['execution_id']}")
    for p in checked:
        f = work_up / p
        if not f.is_file() or M.sha256_file(f) != arts[p].get("sha256"):
            raise StageError(f"{p} from {rec['execution_id']} no longer matches its record")
    if src.is_dir():
        shutil.copytree(src, dst, symlinks=False)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def invalid_record(task: Dict[str, Any], stage: Dict[str, Any], problems: List[str],
                   probes: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """A record of a stage that was not run because its configuration was refused."""
    rec = unavailable_record(task, stage, [], probes, sealed=False)
    rec["execution"]["error"] = "invalid configuration: " + "; ".join(problems)
    return M.seal(rec)


def _files_under(work: Path, rel: str) -> List[str]:
    d = Path(work) / rel
    if not d.is_dir():
        return [rel]
    return sorted(p.relative_to(work).as_posix() for p in d.rglob("*") if p.is_file() and not p.is_symlink())


def unavailable_record(task: Dict[str, Any], stage: Dict[str, Any], missing: List[str],
                       probes: Dict[str, Dict[str, Any]], sealed: bool = True) -> Dict[str, Any]:
    """A record of a stage that was not run because a tool it needs is missing."""
    rec = M.new_record(activity=KINDS[stage["kind"]]["activity"], test_id=task["test"],
                       execution_id=task["execution_id"], campaign_id=task["campaign_id"],
                       seed=stage.get("seed"), test_config=stage_config(stage), producer="ava-vcampaign")
    rec["tools"] = [M.python_tool(), *T.record_entries(probes)]
    rec["execution"] = {"command": None, "started_at": M.utc_now(), "ended_at": M.utc_now(),
                        "duration_s": 0.0, "exit_status": None, "exit_semantics": KINDS[stage["kind"]]["exit"],
                        "outcome": "error", "observed_by": "engine_error",
                        "error": "tool unavailable: " + ", ".join(missing)}
    return M.seal(rec) if sealed else rec


# Stages without a seed: a build has no stimulus; Icarus's $urandom with no seed argument
# replays the same fixed sequence on every run (checked in DAY_14_END_TO_END_VALIDATION.md),
# so its stimulus is fixed, like a directed test.  The declaration is part of the hashed config.
UNSEEDED = {"verilator_build": "a build has no stimulus", "icarus_build": "a build has no stimulus",
            "cocotb_build": "a build has no stimulus",
            "icarus_run": "Icarus $urandom without a seed argument replays one fixed sequence"}


def stage_config(stage: Dict[str, Any]) -> Dict[str, Any]:
    cfg = {"stage": stage["id"], "kind": stage["kind"], "check": stage.get("check"),
           "args": stage.get("args") or {}, "adapter": T.ADAPTER_VERSION,
           "objectives": list(stage.get("objectives") or [])}
    if stage["kind"] == "cocotb_test":  # wall-clock times and paths; results.canonical.json is compared instead
        cfg["nondeterministic_outputs"] = ["results.xml"]
    if stage["kind"] in UNSEEDED and stage.get("seed") is None:
        cfg["directed"] = True
        cfg["seed_not_applicable"] = UNSEEDED[stage["kind"]]
    return cfg


def make_runner(spec: Dict[str, Any], repo: Path, run_root: Path, cdir: Path,
                probe: Callable[[str], Dict[str, Any]] = T.probe,
                isolation: Optional[Dict[str, Any]] = None) -> Callable:
    """A scheduler runner: ``run(task) -> (sealed record, work dir)``."""
    stages = {s["id"]: s for s in spec["stages"]}
    iso = sandboxed(ISOLATION if isolation is None else isolation)

    def run(task: Dict[str, Any]) -> Tuple[Dict[str, Any], Path]:
        stage = stages[task["test"]]
        kind = KINDS[stage["kind"]]
        work = Path(run_root) / task["execution_id"]
        if work.exists():
            raise StageError(f"work directory {work} already exists: execution ids must be unique")
        work.mkdir(parents=True)
        probes = {n: probe(n) for n in kind["tools"]}
        missing = [n for n, p in probes.items() if p.get("version") is None]
        if missing:
            return unavailable_record(task, stage, missing, probes), work
        problems = CFG.check_stage(stage, repo)
        if problems:
            return invalid_record(task, stage, problems, probes), work
        c = command_for(stage)
        for name, obj in (c.get("write") or {}).items():
            (work / name).write_text(json.dumps(obj, sort_keys=True), encoding="utf-8")
        for up_kind, files in (c.get("copy") or {}).items():
            ups = [r for r in stage.get("requires") or [] if stages[r]["kind"] == up_kind]
            if len(ups) != 1:
                raise StageError(f"stage {stage['id']} needs exactly one {up_kind} prerequisite")
            up_rec, up_work = _upstream(cdir, run_root, ups[0])
            for src_rel, dst_rel in files.items():
                _copy_verified(up_rec, up_work, src_rel, work / dst_rel)
                if (work / dst_rel).is_dir():  # record every copied file, so the stage can be reproduced
                    c["inputs"] = sorted({*[i for i in c["inputs"] if not i.startswith(dst_rel.rstrip("/") + "/")],
                                          *_files_under(work, dst_rel)})
        rec = M.new_record(activity=kind["activity"], test_id=task["test"], execution_id=task["execution_id"],
                           campaign_id=task["campaign_id"], seed=stage.get("seed"),
                           test_config=stage_config(stage), producer="ava-vcampaign")
        upstream = []
        for r in stage.get("requires") or []:
            try:
                u, _ = _upstream(cdir, run_root, r)
                upstream.append({"stage": r, "execution_id": u["execution_id"], "record_digest": u["record_digest"]})
            except StageError:
                pass
        rec["lineage"] = {"upstream": upstream}
        rec = M.run_and_record(rec, c["command"], work, inputs=c["inputs"], outputs=c["outputs"], repo=repo,
                               repo_sources=c["repo_sources"], tools=T.record_entries(probes),
                               timeout=float(stage.get("timeout_s") or 300), exit_semantics=kind["exit"],
                               isolation=iso)
        extra = [M.artifact(work, p, "output", required=False) for p in c.get("optional_outputs") or []
                 if (work / p).is_file()]
        have = {a.get("path") for a in rec.get("artifacts") or []}
        for d in c.get("output_dirs") or []:
            extra += [M.artifact(work, p, "output", required=False) for p in _files_under(work, d)
                      if p not in have and (work / p).is_file()]
        if extra:
            rec = dict(rec)
            rec["artifacts"] = [*rec["artifacts"], *extra]
            rec = M.seal(rec)
        return rec, work

    run.kind = "eda-local"  # type: ignore[attr-defined]
    run.external = False  # type: ignore[attr-defined]
    return run
