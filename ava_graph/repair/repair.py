"""Guarded RTL repair: a repair request, candidate patches, static checks and the candidate life cycle.

    eng = available_engines()                     # what can generate a patch here, honestly
    req = request(report, failures, localizations, files, revision, hunks, catalog, model)
    out = generate(req, repo, root)               # INSUFFICIENT_EVIDENCE_FOR_REPAIR, or candidate dirs

No language model is used.  ``available_engines`` reports what this machine
has (API keys present, a local Ollama server); none was available when Day 16
was built, so the only engine is ``ava-guarded-repair/1.0``, which is
deterministic and has two strategies:

``RESTORE_REGION``   for a region the change since the passing baseline touched: undo only the
                     hunks that touch that region (Day 7 reverted every hunk of the suspect commit
                     in the files the run read; this keeps the commit's other hunks)
``SINGLE_EDIT``      for a defect with no passing baseline: one small edit at the localised
                     statement, drawn from a fixed, generic catalogue (``EDITS``: comparison and
                     arithmetic operator swaps, removing a ``$signed``, a constant or a slice bound
                     moved by one, an index moved by one, another enum state as a transition
                     target, and adding a reset value for a register written with none)

Both start from the diagnosis, never from a list of known faults.  A request
whose top hypothesis is weaker than ``strongly_supported``, or not an RTL
hypothesis, gets ``INSUFFICIENT_EVIDENCE_FOR_REPAIR`` or ``NO_RTL_REPAIR``.

Static checks (``static_check``) reuse the Day 7 diff checks
(``intel.patch.check_diff``: size, paths, no build or test files) and add: only
the request's target files, every changed line inside the target module, no
removed or weakened assertion, no synthesis/lint escape comments, at most
``MAX_LINES`` changed lines.

Life cycle (hash-chained in ``audit.jsonl`` with the Day 7 log)::

    PROPOSED -> GENERATED -> REJECTED_BY_STATIC_CHECK | COMPILE_FAILED | VALIDATION_FAILED
                          | VALIDATION_INCOMPLETE | VALIDATION_PASSED
    VALIDATION_PASSED -> REQUIRES_HUMAN_REVIEW      (system, once the assessment and VOE check pass)
    REQUIRES_HUMAN_REVIEW -> APPROVED | REJECTED    (a named engineer only)
    any state before APPROVED -> SUPERSEDED | REJECTED

The system can never write APPROVED.  Approval records a decision; it does not
apply, commit, push or merge anything.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..intel import patch as P
from ..planning import rtl as R
from . import localize as LO

REQUEST_SCHEMA = "ava-rtl-repair-request/1.0"
CANDIDATE_SCHEMA = "ava-rtl-candidate/1.0"
ENGINE = "ava-guarded-repair/1.0 (deterministic: region restore + single-edit search; no language model)"
MAX_LINES = 20
REPAIRABLE_TIERS = ("confirmed", "strongly_supported")
STATES = ("PROPOSED", "GENERATED", "REJECTED_BY_STATIC_CHECK", "COMPILE_FAILED", "VALIDATION_FAILED",
          "VALIDATION_INCOMPLETE", "VALIDATION_PASSED", "REQUIRES_HUMAN_REVIEW", "APPROVED", "REJECTED",
          "SUPERSEDED")
TERMINAL = {"APPROVED", "REJECTED", "SUPERSEDED", "REJECTED_BY_STATIC_CHECK"}
# What a candidate's bytes come from.  A restore is the passing baseline's own text for the region, so its
# validation compares the baseline with itself on the failing tests: report it apart from the other two.
BASIS = {"RESTORE_REGION": "baseline_restore", "SINGLE_EDIT": "catalogue_edit", "ENGINEER_DIFF": "engineer"}
BASIS_NOTE = {
    "baseline_restore": "the patch is the passing baseline's own text for this region; validating it is close to "
                        "a direct test of the answer, not evidence that the engine can write a fix",
    "catalogue_edit": "one edit from the fixed generic catalogue (repair.single_edits); not taken from any baseline",
    "engineer": "written by a named engineer; the engine only checks and validates it",
}
SYSTEM_ACTIONS = {
    ("PROPOSED", "generate"): "GENERATED",
    ("GENERATED", "static_reject"): "REJECTED_BY_STATIC_CHECK",
    ("GENERATED", "compile_fail"): "COMPILE_FAILED",
    ("GENERATED", "validation_failed"): "VALIDATION_FAILED",
    ("GENERATED", "validation_incomplete"): "VALIDATION_INCOMPLETE",
    ("GENERATED", "validation_passed"): "VALIDATION_PASSED",
    ("VALIDATION_INCOMPLETE", "validation_failed"): "VALIDATION_FAILED",
    ("VALIDATION_INCOMPLETE", "validation_passed"): "VALIDATION_PASSED",
    ("VALIDATION_INCOMPLETE", "validation_incomplete"): "VALIDATION_INCOMPLETE",
    ("VALIDATION_PASSED", "ready_for_review"): "REQUIRES_HUMAN_REVIEW",
}
ENGINEER_ACTIONS = {("REQUIRES_HUMAN_REVIEW", "approve"): "APPROVED"}
ASSERT_WORDS = re.compile(r"\b(assert|assume|cover|property|restrict)\b|\$(error|fatal|warning)\b")
ESCAPES = re.compile(r"(translate_off|synthesis\s+off|verilator\s+lint_off|`ifndef\s+SYNTHESIS|`ifdef\s+VERILATOR"
                     r"|pragma\s+coverage\s+off)", re.I)


class RepairError(ValueError):
    pass


# --- what can generate a patch here --------------------------------------------------------------

def available_engines(env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    env = dict(os.environ if env is None else env)
    llm = []
    for name, var in (("anthropic", "ANTHROPIC_API_KEY"), ("openai", "OPENAI_API_KEY")):
        if env.get(var):
            llm.append({"engine": name, "credential": var, "integrated": False,
                        "note": "a key is present, but no Day 16 code path sends RTL to a hosted model"})
    host = env.get("OLLAMA_HOST", "http://127.0.0.1:11434")
    ollama = {"engine": "ollama", "reachable": False}
    try:
        with urllib.request.urlopen(host.rstrip("/") + "/api/tags", timeout=1) as r:   # noqa: S310 - local only
            ollama.update(reachable=True, models=[m.get("name") for m in json.loads(r.read()).get("models") or []])
    except Exception as exc:  # noqa: BLE001
        ollama["detail"] = type(exc).__name__
    return {"used": ENGINE, "language_models": llm, "ollama": ollama,
            "statement": "patches are generated by the deterministic engine only; no model or agent writes RTL"}


# --- diffs ------------------------------------------------------------------------------------------

def unified(path: str, old: str, new: str) -> str:
    body = "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"a/{path}", f"b/{path}", n=3))
    if not body:
        return ""
    if not old.endswith("\n") or not new.endswith("\n"):
        raise RepairError(f"{path}: files without a final newline are not patched")
    return f"diff --git a/{path} b/{path}\n" + body


def revert_hunks(text: str, hs: List[Dict[str, Any]]) -> str:
    """``text`` (the failing revision) with the given hunks undone (restored to the baseline's lines)."""
    lines = text.splitlines(True)
    for h in sorted(hs, key=lambda h: h["new_start"], reverse=True):
        old = [x + "\n" for x in h["removed"]]
        if h["new_len"] == 0:
            lines[h["new_start"]:h["new_start"]] = old
        else:
            lines[h["new_start"] - 1:h["new_start"] - 1 + h["new_len"]] = old
    return "".join(lines)


# --- the request ------------------------------------------------------------------------------------

def request(report: Dict[str, Any], failures: Dict[str, Dict[str, Any]], localizations: Dict[str, Dict[str, Any]],
            files: Dict[str, str], revision: str, hunks: Optional[List[Dict[str, Any]]],
            catalog: Dict[str, Any], model: Dict[str, Any]) -> Dict[str, Any]:
    hyps = {h["hypothesis_id"]: h for h in report["hypotheses"]}
    top = hyps.get(report.get("top") or "")
    members = [failures[i] for i in report["members"]]
    objectives = sorted({o for f in members for o in f["objectives"]})
    tests = sorted({f["test"] for f in members if f.get("test")})
    target = []
    if top and top.get("path"):
        target = [top["path"]]
    mfile = model["index"]["module_file"]
    deps = sorted(set((model["index"].get("depends") or {}).get(top.get("module"), []) if top else []))
    users = sorted(R.parents_of(model["index"].get("depends") or {}).get(top.get("module"), []) if top else [])
    body = {
        "schema": REQUEST_SCHEMA, "revision": revision,
        "source_hashes": {p: LO.sha(files[p]) for p in sorted(set(target) | {mfile[m] for m in deps + users
                                                                              if m in mfile}) if p in files},
        "failure_ids": report["members"], "group_id": report["group_id"], "diagnosis_status": report["status"],
        "hypotheses": [{"hypothesis_id": h["hypothesis_id"], "kind": h["kind"], "tier": h["tier"],
                        "key": h["key"], "score": h["score"]["points"]} for h in report["hypotheses"][:5]],
        "top_hypothesis": top and {k: top.get(k) for k in ("hypothesis_id", "kind", "tier", "module", "path",
                                                           "region", "behavior", "source_changes")},
        "supporting_evidence": top["supporting"] if top else [], "contradicting_evidence": top["contradicting"]
        if top else [],
        "target_files": target, "relevant_context": top and top.get("region"),
        "design_constraints": ["change design sources only", "keep ports and parameters", "no new files",
                               f"at most {MAX_LINES} changed lines", "every changed line inside the target module"],
        "required_objectives": objectives, "required_tests": tests,
        "mandatory_objectives": (catalog.get("policy") or {}).get("required_objectives") or [],
        "coding_conventions": "match the surrounding code: same indentation, same literal style",
        "dependencies": {"instantiates": deps, "instantiated_by": users},
        "baseline_hunks": [h for h in (hunks or []) if top and h["path"] == top.get("path")],
        "limitations": (top or {}).get("limitations") or ["no hypothesis"],
    }
    body["request_id"] = "RQ-" + hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:12]
    return body


# --- candidate edits --------------------------------------------------------------------------------

CMP_SWAPS = [("<=", "<"), ("<", "<="), (">=", ">"), (">", ">="), ("==", "!="), ("!=", "=="), (">", "!=")]
ARITH_SWAPS = [("+", "-"), ("-", "+"), ("&", "|"), ("|", "&"), ("^", "|"), ("<<", ">>"), (">>", "<<"),
               (">>>", ">>"), (">>", ">>>")]
TOKEN = re.compile(r"<<<|>>>|<<|>>|<=|>=|==|!=|&&|\|\||[<>+\-&|^]")


def _rhs_span(line: str) -> Tuple[int, int]:
    """Where the expression is: after the first assignment operator, or inside if (...)."""
    m = re.search(r"(?<![<>=!])(<=|=)(?!=)", line)
    if m and not re.match(r"\s*(else\s+)?if\s*\(", line):
        return m.end(), len(line)
    m = re.search(r"\bif\s*\(", line)
    if m:
        return m.end(), len(line)
    return 0, len(line)


def single_edits(region: Dict[str, Any], text: str, enum_states: List[str], unreset: List[str]) -> List[Dict[str, Any]]:
    """Every one-edit variant of the region's lines from the generic catalogue, in a fixed order."""
    lines = text.splitlines(True)
    out = []

    def emit(kind: str, ln: int, new_line: str, why: str) -> None:
        if new_line != lines[ln - 1]:
            new = lines[:ln - 1] + [new_line] + lines[ln:]
            out.append({"edit": kind, "line": ln, "before": lines[ln - 1].rstrip("\n"),
                        "after": new_line.rstrip("\n"), "why": why, "text": "".join(new)})
    for ln in range(region["first_line"], region["last_line"] + 1):
        src = lines[ln - 1]
        code = R.strip(src)
        a, b = _rhs_span(code)
        seg = code[a:b]
        for m in re.finditer(r"\$signed\(([^()]*)\)", seg):
            emit("remove_signed", ln, src[:a + m.start()] + m.group(1) + src[a + m.end():],
                 "compare/compute unsigned")
        for m in TOKEN.finditer(seg):
            tok = m.group(0)
            for old, new in CMP_SWAPS + ARITH_SWAPS:
                if tok == old:
                    emit("operator", ln, src[:a + m.start()] + new + src[a + m.end():], f"'{old}' -> '{new}'")
        for m in re.finditer(r"(\d+)'([dhb])([0-9a-fA-F]+)", seg):
            base = {"d": 10, "h": 16, "b": 2}[m.group(2)]
            v = int(m.group(3), base)
            for d in (-1, 1):
                if v + d >= 0:
                    nv = format(v + d, {"d": "d", "h": "x", "b": "b"}[m.group(2)])
                    emit("constant", ln, src[:a + m.start()] + f"{m.group(1)}'{m.group(2)}{nv}" + src[a + m.end():],
                         f"constant {v} -> {v + d}")
        for m in re.finditer(r"\[(\d+):(\d+)\]", seg):
            hi = int(m.group(1))
            for d in (-1, 1):
                if hi + d >= int(m.group(2)):
                    emit("slice", ln, src[:a + m.start()] + f"[{hi + d}:{m.group(2)}]" + src[a + m.end():],
                         f"slice bound {hi} -> {hi + d}")
        for m in re.finditer(r"(\w)\[(\d+)\](?!\s*:)", seg):
            i = int(m.group(2))
            for d in (-1, 1):
                if i + d >= 0:
                    emit("index", ln, src[:a + m.start(2)] + str(i + d) + src[a + m.end(2):], f"index {i} -> {i + d}")
        if region["kind"] == "case_item" and enum_states:
            m = re.search(r"(=\s*)([A-Z][A-Z0-9_]*)\s*;", code)
            if m and m.group(2) in enum_states:
                for s in enum_states:
                    if s != m.group(2):
                        emit("transition_target", ln, src[:m.start(2)] + s + src[m.end(2):],
                             f"transition target {m.group(2)} -> {s}")
    if region["kind"] in ("block", "reset_branch") and unreset:
        rb = region.get("reset_span") or ([region["first_line"], region["last_line"]] if region["kind"] ==
                                          "reset_branch" else None)
        if rb:
            first = lines[rb[0] - 1]
            ind = re.match(r"\s*", lines[rb[0]] if rb[0] < len(lines) else first).group(0)
            for sig in unreset:
                new = lines[:rb[0]] + [f"{ind}{sig} <= '0;\n"] + lines[rb[0]:]
                out.append({"edit": "reset_value", "line": rb[0] + 1, "before": "", "after": f"{ind}{sig} <= '0;",
                            "why": f"give {sig} a reset value (X observed, no reset assignment)", "text": "".join(new)})
    seen, uniq = set(), []
    for c in out:
        if c["text"] not in seen:
            seen.add(c["text"])
            uniq.append(c)
    return uniq


def _enum_states(text: str) -> List[str]:
    m = re.search(r"enum\b[^{]*\{([^}]*)\}", R.strip(text))
    return [x.split("=")[0].strip() for x in m.group(1).split(",")] if m else []


# --- static checks ----------------------------------------------------------------------------------

def static_check(diff: str, repo: Path, rev: str, req: Dict[str, Any], files: Dict[str, str]) -> List[str]:
    bad = list(P.check_diff(diff, repo, rev))
    changed = [ln for ln in diff.splitlines() if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
    if len(changed) > MAX_LINES:
        bad.append(f"{len(changed)} changed lines (repair limit {MAX_LINES})")
    paths = re.findall(r"^diff --git a/(\S+) b/", diff, flags=re.M)
    for p in paths:
        if p not in req["target_files"]:
            bad.append(f"{p} is outside the request's target files {req['target_files']}")
    for ln in changed:
        if ln.startswith("-") and ASSERT_WORDS.search(ln):
            bad.append(f"removes or edits an assertion: {ln[:120]}")
        if ln.startswith("+") and ESCAPES.search(ln):
            bad.append(f"adds a synthesis or lint escape: {ln[:120]}")
    top = req.get("top_hypothesis") or {}
    mod = top.get("module")
    for path, pos, ln in _changed_positions(diff):
        if mod and path in files and not path.endswith(R.HEADER_SUFFIXES):
            span = R.module_lines(files[path], mod)
            # an added line at position p goes before original line p: inside when span0 < p <= span1
            inside = span and ((span[0] <= pos <= span[1]) if ln.startswith("-") else (span[0] < pos <= span[1]))
            if not inside:
                bad.append(f"{path}:{pos} is outside module {mod}: {ln[:80]}")
                break
    return bad


def _hunks_new_lines(diff: str) -> List[Dict[str, Any]]:
    """Changed hunks by their new-side line range (for the candidate record)."""
    out, path = [], None
    for ln in diff.splitlines():
        m = re.match(r"^diff --git a/(\S+) b/", ln)
        if m:
            path = m.group(1)
        m = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", ln)
        if m and path:
            s = int(m.group(1))
            out.append({"path": path, "start": s, "end": s + max(int(m.group(2) or 1), 1) - 1})
    return out


def _changed_positions(diff: str) -> List[Tuple[str, int, str]]:
    """(path, position in the original file, line) for every removed or added line.  An added line sits
    between two original lines; its position is the original line it follows plus one."""
    out, path, old = [], None, 0
    for ln in diff.splitlines():
        m = re.match(r"^diff --git a/(\S+) b/", ln)
        if m:
            path = m.group(1)
            continue
        m = re.match(r"^@@ -(\d+)", ln)
        if m:
            old = int(m.group(1))
            continue
        if path is None or ln.startswith(("---", "+++")):
            continue
        if ln.startswith("-"):
            out.append((path, old, ln))
            old += 1
        elif ln.startswith("+"):
            out.append((path, old, ln))
        elif ln.startswith(" "):
            old += 1
    return out


# --- life cycle ------------------------------------------------------------------------------------

def state(cdir: Path) -> str:
    st = "PROPOSED"
    for e in P.read_log(Path(cdir) / "audit.jsonl"):
        st = e["data"].get("to", st) if e["action"] != "propose" else st
    return st


def load(cdir: Path) -> Dict[str, Any]:
    cdir = Path(cdir)
    rec = json.loads((cdir / "candidate.json").read_text(encoding="utf-8"))
    if P._sha((cdir / "patch.diff").read_bytes()) != rec["diff_sha256"]:
        raise RepairError("patch.diff does not match candidate.json: modified after generation")
    v = P.verify_log(cdir / "audit.jsonl")
    if not v["ok"]:
        raise RepairError(f"audit log broken at entry {v['broken_at']}")
    rec["state"] = state(cdir)
    return rec


def transition(cdir: Path, actor: str, action: str, data: Optional[Dict[str, Any]] = None) -> str:
    rec = load(cdir)
    cur = rec["state"]
    nxt = None
    if action in ("supersede", "reject") and cur not in TERMINAL:
        nxt = "SUPERSEDED" if action == "supersede" else "REJECTED"
    elif (cur, action) in ENGINEER_ACTIONS:
        nxt = ENGINEER_ACTIONS[(cur, action)]
    elif (cur, action) in SYSTEM_ACTIONS:
        nxt = SYSTEM_ACTIONS[(cur, action)]
    if nxt is None:
        raise RepairError(f"{action} is not allowed in state {cur}")
    engineer = action in ("approve",) or (action == "reject")
    if engineer and (not actor or actor.strip().lower() in ("system", "") or actor.lower().startswith("ava")):
        raise RepairError(f"{action} needs a named engineer, not {actor!r}")
    if not engineer and action != "supersede" and actor != "system":
        raise RepairError(f"{action} is recorded by the system")
    P.append_log(Path(cdir) / "audit.jsonl", actor, action, dict(data or {}, **{"from": cur, "to": nxt}))
    return nxt


def _write(root: Path, req: Dict[str, Any], c: Dict[str, Any], diff: str, strategy: str) -> Path:
    pid = "RP-" + hashlib.sha256(f"{req['revision']}\0{diff}".encode()).hexdigest()[:12]
    d = Path(root) / pid
    if (d / "candidate.json").exists():
        return d          # the same diff on the same revision is the same candidate: keep its history
    d.mkdir(parents=True, exist_ok=True)
    (d / "patch.diff").write_bytes(diff.encode("utf-8"))
    changed = [{"path": h["path"], "first_line": h["start"], "last_line": h["end"]} for h in _hunks_new_lines(diff)]
    rec = {"schema": CANDIDATE_SCHEMA, "candidate_id": pid, "engine": ENGINE, "strategy": strategy,
           "request_id": req["request_id"], "revision": req["revision"], "failure_ids": req["failure_ids"],
           "hypothesis_id": (req.get("top_hypothesis") or {}).get("hypothesis_id"),
           "diagnosis_tier": (req.get("top_hypothesis") or {}).get("tier"),
           "changed_files": sorted({x["path"] for x in changed}), "changed_lines": changed,
           "basis": BASIS[strategy], "basis_note": BASIS_NOTE[BASIS[strategy]],
           "edit": {k: c.get(k) for k in ("edit", "line", "before", "after", "why")},
           "rationale": c.get("rationale"), "assumptions": c.get("assumptions"),
           "expected_side_effects": c.get("side_effects"), "base_source_hashes": req["source_hashes"],
           "diff_sha256": P._sha(diff.encode("utf-8")), "pushed": False, "merged": False,
           "reproduce": f"git worktree add <dir> {req['revision']} && git -C <dir> apply patch.diff"}
    (d / "candidate.json").write_text(json.dumps(rec, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
    (d / "request.json").write_text(json.dumps(req, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
    P.append_log(d / "audit.jsonl", "system", "propose", {"request_id": req["request_id"], "strategy": strategy})
    transition(d, "system", "generate", {"diff_sha256": rec["diff_sha256"]})
    return d


def register_diff(req: Dict[str, Any], diff: str, repo: Path, root: Path, files: Dict[str, str], *,
                  author: str, rationale: str) -> Dict[str, Any]:
    """An engineer's own diff enters the same life cycle and checks (strategy ``ENGINEER_DIFF``)."""
    if not author or author.strip().lower() == "system" or author.lower().startswith("ava"):
        raise RepairError("an engineer diff needs a named author")
    c = {"edit": "engineer_diff", "line": None, "before": None, "after": None, "why": rationale,
         "rationale": rationale, "assumptions": [f"written by {author}"], "side_effects": ["as reviewed by its author"]}
    d = _write(root, req, c, diff, "ENGINEER_DIFF")
    probs = static_check(diff, repo, req["revision"], req, files)
    if probs:
        transition(d, "system", "static_reject", {"problems": probs})
    return {"candidate": str(d), "static_problems": probs, "state": state(d)}


def _classify(d: Path, diff: str, repo: Path, req: Dict[str, Any], files: Dict[str, str], dirs: List[str],
              rejected: List[str]) -> None:
    st = state(d)
    if st == "GENERATED":
        probs = static_check(diff, repo, req["revision"], req, files)
        if probs:
            transition(d, "system", "static_reject", {"problems": probs})
            rejected.append(str(d))
            return
        dirs.append(str(d))
    elif st == "REJECTED_BY_STATIC_CHECK":
        rejected.append(str(d))
    else:
        dirs.append(str(d))          # already screened or validated for another group; the caller sees its state


def generate(req: Dict[str, Any], repo: Path, root: Path, files: Dict[str, str], *,
             max_candidates: int = 40, allow_restore: bool = True) -> Dict[str, Any]:
    """``allow_restore=False`` never proposes RESTORE_REGION, even with a passing baseline, so a run can be
    scored on what the engine writes itself (Day 17)."""
    out = _generate(req, repo, root, files, max_candidates, allow_restore)
    out["restore"] = ("disabled" if not allow_restore else
                      "allowed" if req.get("baseline_hunks") else "no_baseline")
    return out


def _generate(req: Dict[str, Any], repo: Path, root: Path, files: Dict[str, str], max_candidates: int,
              allow_restore: bool) -> Dict[str, Any]:
    top = req.get("top_hypothesis")
    if not top or top.get("tier") not in REPAIRABLE_TIERS:
        return {"status": "INSUFFICIENT_EVIDENCE_FOR_REPAIR", "candidates": [],
                "reason": f"top hypothesis tier is {(top or {}).get('tier')}; a repair needs "
                          f"{' or '.join(REPAIRABLE_TIERS)}"}
    if top["kind"] not in ("RTL_REGION", "HEADER_DEFINE"):
        return {"status": "NO_RTL_REPAIR", "candidates": [],
                "reason": f"the diagnosis points at {top['kind']}, not at a source region; no RTL patch is proposed"}
    path, region = top["path"], dict(top["region"] or {}, path=top["path"])
    text = files[path]
    if LO.sha(text) != (top.get("region") or {}).get("file_sha256"):
        return {"status": "INSUFFICIENT_EVIDENCE_FOR_REPAIR", "candidates": [],
                "reason": "the localised file changed since the diagnosis (hash differs)"}
    dirs, rejected = [], []
    touching = [h for h in req.get("baseline_hunks") or [] if LO.touches(h, region)] if allow_restore else []
    if touching:
        new = revert_hunks(text, touching)
        diff = unified(path, text, new)
        c = {"edit": "restore_region", "line": region["first_line"], "before": "\n".join(h for t in touching
                                                                                          for h in t["added"]),
             "after": "\n".join(h for t in touching for h in t["removed"]),
             "why": "restore the bytes this region had at the passing baseline",
             "rationale": f"{top['behavior']}; the region changed since the passing baseline and the diagnosis "
                          f"({top['tier']}) names it",
             "assumptions": ["the baseline behaviour of this region was the intended one"],
             "side_effects": ["undoes the intended part of the change in this region, if any; other hunks of the "
                              "change are kept"]}
        d = _write(root, req, c, diff, "RESTORE_REGION")
        _classify(d, diff, repo, req, files, dirs, rejected)
    if not dirs:
        mod = top.get("module")
        regs = [r for r in LO.regions(text, path, mod) if r["region_id"] == f"{path}:{region['first_line']}-"
                f"{region['last_line']}"] or [dict(region, region_id=f"{path}:{region['first_line']}-"
                                                   f"{region['last_line']}")]
        unreset = []
        for b in LO.regions(text, path, mod):
            if b["kind"] == "block" and b.get("unreset") and b["first_line"] <= region["first_line"] <= b["last_line"]:
                unreset = [s for s in b["unreset"] if not LO._is_array(text, s)]
        edits = single_edits(regs[0], text, _enum_states(text), unreset)[:max_candidates]
        for e in edits:
            diff = unified(path, text, e["text"])
            e.update(rationale=f"{top['behavior']}; one edit at the localised line: {e['why']}",
                     assumptions=["the defect is a single local edit at this line"],
                     side_effects=[f"changes {path}:{e['line']} only"])
            d = _write(root, req, e, diff, "SINGLE_EDIT")
            _classify(d, diff, repo, req, files, dirs, rejected)
    return {"status": "CANDIDATES_GENERATED" if dirs else "NO_CANDIDATE", "candidates": dirs,
            "rejected_by_static_check": rejected, "engine": ENGINE}
