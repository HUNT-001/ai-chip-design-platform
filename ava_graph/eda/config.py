"""Checks on a stage's arguments, before anything runs.

Commands are argument lists (no shell), so the risk is not shell injection but
option injection and path escape: a top-module name of ``-o/tmp/x`` is a valid
argv element that a tool reads as an option.  So:

* names that reach a tool's command line (top module, test module, define and
  plusarg keys) must be identifiers
* plusarg values must be plain tokens
* repository paths must be relative, normalised, inside the repository and not
  start with ``-``

``check_args`` needs no checkout (the spec check calls it).  ``check_stage``
adds what needs one: every source must exist as a regular file inside the
repository, after resolving symlinks.  A stage that fails it is recorded as
not run (``stages.invalid_record``), never executed.
"""
from __future__ import annotations

import os
import re
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional

IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]{0,127}$")
TOKEN = re.compile(r"^[A-Za-z0-9_.:+-]{0,128}$")

NAME_ARGS = ("top", "test_module")
PATH_LIST_ARGS = ("sources",)
PATH_ARGS = ("test_dir",)


def _path_problem(p: Any) -> Optional[str]:
    if not isinstance(p, str) or not p or "\x00" in p or "\\" in p:
        return "must be a non-empty POSIX string"
    pp = PurePosixPath(p)
    if pp.is_absolute() or re.match(r"^[A-Za-z]:", p):
        return "must be relative to the repository"
    if ".." in pp.parts or pp.as_posix() != p or p.startswith("./"):
        return "must be normalised and stay inside the repository"
    if p.startswith("-") or any(part.startswith("-") for part in pp.parts):
        return "must not start with '-' (read as an option)"
    return None


def check_args(kind: str, args: Dict[str, Any], where: str = "args") -> List[str]:
    """Problems with ``args`` that need no checkout."""
    errs: List[str] = []
    if not isinstance(args, dict):
        return [f"{where}: must be an object"]
    for k in NAME_ARGS:
        if k in args and not IDENT.match(str(args[k])):
            errs.append(f"{where}.{k} {args[k]!r} is not an identifier")
    for k in PATH_ARGS:
        if k in args:
            why = _path_problem(args[k])
            if why:
                errs.append(f"{where}.{k} {args[k]!r} {why}")
    for k in PATH_LIST_ARGS:
        if k in args:
            if not isinstance(args[k], list):
                errs.append(f"{where}.{k} must be a list")
                continue
            for p in args[k]:
                why = _path_problem(p)
                if why:
                    errs.append(f"{where}.{k} entry {p!r} {why}")
    if "coverage" in args and not isinstance(args["coverage"], bool):
        errs.append(f"{where}.coverage must be true or false")
    for k in ("defines", "params", "plusargs"):
        v = args.get(k)
        if v is None:
            continue
        if not isinstance(v, dict):
            errs.append(f"{where}.{k} must be an object")
            continue
        for name, val in v.items():
            if not IDENT.match(str(name)):
                errs.append(f"{where}.{k} key {name!r} is not an identifier")
            if k in ("defines", "params") and (isinstance(val, bool) or not isinstance(val, int)):
                errs.append(f"{where}.{k}.{name} must be an integer")
            if k == "plusargs" and not (isinstance(val, int) and not isinstance(val, bool)) \
                    and not (isinstance(val, str) and TOKEN.match(val)):
                errs.append(f"{where}.{k}.{name} must be an integer or a plain token")
    return errs


def check_stage(stage: Dict[str, Any], repo: Path) -> List[str]:
    """``check_args`` plus: every repository path exists inside ``repo`` as a regular file."""
    args = stage.get("args") or {}
    errs = check_args(stage.get("kind", "?"), args)
    if errs:
        return errs
    base = Path(repo).resolve()
    for p in list(args.get("sources") or []):
        target = (base / p).resolve()
        if os.path.commonpath([str(base), str(target)]) != str(base):
            errs.append(f"source {p} resolves outside the repository")
        elif not target.is_file():
            errs.append(f"missing source: {p}")
    if "test_dir" in args and "test_module" in args:
        t = (base / args["test_dir"] / f"{args['test_module']}.py").resolve()
        if os.path.commonpath([str(base), str(t)]) != str(base) or not t.is_file():
            errs.append(f"missing source: {args['test_dir']}/{args['test_module']}.py")
    return errs
