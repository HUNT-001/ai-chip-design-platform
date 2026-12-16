"""AVA outputs -> execution records (and legacy migration).

Two producers exist in the repository today:

* an AVA orchestrator run directory (``ava_patched.py``): ``ava_results_*.json``,
  ``run_manifest.json`` (schema 2.1.0), commit logs, ``confidence_report.json``
* the offline Ibex replay (``validation/ibex/replay_evidence.py``):
  ``evidence.json``, kind ``ava-ibex-evidence-replay``

Both are read as they are; nothing in AVA's own files is changed.  The record
keeps a ``lineage.migrated_from`` entry with the hash of every file it was
built from, and ``capture_notes`` list what the old format cannot supply.
The outcome comes from the producer's own verdict (``observed_by:
tool_report``), never from a label; disagreeing signals inside the same run
become ``execution.observations`` so validation reports them as
CONTRADICTORY instead of silently picking one.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import manifest as m

AVA_STATUS_EXIT = {"completed": 0, "failed": 1, "incomplete": 3}
RECORD_NAME = "execution_record.json"


def _load_json(path: Path) -> Optional[Dict[str, Any]]:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return obj if isinstance(obj, dict) else None


def _safe_id(text: Any) -> Optional[str]:
    if isinstance(text, str) and m.EXEC_ID.match(text):
        return text
    return None


def _latest_results(run_dir: Path) -> Optional[Path]:
    found = sorted(run_dir.glob("ava_results_*.json"), key=lambda p: (p.stat().st_mtime, p.name))
    return found[-1] if found else None


def _migrated(path: Path, kind: str) -> Dict[str, Any]:
    return {"kind": kind, "file": path.name,
            "sha256": m.sha256_file(path) if path.is_file() else None}


def _copy_in(src: Path, run_dir: Path, sub: str) -> Optional[str]:
    """Copy an input that lives outside the run directory into it, so the
    record can hash it relative to one root.  Returns the relative path."""
    if not src.is_file():
        return None
    try:
        return src.resolve().relative_to(run_dir.resolve()).as_posix()
    except ValueError:
        pass
    # content-prefixed name: two sources called core.sv cannot collide
    digest = m.sha256_file(src)
    rel = f"inputs/{sub}/{digest[:12]}_{re.sub(r'[^A-Za-z0-9._-]', '_', src.name)}"
    dst = m.resolve_inside(run_dir, rel)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists() or m.sha256_file(dst) != digest:
        shutil.copyfile(src, dst)
    return rel


def record_from_ava_run(run_dir: Path, repo: Optional[Path] = None,
                        results: Optional[Dict[str, Any]] = None,
                        tools: Optional[List[Dict[str, Any]]] = None,
                        rtl_sources: Optional[List[str]] = None,
                        elf_path: Optional[str] = None,
                        copy_inputs: bool = True) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Build a sealed ``simulation`` record for one AVA run directory.

    ``results`` is the orchestrator's final dict when called in-process;
    otherwise the newest ``ava_results_*.json`` is read.  ``tools`` are tool
    entries measured by the caller; AVA v4 itself does not record simulator
    versions, so without them the record is honestly INCOMPLETE.
    Returns ``(record, migration_report)``.
    """
    run_dir = Path(run_dir)
    notes: List[Dict[str, str]] = []
    migrated: List[Dict[str, Any]] = []
    res_path = _latest_results(run_dir)
    if results is None and res_path is not None:
        results = _load_json(res_path)
    results = results or {}
    if res_path is not None:
        migrated.append(_migrated(res_path, "ava-results"))
    manifest = _load_json(run_dir / "run_manifest.json") or {}
    if manifest:
        migrated.append(_migrated(run_dir / "run_manifest.json",
                                  f"ava-run-manifest/{manifest.get('schema_version')}"))
    meta = results.get("metadata") or {}
    smap = results.get("semantic_map") or {}
    dut = smap.get("dut_module") or manifest.get("dut_module") or "unknown"
    config = {"isa": meta.get("isa") or manifest.get("isa"),
              "microarch": meta.get("microarch"),
              "extended_agents": meta.get("extended_agents"),
              "model_used": meta.get("model_used")}
    seed = meta.get("seed")
    rec = m.new_record(activity="simulation", test_id=f"ava:{dut}",
                       execution_id=_safe_id(results.get("run_id") or manifest.get("run_id")),
                       campaign_id=manifest.get("campaign_id"),
                       test_config={k: v for k, v in config.items() if v is not None},
                       seed=seed if isinstance(seed, int) and not isinstance(seed, bool) else None,
                       producer="ava")
    rec["source"] = m.git_identity(repo)

    ava_tool = {"name": "ava", "version": meta.get("version")}
    if not meta.get("version"):
        ava_tool["unavailable"] = "results metadata has no version"
    rec["tools"] = [ava_tool]
    if tools:
        rec["tools"] += tools
    else:
        rec["tools"].append({"name": "rtl_simulator", "version": None,
                             "unavailable": "AVA results do not record the simulator or its version"})
        notes.append({"field": "tools", "reason": "simulator and ISS versions not recorded by AVA"})

    arts: List[Dict[str, Any]] = []
    if res_path is not None:
        arts.append(m.artifact(run_dir, res_path.name, "output", kind="ava-results"))
    else:
        notes.append({"field": "artifacts", "reason": "no ava_results_*.json in the run directory"})
    for name, kind, req in (("run_manifest.json", "run-manifest", False),
                            ("rtl_commit.jsonl", "commit-log", True),
                            ("iss_commit.jsonl", "commit-log", True),
                            ("confidence_report.json", "confidence-report", False),
                            ("bug_report.json", "bug-report", False)):
        if (run_dir / name).exists() or req:
            arts.append(m.artifact(run_dir, name, "output", required=req, kind=kind))
    srcs = rtl_sources if rtl_sources is not None else (manifest.get("rtl_sources") or [])
    for s in srcs:
        rel = _copy_in(Path(s), run_dir, "rtl") if copy_inputs else None
        if rel:
            arts.append(m.artifact(run_dir, rel, "source", kind="rtl"))
        else:
            notes.append({"field": "rtl_sources", "reason": f"{Path(str(s)).name} not readable"})
    elf = elf_path or (results.get("testbench_suite") or {}).get("elf_path") or str(run_dir / "test.elf")
    rel = _copy_in(Path(elf), run_dir, "program") if copy_inputs else None
    if rel:
        arts.append(m.artifact(run_dir, rel, "input", kind="elf"))
    else:
        notes.append({"field": "inputs", "reason": "test program (ELF) not found"})
    rec["artifacts"] = arts

    status = results.get("status")
    exit_status = AVA_STATUS_EXIT.get(status)
    observations: List[Dict[str, Any]] = []
    bugs = (results.get("initial_results") or {}).get("bugs") or []
    if status is not None:
        observations.append({"source": "ava-results.status", "result":
                             m.outcome_for(exit_status, "ava") if exit_status is not None else None})
    if bugs:
        observations.append({"source": "ava-results.bugs", "result": "fail",
                             "detail": f"{len(bugs)} mismatch(es) recorded"})
    conf = _load_json(run_dir / "confidence_report.json") or {}
    if conf.get("verdict") in AVA_STATUS_EXIT:
        observations.append({"source": "confidence_report.verdict",
                             "result": m.outcome_for(AVA_STATUS_EXIT[conf["verdict"]], "ava")})
    rec["execution"] = {
        "command": None,
        "started_at": None, "ended_at": None,
        "exit_status": exit_status, "exit_semantics": "ava",
        "outcome": m.outcome_for(exit_status, "ava"),
        "observed_by": "tool_report" if exit_status is not None else None,
        "observations": [o for o in observations if o.get("result")],
    }
    started = manifest.get("started_at") or manifest.get("created_at")
    if isinstance(started, str) and re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z$", started):
        rec["execution"]["started_at"] = started
    ts = meta.get("timestamp")
    if isinstance(ts, str) and ts.endswith("+00:00"):
        rec["execution"]["ended_at"] = ts.replace("+00:00", "Z")
    if status is None:
        notes.append({"field": "execution.exit_status", "reason": "no status in AVA results"})
    elif exit_status is None:
        notes.append({"field": "execution.exit_status", "reason": f"unknown AVA status {status!r}"})
    notes.append({"field": "execution.command",
                  "reason": "AVA does not record its command line; the run cannot be re-run from the record"})
    if (conf.get("band") or "").upper() == "VERIFIED":
        notes.append({"field": "confidence_report.band",
                      "reason": "the confidence band is advisory and is not trust evidence"})
    rec["capture_notes"] = notes
    rec["lineage"] = {"migrated_from": migrated}
    rec = m.seal(rec)
    report = {"execution_id": rec["execution_id"], "migrated_from": migrated,
              "gaps": notes, "status": status}
    return rec, report


def write_record_for_run(run_dir: Path, **kw) -> Path:
    """In-process hook: write ``execution_record.json`` into the run directory."""
    rec, _ = record_from_ava_run(run_dir, **kw)
    out = Path(run_dir) / RECORD_NAME
    out.write_bytes(m.dumps(rec))
    return out


def record_from_replay(evidence_json: Path, repo: Path,
                       fixtures_rel: str = "validation/ibex/fixtures") -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Build a sealed ``replay`` record from a replay ``evidence.json``.

    Fixture hashes are taken from what the replay itself measured
    (``on_disk``); a fixture whose measured hash differs from PROVENANCE.md
    becomes a contradiction.  The evidence file is the run-base output; the
    fixtures and the replay script are repository-base inputs.
    """
    evidence_json = Path(evidence_json)
    doc = _load_json(evidence_json) or {}
    if doc.get("kind") != "ava-ibex-evidence-replay":
        raise m.RecordError(f"{evidence_json.name}: not a replay evidence file")
    run_dir = evidence_json.parent
    rec = m.new_record(activity="replay", test_id="ibex-evidence-replay",
                       test_config={"programs": doc.get("programs"),
                                    "simulators_run": doc.get("simulators_run")},
                       producer="ava-replay")
    rec["source"] = m.git_identity(repo)
    rec["tools"] = [m.python_tool()]
    arts = [m.artifact(run_dir, evidence_json.name, "output", kind="replay-evidence")]
    observations = []
    for name, f in sorted((doc.get("fixtures") or {}).items()):
        rel = f"{fixtures_rel}/{name}"
        a = m.artifact(Path(repo), rel, "input", kind="fixture", base_name="repo")
        if f.get("on_disk") and a.get("sha256") and a["sha256"] != f["on_disk"]:
            observations.append({"source": f"fixture:{name}", "result": "error",
                                 "detail": "file changed since the replay measured it"})
        if f.get("match") is False:
            observations.append({"source": f"provenance:{name}", "result": "incomplete",
                                 "detail": "replay found it differs from PROVENANCE.md"})
        arts.append(a)
    for rel in ("validation/ibex/replay_evidence.py", "validation/ibex/PROVENANCE.md"):
        arts.append(m.artifact(Path(repo), rel, "source", base_name="repo"))
    rec["artifacts"] = arts
    exit_status = doc.get("exit") if isinstance(doc.get("exit"), int) else None
    summary = doc.get("summary") or {}
    if exit_status == 0 and (summary.get("missed") or summary.get("errors")):
        observations.append({"source": "replay.summary", "result": "fail",
                             "detail": "summary lists missed or errored rows"})
    rec["execution"] = {"command": ["{python}", "{repo}/validation/ibex/replay_evidence.py", "-o", "."],
                        "started_at": None, "ended_at": None,
                        "exit_status": exit_status, "exit_semantics": "ava",
                        "outcome": m.outcome_for(exit_status, "ava"),
                        "observed_by": "tool_report" if exit_status is not None else None,
                        "observations": observations}
    notes = [{"field": "execution.started_at", "reason": "evidence.json carries no timestamps by design"},
             {"field": "tools", "reason": "the python version is the importer's, not necessarily the replay's"}]
    if doc.get("simulators_run") is False:
        notes.append({"field": "scope", "reason": "offline replay of recorded logs; no simulator ran"})
    rec["capture_notes"] = notes
    rec["lineage"] = {"migrated_from": [_migrated(evidence_json, "ava-ibex-evidence-replay")]}
    rec = m.seal(rec)
    return rec, {"execution_id": rec["execution_id"], "gaps": notes,
                 "migrated_from": rec["lineage"]["migrated_from"]}


def migrate(path: Path, repo: Optional[Path] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Dispatch on what ``path`` is: a run directory or a replay evidence file."""
    path = Path(path)
    if path.is_dir():
        return record_from_ava_run(path, repo=repo)
    doc = _load_json(path) or {}
    if doc.get("kind") == "ava-ibex-evidence-replay":
        if repo is None:
            raise m.RecordError("a replay record needs --repo for its fixtures")
        return record_from_replay(path, repo)
    raise m.RecordError(f"{path}: not an AVA run directory or replay evidence file")
