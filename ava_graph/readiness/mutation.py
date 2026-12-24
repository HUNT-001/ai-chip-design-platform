"""Controlled RTL mutation testing on isolated copies (Day 18, Phase 6).

    ms = generate(files, rtl_paths)                    # syntax-aware mutants, fixed order
    pick = sample(ms, per_module=6, seed=18)           # stratified by operator
    res = run(pick, repo, catalog, out_dir)            # each mutant: lint, then a Day 14 campaign in a copy

Mutants come from two existing generators, so no new text-replacement code is written:
``repair.repair.single_edits`` (Day 16: operator, comparison, constant, slice, index,
signedness, state-transition and reset-value edits, applied to the *original* lines) and
``repair.mutate.mutants`` (Day 17: operand swaps, dropped or added negations, dropped terms,
substituted signals, swapped ports or ternary arms, deleted statements, swapped case bodies).
Both work on the comment-stripped source and the module's statement regions.

Each mutant is written into a fresh copy of the files the catalog reads; the original
checkout is never written (``run`` refuses an output directory inside it).  Classification:

    INVALID_MUTANT                         Verilator lint or every build stage fails
    VALID_AND_KILLED                       a test reaches a FAIL verdict with an intact VOE record
    EQUIVALENT_OR_POTENTIALLY_EQUIVALENT   every test passes and yosys proves the module equal
    VALID_AND_SURVIVED                     every test passes and no equivalence proof
    EXECUTION_INCOMPLETE                   a test timed out or errored and none failed
    UNKNOWN                                lint could not run (no Verilator)

Score = killed / (killed + survived).  Invalid, equivalent and incomplete mutants are
excluded and listed.  A score is about this test set on this design, nothing wider.
"""
from __future__ import annotations

import hashlib
import json
import random
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ..planning import rtl as R
from ..repair import localize as LO
from ..repair import mutate as MU
from ..repair import repair as RP

SCHEMA = "ava-mutation-run/1.0"
CLASSES = ("VALID_AND_KILLED", "VALID_AND_SURVIVED", "INVALID_MUTANT", "EQUIVALENT_OR_POTENTIALLY_EQUIVALENT",
           "EXECUTION_INCOMPLETE", "UNKNOWN")
COPY_DIRS = ("phase15", "phase18", "ava_graph/vcampaign/drivers")


def _mid(path: str, text: str) -> str:
    return "MUT-" + hashlib.sha256(f"{path}\0{text}".encode()).hexdigest()[:10]


def generate(files: Dict[str, str], paths: List[str]) -> List[Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for p in sorted(paths):
        if p.endswith(R.HEADER_SUFFIXES):
            continue
        text = files[p]
        mods = list(R.parse_text(text, p)["modules"])
        for mod in mods:
            regs = LO.regions(text, p, mod)
            states = RP._enum_states(text)
            unreset = sorted({s for r in regs for s in (r.get("unreset") or [])})
            for r in regs:
                for e in RP.single_edits(r, text, states, unreset):
                    if e["edit"] == "reset_value":   # adds a reset the design lacks: a repair, not a fault
                        continue
                    if R._norm(R.strip(e["text"])) == R._norm(R.strip(text)):
                        continue
                    m = {"mutant_id": _mid(p, e["text"]), "generator": "repair.single_edits", "operator": e["edit"],
                         "path": p, "module": mod, "line": e["line"], "before": e["before"], "after": e["after"],
                         "why": e["why"], "text": e["text"]}
                    out.setdefault(m["mutant_id"], m)
    for m in MU.mutants(files, [p for p in paths if not p.endswith(R.HEADER_SUFFIXES)]):
        mid = _mid(m["path"], m["text"])
        out.setdefault(mid, {"mutant_id": mid, "generator": "repair.mutate", "operator": m["operator"],
                             "path": m["path"], "module": m["module"], "line": m["line"], "before": m["before"],
                             "after": m["after"], "why": m["why"], "text": m["text"]})
    return sorted(out.values(), key=lambda m: (m["path"], m["line"], m["operator"], m["mutant_id"]))


def sample(ms: List[Dict[str, Any]], per_module: int, seed: int) -> List[Dict[str, Any]]:
    """Per module, round-robin over operators (each operator's list shuffled with ``seed``)."""
    rng = random.Random(seed)
    out = []
    for mod in sorted({m["module"] for m in ms}):
        by: Dict[str, List[Dict[str, Any]]] = {}
        for m in ms:
            if m["module"] == mod:
                by.setdefault(m["operator"], []).append(m)
        for v in by.values():
            rng.shuffle(v)
        ops = sorted(by)
        take: List[Dict[str, Any]] = []
        while len(take) < per_module and any(by.values()):
            for o in ops:
                if by[o] and len(take) < per_module:
                    take.append(by[o].pop())
        out += take
    return out


def copy_tree(repo: Path, dst: Path) -> Path:
    for d in COPY_DIRS:
        if (Path(repo) / d).exists():
            shutil.copytree(Path(repo) / d, dst / d)
    return dst


def lint(copy: Path, catalog: Dict[str, Any]) -> Dict[str, Any]:
    if shutil.which("verilator") is None:
        return {"ok": None, "why": "verilator not on PATH"}
    srcs = [str(copy / p) for p in catalog["design"]["sources"]]
    try:
        p = subprocess.run(["verilator", "--lint-only", "-Wno-fatal", "-Wno-lint", "-Wno-style", "--top-module",
                            catalog["design"]["top"], *srcs], capture_output=True, text=True, timeout=120, cwd=copy)
    except subprocess.TimeoutExpired:
        return {"ok": False, "why": "lint timed out"}
    return {"ok": p.returncode == 0, "why": (p.stderr or "").strip().splitlines()[:3]}


def tests_for(catalog: Dict[str, Any], module: str) -> List[str]:
    """Catalog tests that exercise the module (declared ``exercises``) or test the top that instantiates it."""
    top = catalog["design"]["top"]
    out = []
    for t in catalog["tests"]:
        mods = {e["module"] for e in t.get("exercises") or []}
        if module in mods or t.get("dut_top") == top:
            out.append(t["id"])
    return sorted(out)


def classify(outcomes: Dict[str, Dict[str, Any]], lint_ok: Optional[bool], equiv: Optional[Dict[str, Any]]) -> str:
    if lint_ok is None:
        return "UNKNOWN"
    if lint_ok is False:
        return "INVALID_MUTANT"
    vals = [o["outcome"] for o in outcomes.values()]
    builds = [o for o in outcomes.values() if o.get("build_failed")]
    if vals and len(builds) == len(vals):
        return "INVALID_MUTANT"
    if "fail" in vals:
        return "VALID_AND_KILLED"
    if any(v != "pass" for v in vals):
        return "EXECUTION_INCOMPLETE"
    if equiv and equiv.get("verdict") == "EQUIVALENT":
        return "EQUIVALENT_OR_POTENTIALLY_EQUIVALENT"
    return "VALID_AND_SURVIVED"


def score(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    c = {k: sum(1 for r in rows if r["class"] == k) for k in CLASSES}
    valid = c["VALID_AND_KILLED"] + c["VALID_AND_SURVIVED"]
    return {"evaluated": len(rows), "valid": valid, "killed": c["VALID_AND_KILLED"], "survived": c["VALID_AND_SURVIVED"],
            "score": round(c["VALID_AND_KILLED"] / valid, 4) if valid else None, "counts": c,
            "excluded": {k: [r["mutant_id"] for r in rows if r["class"] == k]
                         for k in ("INVALID_MUTANT", "EQUIVALENT_OR_POTENTIALLY_EQUIVALENT", "EXECUTION_INCOMPLETE",
                                   "UNKNOWN")},
            "survivors": [r["mutant_id"] for r in rows if r["class"] == "VALID_AND_SURVIVED"]}


def run(mutants: List[Dict[str, Any]], repo: Path, catalog: Dict[str, Any], out: Path, *,
        executor: Optional[Callable[..., Dict[str, Any]]] = None, engineer: str = "ava-mutation",
        equivalence: bool = True, workers: int = 2) -> Dict[str, Any]:
    from ..planning import engine as PE
    repo, out = Path(repo).resolve(), Path(out).resolve()
    if out == repo or repo in out.parents:
        raise ValueError("mutation output must be outside the checkout: the original design is never written")
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for m in mutants:
        d = out / m["mutant_id"]
        from ava_evidence import manifest as M
        orig_sha = M.sha256_file(repo / m["path"])
        if (d / "result.json").is_file():
            old = json.loads((d / "result.json").read_text(encoding="utf-8"))
            if old.get("original_file_sha256") == orig_sha:     # reuse only a result of these exact bytes
                rows.append(old)
                continue
        if d.exists():
            shutil.rmtree(d)
        cp = copy_tree(repo, d / "repo")
        orig = (cp / m["path"]).read_text(encoding="utf-8")
        (cp / m["path"]).write_text(m["text"], encoding="utf-8")
        lt = lint(cp, catalog)
        row = {k: m[k] for k in ("mutant_id", "generator", "operator", "path", "module", "line", "before", "after",
                                 "why")}
        row.update({"diff": RP.unified(m["path"], orig, m["text"]), "mutant_sha256": LO.sha(m["text"]),
                    "original_file_sha256": orig_sha,
                    "lint": lt, "tests": tests_for(catalog, m["module"]), "outcomes": {}, "campaign_id": None})
        eq = None
        if lt["ok"]:
            spec = PE.vspec_for(row["tests"], catalog, f"mutation {m['mutant_id']}", [])
            ex = executor or PE.day14_executor(d / "campaigns", cp, engineer, workers=workers)
            res = ex(spec, m["mutant_id"])
            row["campaign_id"] = res["campaign_id"]
            tos = PE.test_outcomes(catalog, row["tests"], res["analysis"])
            build_kinds = {"verilator_build", "icarus_build", "cocotb_build"}
            for tid, o in tos.items():
                t = next(t for t in catalog["tests"] if t["id"] == tid)
                bf = any(o["stages"].get(s["id"]) == "FAIL" for s in t["stages"] if s["kind"] in build_kinds)
                row["outcomes"][tid] = {"outcome": o["outcome"], "stages": o["stages"], "build_failed": bf}
            if equivalence and shutil.which("yosys") and all(o["outcome"] == "pass" for o in row["outcomes"].values()):
                hdr = {p: (cp / p).read_text(encoding="utf-8") for p in catalog["design"]["sources"]
                       if p.endswith(R.HEADER_SUFFIXES)}
                eq = MU_equiv({m["path"]: orig}, {m["path"]: m["text"]}, m["module"], hdr)
                row["equivalence"] = eq
        row["class"] = classify(row["outcomes"], lt["ok"], eq)
        row["killed_by"] = sorted(t for t, o in row["outcomes"].items() if o["outcome"] == "fail")
        shutil.rmtree(cp, ignore_errors=True)
        (d / "result.json").write_text(json.dumps(row, indent=1, sort_keys=True), encoding="utf-8")
        rows.append(row)
    s = score(rows)
    from ava_evidence import manifest as M
    srcs = {p: M.sha256_file(repo / p) for p in catalog["design"]["sources"] if (repo / p).is_file()}
    return {"schema": SCHEMA, "design": catalog["design"]["name"], "design_sources": srcs, "mutants": rows, **s,
            "campaigns": sorted(r["campaign_id"] for r in rows if r.get("campaign_id"))}


def MU_equiv(gold: Dict[str, str], gate: Dict[str, str], top: str, extra: Dict[str, str]) -> Dict[str, Any]:
    from ..repair import equiv as EQ
    try:
        return EQ.check(gold, gate, top, extra, timeout_s=120)
    except Exception as exc:  # noqa: BLE001 - an equivalence failure must not lose the mutant's result
        return {"verdict": "UNKNOWN", "reason": f"{type(exc).__name__}: {exc}"[:200]}


def summary_for_gate(run_doc: Dict[str, Any]) -> Dict[str, Any]:
    return {k: run_doc[k] for k in ("valid", "killed", "survived", "score", "survivors", "campaigns", "counts",
                                    "excluded", "evaluated", "design_sources")}
