"""FuseSoC/Edalize as a project configuration provider.

FuseSoC resolves a core description (CAPI2 ``.core``: file sets, targets,
parameters, dependencies) into an Edalize EDAM file.  AVA uses that resolution
and nothing else: the build and the run still go through AVA's own Verilator or
Icarus stages, so its lifecycle, timeouts, records and VOE checks apply.  We do
not let Edalize's generated Makefile run the tool, because then AVA would only
see one ``make`` exit status.

``resolve`` runs ``fusesoc run --setup`` (no build) as a recorded execution:
the record keeps the FuseSoC version, the command and the EDAM file's hash.
``stage_args`` maps the EDAM back to repository files: FuseSoC exports copies
under ``src/<core>/``; each copy must hash the same as the repository file it
came from, or the mapping is refused.  The resolved configuration therefore
names files whose bytes the campaign records again when it builds them.

Supported EDAM parts: ``toplevel``; ``files`` of type systemVerilogSource and
verilogSource; ``vlogdefine`` parameters with integer defaults (the AVA stages
pass ``-D``).  Anything else in the
EDAM (include files, VPI, hooks, other file types, vlogparam and non-integer
parameters) is
reported in ``unsupported`` and makes ``stage_args`` refuse, rather than build
something other than what the core describes.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from ava_evidence import manifest as M

ADAPTER = "ava-eda-fusesoc/1"
SOURCE_TYPES = ("systemVerilogSource", "verilogSource")


class FuseSocError(ValueError):
    pass


def probe() -> Dict[str, Any]:
    if shutil.which("fusesoc") is None:
        return {"name": "fusesoc", "version": None, "unavailable": "not on PATH"}
    t = M.tool_version("fusesoc", ("--version",))
    t["version_args"] = ["--version"]
    return t


def _edam_name(vlnv: str) -> str:
    return vlnv.replace(":", "_")


def resolve(repo: Path, core_root: str, vlnv: str, target: str, tool: str, work: Path,
            timeout: float = 120.0) -> Tuple[Dict[str, Any], Optional[Path]]:
    """Run ``fusesoc run --setup`` and record it.  Returns ``(sealed record, EDAM path or None)``."""
    work = Path(work)
    if work.exists() and any(work.iterdir()):
        raise FuseSocError(f"work directory {work} is not empty")
    work.mkdir(parents=True, exist_ok=True)
    p = probe()
    rec = M.new_record(activity="report", test_id=f"fusesoc-resolve:{vlnv}:{target}:{tool}",
                       test_config={"adapter": ADAPTER, "core_root": core_root, "vlnv": vlnv,
                                    "target": target, "tool": tool}, producer="ava-eda")
    if p.get("version") is None:
        rec["tools"] = [M.python_tool(), {"name": "fusesoc", "version": None}]
        rec["execution"] = {"command": None, "started_at": M.utc_now(), "ended_at": M.utc_now(),
                            "duration_s": 0.0, "exit_status": None, "exit_semantics": "posix",
                            "outcome": "error", "observed_by": "engine_error",
                            "error": "tool unavailable: fusesoc"}
        return M.seal(rec), None
    edam_rel = f"build/{_edam_name(vlnv)}/{target}-{tool}/{_edam_name(vlnv)}.eda.yml"
    cmd = ["fusesoc", "--cores-root", f"{M.REPO_PREFIX}{core_root}", "run", "--setup", "--target", target,
           "--tool", tool, "--build-root", "build", vlnv]
    rec = M.run_and_record(rec, cmd, work, outputs=[edam_rel], repo=Path(repo),
                           tools=[{"name": "fusesoc", "version": p["version"], "version_args": ["--version"]}],
                           timeout=timeout, isolation={"cpu_s": 120, "memory_mb": 2048, "file_mb": 64,
                                                       "env_allow": ["HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME",
                                                                     "XDG_DATA_HOME"]})
    edam = work / edam_rel
    ok = (rec.get("execution") or {}).get("outcome") == "pass" and edam.is_file()
    return rec, (edam if ok else None)


def load_edam(path: Path) -> Dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        d = yaml.safe_load(f)
    if not isinstance(d, dict) or "files" not in d or "toplevel" not in d:
        raise FuseSocError("not an EDAM file: needs files and toplevel")
    return d


def stage_args(edam: Dict[str, Any], edam_dir: Path, repo: Path) -> Dict[str, Any]:
    """``{"top", "sources", "defines", "unsupported", "map"}`` for a verilator/icarus build stage.

    Raises FuseSocError if any file cannot be mapped to the same bytes in ``repo``
    or the EDAM uses something the AVA stages cannot pass on."""
    repo_r = Path(repo).resolve()
    edam_dir = Path(edam_dir)
    unsupported: List[str] = []
    sources: List[str] = []
    mapping: List[Dict[str, str]] = []
    cores = edam.get("cores") or {}
    for f in edam.get("files") or []:
        name, ftype, core = f.get("name"), f.get("file_type"), f.get("core")
        if ftype not in SOURCE_TYPES or f.get("is_include_file"):
            unsupported.append(f"file {name} of type {ftype}{' (include)' if f.get('is_include_file') else ''}")
            continue
        exported = (edam_dir / name).resolve()
        prefix = f"src/{_edam_name(core or '')}/"
        if not str(name).startswith(prefix):
            unsupported.append(f"file {name} is not under {prefix}")
            continue
        core_file = (cores.get(core) or {}).get("core_file")
        if not core_file:
            unsupported.append(f"file {name}: core {core} has no core_file")
            continue
        core_dir = (edam_dir / core_file).resolve().parent
        target = (core_dir / name[len(prefix):]).resolve()
        if os.path.commonpath([str(repo_r), str(target)]) != str(repo_r):
            raise FuseSocError(f"{name} maps to {target}, outside the repository")
        if not target.is_file() or not exported.is_file():
            raise FuseSocError(f"{name}: the exported copy or its repository file is missing")
        if M.sha256_file(target) != M.sha256_file(exported):
            raise FuseSocError(f"{name}: the exported copy differs from {target.relative_to(repo_r)}")
        rel = target.relative_to(repo_r).as_posix()
        sources.append(rel)
        mapping.append({"edam": name, "repo": rel, "sha256": M.sha256_file(target)})
    defines: Dict[str, int] = {}
    for pname, p in (edam.get("parameters") or {}).items():
        if p.get("paramtype") != "vlogdefine":  # a vlogparam is a module parameter (-G), not a define
            unsupported.append(f"parameter {pname} of type {p.get('paramtype')}")
            continue
        v = p.get("default")
        if isinstance(v, bool) or not isinstance(v, int):
            unsupported.append(f"parameter {pname} has a non-integer default {v!r}")
            continue
        defines[pname] = v
    for k in ("vpi", "hooks"):
        if edam.get(k):
            unsupported.append(f"EDAM {k} is not passed on")
    if unsupported:
        raise FuseSocError("the EDAM uses what AVA's stages cannot pass on: " + "; ".join(unsupported))
    return {"top": edam["toplevel"], "sources": sources, "defines": defines, "map": mapping}
