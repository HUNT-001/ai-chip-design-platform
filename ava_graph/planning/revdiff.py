"""What changed between two design revisions, read from the sources themselves.

    base = GitTree(repo, "a1b2c3"); target = GitTree(repo, "HEAD")      # or DirTree(path)
    d = diff(base, target, roots=["phase15/"])

For every file under ``roots``: added, removed, modified or unchanged (by
content hash).  For every module in a changed RTL file: added, removed,
modified, or unchanged (a whitespace or comment edit leaves the normalised
body hash equal, so the module is reported as cosmetic, not changed).

Each modified module gets change classes read from its changed lines, with a
confidence that says how the class was reached:

* ``high``   the class is structural (ports, parameters differ) or every changed
             line matches the class's pattern
* ``medium`` changed lines match more than one class; all are listed
* ``low``    no pattern matched the changed lines: ``unclassified``

A file the RTL reader cannot parse is reported in ``unparsed`` and its
modules' impact is ``unknown``.  Nothing is guessed from file names except the
non-RTL file categories, which are path rules listed in ``FILE_RULES``.
"""
from __future__ import annotations

import difflib
import fnmatch
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import rtl as R

SCHEMA = "ava-revdiff/1.0"

# path rules for non-RTL files, first match wins: (category, glob patterns)
FILE_RULES: List[Tuple[str, Tuple[str, ...]]] = [
    ("documentation_only", ("*.md", "*.txt", "*.rst", "*/docs/*", "docs/*", "*.png", "*.jpg")),
    ("verification_only", ("*/sim/*", "*/formal/*", "*/cocotb/*", "*/tb_*", "tb_*", "*_fv.sv", "*/tests/*",
                           "*catalog*.json")),
    ("build_configuration", ("*.core", "*.f", "Makefile", "*/Makefile", "*.mk", "*.tcl", "*.yml", "*.yaml",
                             "*.json", "*.sby", "*.cfg", "*.ini", "*.toml")),
]

# changed-line classes for RTL: (class, pattern, risk rank: higher is riskier)
LINE_CLASSES: List[Tuple[str, "re.Pattern[str]", int]] = [
    ("assertion_or_verification_only", re.compile(r"\b(assert|assume|cover|property|\$display|\$error)\b"), 0),
    ("reset_behavior", re.compile(r"\b\w*(rst|reset)\w*\b"), 4),
    ("state_machine", re.compile(r"\b(state|fsm|next_state)\w*\b|\benum\b"), 4),
    ("memory_or_storage", re.compile(r"\b\w*(mem|ram|regs?|rf|fifo|buf|wptr|rptr|ptr)\w*\s*(\[|<=)"), 3),
    ("handshake_interface", re.compile(r"\b\w*(valid|ready|full|empty|push|pop|ack|req)\w*\b"), 3),
    ("pipeline", re.compile(r"\b\w*(_q|_d|stage|pipe|ex_|wb_|id_)\w*\s*<="), 3),
    ("instance_parameter_override", re.compile(r"#\s*\(|^\s*\.[A-Z][A-Z0-9_]*\s*\("), 3),
    ("arithmetic_datapath", re.compile(r"[+*]|(?<![\[:\w])-(?!>)|<<|>>>?|\$signed|\$unsigned|(?<![<>=!])[<>](?![<>=])|"
                                       r"[<>]=(?=\s*[\w(])(?<!<=)|\^|(?<!&)&(?!&)|(?<!\|)\|(?!\|)"), 2),
]


class Tree:
    """A read-only view of one revision: list paths, read text."""
    label = ""

    def paths(self, roots: Sequence[str]) -> List[str]:
        raise NotImplementedError

    def read(self, path: str) -> Optional[str]:
        raise NotImplementedError


class GitTree(Tree):
    def __init__(self, repo: Path, rev: str):
        self.repo, self.rev = Path(repo), rev
        out = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", f"{rev}^{{commit}}"],
                             capture_output=True, text=True, check=False)
        if out.returncode != 0:
            raise ValueError(f"no commit {rev!r} in {repo}")
        self.commit = out.stdout.strip()
        self.label = f"git:{self.commit}"

    def paths(self, roots: Sequence[str]) -> List[str]:
        out = subprocess.run(["git", "-C", str(self.repo), "ls-tree", "-r", "--name-only", self.commit, "--",
                              *roots], capture_output=True, text=True, check=True)
        return sorted(p for p in out.stdout.splitlines() if p)

    def read(self, path: str) -> Optional[str]:
        out = subprocess.run(["git", "-C", str(self.repo), "show", f"{self.commit}:{path}"],
                             capture_output=True, check=False)
        return out.stdout.decode("utf-8", "replace") if out.returncode == 0 else None


class DirTree(Tree):
    def __init__(self, root: Path):
        self.root = Path(root)
        self.label = f"dir:{self.root}"
        self.commit = None

    def paths(self, roots: Sequence[str]) -> List[str]:
        out = []
        for r in roots or [""]:
            base = self.root / r
            if base.is_file():
                out.append(r)
                continue
            for p in base.rglob("*"):
                if p.is_file() and ".git" not in p.parts:
                    out.append(p.relative_to(self.root).as_posix())
        return sorted(set(out))

    def read(self, path: str) -> Optional[str]:
        p = self.root / path
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None


class MemTree(Tree):
    """An in-memory revision ({path: text}), for tests and fixtures."""
    def __init__(self, files: Dict[str, str], label: str = "mem"):
        self.files, self.label, self.commit = dict(files), label, None

    def paths(self, roots: Sequence[str]) -> List[str]:
        return sorted(p for p in self.files if not roots or any(p.startswith(r) for r in roots))

    def read(self, path: str) -> Optional[str]:
        return self.files.get(path)


def file_category(path: str) -> str:
    if R.is_rtl(path) and not any(fnmatch.fnmatch(path, g) for g in ("*/sim/*", "*/formal/*", "*/tb_*",
                                                                       "tb_*", "*_fv.sv", "*/cocotb/*")):
        return "rtl"
    for cat, globs in FILE_RULES:
        if any(fnmatch.fnmatch(path, g) for g in globs):
            return cat
    return "unclassified"


def classify_lines(lines: Iterable[str]) -> Dict[str, List[str]]:
    """class -> the changed lines that match it (a line can match several classes)."""
    out: Dict[str, List[str]] = {}
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        for cls, rx, _ in LINE_CLASSES:
            if rx.search(s):
                out.setdefault(cls, []).append(s)
    return out


def _module_text_lines(text: str, name: str) -> List[str]:
    span = R.module_lines(text, name)
    if not span:
        return []
    clean = R.strip(text).splitlines()
    return [ln for ln in clean[span[0] - 1:span[1]] if ln.strip()]


def module_change(name: str, old: Optional[Dict[str, Any]], new: Optional[Dict[str, Any]],
                  old_text: str, new_text: str) -> Dict[str, Any]:
    if old is None:
        return {"module": name, "status": "added", "classes": ["module_added"], "confidence": "high",
                "evidence": {}}
    if new is None:
        return {"module": name, "status": "removed", "classes": ["module_removed"], "confidence": "high",
                "evidence": {}}
    classes: List[str] = []
    evidence: Dict[str, Any] = {}
    if old["ports_sha"] != new["ports_sha"]:
        classes.append("interface_modification")
        a = {(p["dir"], p["range"], p["name"]) for p in old["ports"]}
        b = {(p["dir"], p["range"], p["name"]) for p in new["ports"]}
        evidence["ports_removed"] = sorted(map(list, a - b))
        evidence["ports_added"] = sorted(map(list, b - a))
    if old["params_sha"] != new["params_sha"]:
        classes.append("parameter_modification")
        a = {(p["name"], p["default"]) for p in old["params"] if p["kind"] == "parameter"}
        b = {(p["name"], p["default"]) for p in new["params"] if p["kind"] == "parameter"}
        evidence["params_before"] = sorted(map(list, a - b))
        evidence["params_after"] = sorted(map(list, b - a))
    if old["body_sha"] == new["body_sha"] and not classes:
        if old["header_sha"] == new["header_sha"]:
            return {"module": name, "status": "cosmetic", "classes": ["documentation_only"],
                    "confidence": "high", "evidence": {"note": "only whitespace or comments differ"}}
    ol, nl = _module_text_lines(old_text, name), _module_text_lines(new_text, name)
    changed = [ln[1:] for ln in difflib.unified_diff(ol, nl, lineterm="", n=0)
               if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
    evidence["changed_lines"] = changed[:40]
    evidence["changed_line_count"] = len(changed)
    by = classify_lines(changed)
    body_changed = old["body_sha"] != new["body_sha"]
    resets_out = [p["name"] for p in new["ports"] if p["dir"] == "output" and re.search(r"rst|reset", p["name"])]
    if body_changed and resets_out:
        # a module that drives a reset: any logic change is a reset-behaviour change (structural rule)
        by.setdefault("reset_behavior", []).append(f"[module drives reset output(s) {', '.join(resets_out)}]")
        evidence["reset_outputs"] = resets_out
    if body_changed:
        if by and set(by) == {"assertion_or_verification_only"}:
            classes.append("assertion_or_verification_only")
        else:
            by.pop("assertion_or_verification_only", None)
            rank = {c: r for c, _, r in LINE_CLASSES}
            # a line matching only the broad arithmetic class next to a more specific class is not counted
            ordered = sorted(by, key=lambda c: (-rank[c], c))
            classes += ordered
            evidence["lines_by_class"] = {c: by[c][:8] for c in ordered}
            if not ordered:
                classes.append("unclassified")
    matched = {ln.strip() for v in by.values() for ln in v}
    unmatched = [ln for ln in changed if ln.strip() and ln.strip() not in matched]
    if "unclassified" in classes:
        conf = "low"
    elif all(c in ("interface_modification", "parameter_modification") for c in classes):
        conf = "high"
    elif len([c for c in classes if c not in ("interface_modification", "parameter_modification")]) == 1 \
            and not unmatched:
        conf = "high"
    else:
        conf = "medium"
    evidence["unmatched_lines"] = unmatched[:10]
    return {"module": name, "status": "modified", "classes": classes or ["unclassified"],
            "confidence": conf, "evidence": evidence,
            "constructs_before": old["constructs"], "constructs_after": new["constructs"]}


def diff(base: Tree, target: Tree, roots: Sequence[str] = ()) -> Dict[str, Any]:
    bp, tp = set(base.paths(roots)), set(target.paths(roots))
    files: List[Dict[str, Any]] = []
    btext: Dict[str, str] = {}
    ttext: Dict[str, str] = {}
    for p in sorted(bp | tp):
        a = base.read(p) if p in bp else None
        b = target.read(p) if p in tp else None
        if a is not None:
            btext[p] = a
        if b is not None:
            ttext[p] = b
        status = ("added" if a is None else "removed" if b is None else
                  "unchanged" if a == b else "modified")
        if status != "unchanged":
            files.append({"path": p, "status": status, "category": file_category(p)})
    bidx = R.design_index({p: t for p, t in btext.items() if R.is_rtl(p)})
    tidx = R.design_index({p: t for p, t in ttext.items() if R.is_rtl(p)})
    modules: List[Dict[str, Any]] = []
    header_changes: List[Dict[str, Any]] = []
    unparsed = sorted(set(tidx["unparsed"]) | set(bidx["unparsed"]))
    for f in files:
        p = f["path"]
        if f["category"] != "rtl":
            continue
        if p.endswith(R.HEADER_SUFFIXES):
            users = sorted(set(tidx["include_users"].get(p, [])) | set(bidx["include_users"].get(p, [])))
            ma = set(R.parse_text(btext.get(p, ""), p)["macros"])
            mb = set(R.parse_text(ttext.get(p, ""), p)["macros"])
            header_changes.append({"path": p, "status": f["status"], "included_by": users,
                                   "macros_added": sorted(mb - ma), "macros_removed": sorted(ma - mb)})
            f["classes"] = ["header_or_macro_modification"]
            continue
        om = bidx["files"].get(p, {}).get("modules", {})
        nm = tidx["files"].get(p, {}).get("modules", {})
        classes = set()
        for name in sorted(set(om) | set(nm)):
            mc = module_change(name, om.get(name), nm.get(name), btext.get(p, ""), ttext.get(p, ""))
            mc["file"] = p
            if mc["status"] != "unchanged":
                modules.append(mc)
                classes |= set(mc["classes"])
        f["classes"] = sorted(classes) or ["documentation_only"]
    non_rtl = [f for f in files if f["category"] != "rtl"]
    for f in non_rtl:
        f["classes"] = [f["category"] if f["category"] != "unclassified" else "unclassified"]
    return {"schema": SCHEMA, "base": base.label, "target": target.label,
            "base_commit": getattr(base, "commit", None), "target_commit": getattr(target, "commit", None),
            "roots": list(roots), "files": files, "modules": modules, "headers": header_changes,
            "unparsed": unparsed, "base_index": _slim(bidx), "target_index": _slim(tidx),
            "summary": {"files_changed": len(files), "rtl_files": sum(f["category"] == "rtl" for f in files),
                        "modules_changed": sum(m["status"] != "cosmetic" for m in modules),
                        "cosmetic_only": [m["module"] for m in modules if m["status"] == "cosmetic"],
                        "classes": sorted({c for m in modules for c in m["classes"]} |
                                          {c for f in non_rtl for c in f["classes"]} |
                                          ({"header_or_macro_modification"} if header_changes else set()))}}


def _slim(idx: Dict[str, Any]) -> Dict[str, Any]:
    return {"instances": {m: info["instances"] for s in idx["files"].values() for m, info in s["modules"].items()},
            "module_file": idx["module_file"], "depends": idx["depends"], "external": idx["external"],
            "include_users": idx["include_users"], "ambiguous": idx["ambiguous"], "unparsed": idx["unparsed"],
            "constructs": {m: info["constructs"] for s in idx["files"].values() for m, info in s["modules"].items()}}
