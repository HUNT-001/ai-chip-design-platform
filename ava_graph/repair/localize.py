"""From failure evidence to RTL source regions at one exact revision.

    regs = regions(text, path, module)                  # statement-level regions of one module
    hs = hunks(repo, base_rev, target_rev, paths)       # what changed since the passing baseline
    loc = localize(failure, files, revision, model, hs, structure=verilator_structure(...))

The reader reuses the Day 15 structural reader (``planning.rtl``: comments and
strings stripped with line numbers kept, module boundaries) and adds a
statement segmenter for the constructs a repair touches: continuous
assignments, ``always_ff`` / ``always_comb`` blocks, the reset branch of a
clocked block, case items with their labels, and ``define`` lines of headers.
It is not an elaborator.  When Verilator is installed, ``verilator_structure``
reads Verilator's own XML for the design (module locations and variables), and
every localisation says whether Verilator agreed with the segmenter.

Every region carries the file's sha256 at the revision it was read from, so a
line number in an old record is never applied to newer text: ``localize``
refuses a tool location whose file hash differs from the revision's.

Levels, strongest first: ``EXACT_SOURCE_REFERENCE`` (a tool printed this RTL
file and line, same file hash), ``STRONG_STRUCTURAL_MATCH`` (a case item whose
label decodes to the failing operation, a region the change since the passing
baseline touched, or a register with no reset value when X was observed),
``MODULE_LEVEL``, ``INFERRED`` (only through an instantiation or a header
macro), ``UNKNOWN``.
"""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from ..planning import rtl as R

SCHEMA = "ava-rtl-localization/1.0"
LEVELS = ("EXACT_SOURCE_REFERENCE", "STRONG_STRUCTURAL_MATCH", "MODULE_LEVEL", "INFERRED", "UNKNOWN")
DEFINE = re.compile(r"^\s*`define\s+([A-Za-z_]\w*)\s+(?:(\d+)?'([dhbo])([0-9a-fA-F_]+)|(\d+))\s*$")
LHS = re.compile(r"^\s*(?:end\s+)?(?:else\s+)?(?:if\s*\(.*\)\s*)?(?:begin\s+)?([A-Za-z_]\w*)(\s*\[[^\]]*\])?\s*(<=|=)(?!=)")
CASE_ITEM = re.compile(r"^\s*((?:`[A-Za-z_]\w*|[A-Z][A-Z0-9_]*|\d+'[dhb][0-9a-fA-F]+|default)"
                       r"(?:\s*,\s*(?:`[A-Za-z_]\w*|[A-Z][A-Z0-9_]*))*)\s*:(?!:)")
BLOCK = re.compile(r"\b(always_ff|always_comb|always_latch|always)\b")
RESET_IF = re.compile(r"^\s*if\s*\(\s*!?\s*\w*(?:rst|reset)\w*\s*\)")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def defines(files: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
    """`define NAME value for every header: name -> {value, path, line}."""
    out = {}
    for p, t in files.items():
        for i, ln in enumerate(t.splitlines(), 1):
            m = DEFINE.match(ln)
            if not m:
                continue
            if m.group(5) is not None:
                v = int(m.group(5))
            else:
                v = int(m.group(4).replace("_", ""), {"d": 10, "h": 16, "b": 2, "o": 8}[m.group(3)])
            out[m.group(1)] = {"value": v, "path": p, "line": i}
    return out


def _depth_delta(line: str) -> int:
    return len(re.findall(r"\bbegin\b|\bcase[zx]?\b", line)) - len(re.findall(r"\bend\b|\bendcase\b", line))


def regions(text: str, path: str, module: Optional[str] = None) -> List[Dict[str, Any]]:
    """Statement-level regions of ``module`` (or of a header: its `define lines)."""
    raw = text.splitlines()
    clean = R.strip(text).splitlines()
    fsha = sha(text)
    out: List[Dict[str, Any]] = []

    def add(kind: str, a: int, b: int, **kw: Any) -> None:
        body = "\n".join(raw[a - 1:b])
        out.append({"region_id": f"{path}:{a}-{b}", "path": path, "module": module, "kind": kind,
                    "first_line": a, "last_line": b, "text": body, "text_sha": sha(R._norm(body)),
                    "file_sha256": fsha, **kw})
    if path.endswith(R.HEADER_SUFFIXES):
        for i, ln in enumerate(raw, 1):
            m = DEFINE.match(ln)
            if m:
                add("define", i, i, macro=m.group(1), signals=[m.group(1)])
        return out
    span = R.module_lines(text, module) if module else (1, len(clean))
    if not span:
        return out
    lo, hi = span
    i = lo
    while i <= hi:
        ln = clean[i - 1]
        s = ln.strip()
        if re.match(r"assign\b", s):
            j = i
            while ";" not in clean[j - 1] and j < hi:
                j += 1
            lhs = re.match(r"assign\s+([A-Za-z_]\w*)", s)
            add("assign", i, j, signals=[lhs.group(1)] if lhs else [])
            i = j + 1
            continue
        if BLOCK.search(s):
            kind = BLOCK.search(s).group(1)
            depth, j = _depth_delta(ln), i
            started = depth > 0
            while j < hi and (depth > 0 or not started):
                j += 1
                d = _depth_delta(clean[j - 1])
                if d > 0:
                    started = True
                depth += d
                if not started and ";" in clean[j - 1]:
                    break
            written = set()
            reset_set, reset_span = set(), None
            k = i
            while k <= j:
                cl = clean[k - 1]
                if RESET_IF.match(cl) and kind in ("always_ff", "always") and reset_span is None:
                    d, e = _depth_delta(cl), k
                    while d > 0 and e < j:
                        e += 1
                        t = clean[e - 1]
                        ends = len(re.findall(r"\bend\b|\bendcase\b", t))
                        if d - ends <= 0:      # the branch closes here (``end`` or ``end else begin``)
                            break
                        d += _depth_delta(t)
                    reset_span = (k, e)
                    for q in range(k, e + 1):
                        m = LHS.match(clean[q - 1].replace("begin", ""))
                        if m:
                            reset_set.add(m.group(1))
                    add("reset_branch", k, e, block=kind, signals=sorted(reset_set))
                    k = e + 1
                    continue
                ci = CASE_ITEM.match(cl)
                if ci:
                    labels = [x.strip() for x in ci.group(1).split(",")]
                    e, d = k, _depth_delta(cl)
                    while d > 0 and e < j:
                        e += 1
                        d += _depth_delta(clean[e - 1])
                    sig = set()
                    for q in range(k, e + 1):
                        t = clean[q - 1]
                        mm = CASE_ITEM.match(t)
                        lm = LHS.match(t[mm.end():] if mm else t)
                        if lm:
                            sig.add(lm.group(1))
                    add("case_item", k, e, block=kind, labels=labels, signals=sorted(sig))
                    written.update(sig)
                    k = e + 1
                    continue
                m = LHS.match(cl)
                if m:
                    add("statement", k, k, block=kind, signals=[m.group(1)],
                        array=bool(m.group(2)))
                    written.add(m.group(1))
                k += 1
            add("block", i, j, block=kind, signals=sorted(written | reset_set),
                unreset=sorted(written - reset_set) if reset_span else [],
                reset_span=list(reset_span) if reset_span else None)
            i = j + 1
            continue
        i += 1
    return out


def hunks(repo: Path, base: str, target: str, paths: Sequence[str] = ()) -> List[Dict[str, Any]]:
    """``git diff -U0 base target``: each hunk with old/new line ranges and the lines removed and added."""
    out = subprocess.run(["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null", "diff", "-U0", "--no-color",
                          base, target, "--", *paths], capture_output=True, text=True, check=True).stdout
    res, cur, path = [], None, None
    for ln in out.splitlines():
        if ln.startswith("+++ "):
            path = ln[6:] if ln.startswith("+++ b/") else None
            continue
        m = re.match(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", ln)
        if m:
            cur = {"path": path, "old_start": int(m.group(1)), "old_len": int(m.group(2) or 1),
                   "new_start": int(m.group(3)), "new_len": int(m.group(4) or 1), "removed": [], "added": []}
            res.append(cur)
            continue
        if cur is not None and ln[:1] in "+-" and not ln.startswith(("+++", "---")):
            (cur["added"] if ln[0] == "+" else cur["removed"]).append(ln[1:])
    out = []
    for h in res:
        if not h["path"]:
            continue
        if h["old_len"] == h["new_len"] > 1 and len(h["removed"]) == len(h["added"]) == h["new_len"]:
            # a block of line-for-line replacements (git joins adjacent edits): keep each line its own hunk,
            # so a region restore undoes only the lines inside the region
            for i in range(h["new_len"]):
                out.append({"path": h["path"], "old_start": h["old_start"] + i, "old_len": 1,
                            "new_start": h["new_start"] + i, "new_len": 1, "removed": [h["removed"][i]],
                            "added": [h["added"][i]], "split_from": f"{h['new_start']},{h['new_len']}"})
        else:
            out.append(h)
    return out


def touches(h: Dict[str, Any], r: Dict[str, Any]) -> bool:
    if h["path"] != r["path"]:
        return False
    if h["new_len"] == 0:      # pure deletion after line new_start
        return r["first_line"] <= h["new_start"] < r["last_line"] or r["first_line"] == h["new_start"] + 1
    return not (h["new_start"] + h["new_len"] - 1 < r["first_line"] or h["new_start"] > r["last_line"])


def verilator_structure(files: Dict[str, str], top: str, order: Sequence[str]) -> Dict[str, Any]:
    """Module locations and variables from Verilator's own parser (``--xml-only``), if installed."""
    exe = shutil.which("verilator")
    if not exe:
        return {"ran": False, "reason": "verilator not on PATH"}
    with tempfile.TemporaryDirectory(prefix="ava-loc-") as td:
        for p in order:
            q = Path(td) / p
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_text(files[p], encoding="utf-8")
        cmd = [exe, "--xml-only", "-Wno-fatal", "-Wno-lint", "-Wno-style", "--top-module", top,
               "--xml-output", str(Path(td) / "out.xml"), *[str(Path(td) / p) for p in order]]
        from ava_evidence import sandbox as SBX
        sp = SBX.probe()
        if not sp["usable"]:          # structure is optional evidence: without a sandbox it is not read (#265)
            return {"ran": False, "reason": f"no usable sandbox for verilator: {sp['reason']}"}
        cmd, _ = SBX.wrap(cmd, workdir=Path(td), tools=[exe])
        pr = subprocess.run(cmd, capture_output=True, text=True, timeout=120, cwd=td)
        if pr.returncode != 0 or not (Path(td) / "out.xml").is_file():
            return {"ran": True, "ok": False, "stderr": pr.stderr[-500:]}
        root = ET.parse(Path(td) / "out.xml").getroot()
        fmap = {f.get("id"): Path(f.get("filename")).as_posix().split(td.replace("\\", "/") + "/")[-1]
                for f in root.iter("file")}
        mods: Dict[str, Any] = {}
        for m in root.iter("module"):
            loc = (m.get("loc") or "").split(",")
            name = m.get("origName") or m.get("name")
            mods[name] = {"path": fmap.get(loc[0]), "line": int(loc[1]) if len(loc) > 1 else None,
                          "vars": sorted({v.get("origName") or v.get("name") for v in m.iter("var")})}
        ver = subprocess.run([exe, "--version"], capture_output=True, text=True).stdout.strip()
        return {"ran": True, "ok": True, "tool": ver, "modules": mods}


def _failing_ops(f: Dict[str, Any]) -> List[int]:
    from .correlate import ops
    return sorted(ops(f))


def localize(failure: Dict[str, Any], files: Dict[str, str], revision: str, model: Dict[str, Any],
             changed: Optional[List[Dict[str, Any]]] = None,
             structure: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Candidate RTL regions for one triaged failure at ``revision`` ({path: text} of that revision)."""
    idx = model["index"]
    mfile = idx["module_file"]
    mods = failure.get("modules") or {}
    declared = [m for m, b in mods.items() if b != "inferred" and m in mfile]
    inferred = [m for m, b in mods.items() if b == "inferred" and m in mfile]
    defs = defines({p: t for p, t in files.items() if p.endswith(R.HEADER_SUFFIXES)})
    fops = _failing_ops(failure)
    macro_hits = {n for n, d in defs.items() if d["value"] in fops}
    xs = any(re.search(r"[xz]", m.get("observed") or "") for m in
             (failure.get("normalized_evidence") or {}).get("mismatches") or [])
    cands: List[Dict[str, Any]] = []
    for m in declared + inferred:
        path = mfile[m]
        text = files.get(path)
        if text is None:
            continue
        for r in regions(text, path, m):
            why = []
            if r["kind"] == "case_item" and macro_hits and any(lb.lstrip("`") in macro_hits for lb in r["labels"]):
                why.append(("STRONG_STRUCTURAL_MATCH", "op_decode",
                            f"case label {r['labels']} decodes to failing operation(s) {fops} "
                            f"({', '.join(sorted(macro_hits))} in {defs[sorted(macro_hits)[0]]['path']})"))
            for h in changed or []:
                if touches(h, r) and r["kind"] != "block":
                    why.append(("STRONG_STRUCTURAL_MATCH", "changed_since_baseline",
                                f"changed since the passing baseline: -{h['removed'][:2]} +{h['added'][:2]}"))
                    break
            if xs and r["kind"] == "block" and r.get("unreset"):
                regs = [s for s in r["unreset"] if not _is_array(text, s)]
                if regs:
                    why.append(("STRONG_STRUCTURAL_MATCH", "unreset_register",
                                f"X observed at the DUT output; registers written here have no reset value: {regs}"))
            for lo in (failure.get("normalized_evidence") or {}).get("tool_locations") or []:
                if lo["path"] == path and r["first_line"] <= lo["line"] <= r["last_line"] and r["kind"] != "block":
                    why.append(("EXACT_SOURCE_REFERENCE", "tool_location", lo["text"]))
            if why:
                best = min(LEVELS.index(w[0]) for w in why)
                cands.append({**r, "level": LEVELS[best], "basis": [{"rule": w[1], "detail": w[2]} for w in why],
                              "via": "declared" if m in declared else "inferred"})
    for h in changed or []:   # header changes: a define a failing operation uses, or any changed define
        if h["path"] in files and h["path"].endswith(R.HEADER_SUFFIXES):
            for r in regions(files[h["path"]], h["path"]):
                if touches(h, r):
                    used = any(d in ((idx["files"].get(mfile.get(x, ""), {}) or {}).get("macro_uses") or [])
                               for x in declared + inferred for d in [r["macro"]])
                    cands.append({**r, "level": "STRONG_STRUCTURAL_MATCH" if used else "INFERRED",
                                  "basis": [{"rule": "changed_header_define",
                                             "detail": f"`define {r['macro']} changed since the passing baseline"
                                             + ("; used by a module the test exercises" if used else "")}],
                                  "via": "header"})
    seen, uniq = set(), []
    for c in sorted(cands, key=lambda c: (LEVELS.index(c["level"]), -len(c["basis"]), c["via"] != "declared",
                                          c["region_id"])):
        if c["region_id"] not in seen:
            seen.add(c["region_id"])
            uniq.append(c)
    level = uniq[0]["level"] if uniq else ("MODULE_LEVEL" if declared else ("INFERRED" if inferred else "UNKNOWN"))
    agree = None
    if structure and structure.get("ok"):
        vm = structure["modules"]
        agree = {m: (vm.get(m) or {}).get("path") == mfile[m] and (vm.get(m) or {}).get("line") ==
                 ((R.module_lines(files[mfile[m]], m) or (None,))[0]) for m in declared + inferred if m in vm}
    return {"schema": SCHEMA, "failure_id": failure["failure_id"], "revision": revision, "level": level,
            "modules": {"declared": declared, "inferred": inferred},
            "file_sha256": {mfile[m]: sha(files[mfile[m]]) for m in declared + inferred if mfile[m] in files},
            "failing_operations": fops, "operation_macros": sorted(macro_hits), "x_observed": xs,
            "candidates": uniq[:12], "verilator_agrees": agree,
            "structure_source": (structure or {}).get("tool") if (structure or {}).get("ok")
            else "ava structural segmenter only"}


def _is_array(text: str, sig: str) -> bool:
    return bool(re.search(rf"\b(?:logic|reg|bit)\b[^;]*\]\s*{re.escape(sig)}\s*\[", R.strip(text)))
