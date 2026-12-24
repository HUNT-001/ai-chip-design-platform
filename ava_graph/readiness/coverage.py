"""Coverage adapters and the normalized coverage observation.

Only a tool's own coverage output becomes an observation.  Nothing is inferred from a
test's name, from the source, or from a passing run.  A metric that no adapter
measured is reported ``NOT_MEASURED`` (never 0 and never 100).

Adapters (``ADAPTERS``; the table in EDA_COVERAGE_ADAPTER_MATRIX.md is this table):

``verilator_coverage_dat``  ``coverage.dat`` written by a ``--coverage`` Verilator binary.  Each
                            point is one line ``C '<key\\x02value\\x01...>' <count>``.  Pages:
                            ``v_line/<module>`` (block points; points whose own label is an
                            ``if``/``else``/``case`` arm are counted as branch coverage, the rest as
                            line coverage), ``v_toggle/<module>`` (toggle), ``v_user/<module>``
                            (``cover property``: functional coverage), ``v_expr/<module>``
                            (expression terms: condition coverage).  Anything else is kept raw
                            and not counted.
Icarus, cocotb and the yosys formal flow write no code coverage: NOT_MEASURED.

An observation counts points of one coverage type in one module from one or more
executions *with the same identity* (same RTL bytes, same tool version, same
instrumentation).  Points are merged by their own key (file, line, column, page, label,
hierarchy), so a merge is a union of hit points, not an average.  Different coverage
types are never added together.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ava_evidence import manifest as M

SCHEMA = "ava-coverage-observation/1.0"
ADAPTER_VERSION = "ava-coverage-adapters/1.0"
TYPES = ("line", "branch", "condition", "toggle", "fsm_state", "fsm_transition", "functional")
BRANCH_LABELS = {"if", "else", "elsif", "case", "casez", "casex", "default", "cond"}
INTEGRITY = ("VALID", "MISSING_REPORT", "MALFORMED", "HASH_MISMATCH", "DUPLICATE", "REVISION_MISMATCH",
             "INCOMPLETE_DENOMINATOR", "TOOL_VERSION_MISMATCH", "NO_MODULE_MAPPING", "STALE")

ADAPTERS: Dict[str, Dict[str, Any]] = {
    "verilator_coverage_dat": {
        "tool": "verilator", "stage_kinds": ["verilator_run"], "artifact": "coverage.dat",
        "measures": {"line": "v_line points that are not if/else/case arms",
                     "branch": "v_line points labelled as an if/else/case arm",
                     "condition": "v_expr points (only when the binary was built with expression coverage)",
                     "toggle": "v_toggle points (one per bit and direction as Verilator emits them)",
                     "functional": "v_user points (SystemVerilog cover property / covergroup)"},
        "not_measured": ["fsm_state", "fsm_transition"],
        "parse": "text, one point per 'C' line; keys split on 0x01, key/value on 0x02",
        "enable": "verilator_build args.coverage=true adds --coverage; verilator_run args.coverage=true "
                  "records coverage.dat as an output"},
    "icarus": {"tool": "iverilog", "stage_kinds": ["icarus_run"], "artifact": None, "measures": {},
               "not_measured": list(TYPES), "parse": "none: Icarus 12 writes no coverage database"},
    "cocotb_verilator": {"tool": "cocotb", "stage_kinds": ["cocotb_test"], "artifact": None, "measures": {},
                         "not_measured": list(TYPES),
                         "parse": "none here: the cocotb build stage does not pass --coverage"},
    "yosys_smtbmc": {"tool": "yosys-smtbmc", "stage_kinds": ["formal"], "artifact": "formal_result.json",
                     "measures": {}, "not_measured": list(TYPES),
                     "parse": "property results only (see readiness.formal); no code coverage"},
}

_LINE = re.compile(rb"^C '([^']*)' (\d+)\s*$")


class CoverageError(ValueError):
    pass


def parse_coverage_dat(data: bytes) -> List[Dict[str, Any]]:
    """Every point in a Verilator coverage.dat.  Raises CoverageError on a malformed file."""
    lines = data.splitlines()
    if not lines or not lines[0].startswith(b"# SystemC::Coverage-"):
        raise CoverageError("not a Verilator coverage file (missing '# SystemC::Coverage-' header)")
    pts = []
    for n, ln in enumerate(lines[1:], 2):
        if not ln.strip() or ln.startswith(b"#"):
            continue
        m = _LINE.match(ln)
        if not m:
            raise CoverageError(f"line {n} is not a coverage point")
        kv: Dict[str, str] = {}
        for part in m.group(1).split(b"\x01"):
            if not part:
                continue
            if b"\x02" not in part:
                raise CoverageError(f"line {n}: key without value")
            k, v = part.split(b"\x02", 1)
            kv[k.decode("utf-8", "replace")] = v.decode("utf-8", "replace")
        page = kv.get("page", "")
        pts.append({"page": page, "family": page.split("/", 1)[0], "module": page.split("/", 1)[1] if "/" in page
                    else None, "file": kv.get("f"), "line": int(kv["l"]) if kv.get("l", "").isdigit() else None,
                    "column": kv.get("n"), "label": kv.get("o"), "hier": kv.get("h"), "count": int(m.group(2))})
    return pts


def point_type(p: Dict[str, Any]) -> Optional[str]:
    fam = p["family"]
    if fam == "v_line":
        lab = (p.get("label") or "").split("_")[0].lower()
        return "branch" if lab in BRANCH_LABELS else "line"
    return {"v_toggle": "toggle", "v_user": "functional", "v_expr": "condition", "v_branch": "branch"}.get(fam)


def point_key(p: Dict[str, Any]) -> str:
    return "\x1f".join(str(p.get(k)) for k in ("page", "file", "line", "column", "label", "hier"))


def _oid(*parts: Any) -> str:
    return "COV-" + hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:16]


def identity_of(ex: Dict[str, Any], design_files: Iterable[str]) -> Dict[str, Any]:
    """What must match for two runs' points to be merged: RTL bytes, tool version, instrumentation."""
    want = set(design_files)
    return {"rtl": sorted((p, h) for p, h in ex["sources"].items() if p in want),
            "tool": ex["tools"].get("verilator"), "adapter": ADAPTER_VERSION,
            "instrumentation": "verilator --coverage"}


def read_execution(ex: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]], Optional[str]]:
    """(integrity, points, problem) for one execution's coverage.dat, hash-checked against its record."""
    want = ex["outputs"].get("coverage.dat")
    if want is None:
        return "MISSING_REPORT", [], "the record lists no coverage.dat"
    f = Path(ex["work"] or "") / "coverage.dat"
    if not f.is_file():
        return "MISSING_REPORT", [], "coverage.dat is not in the execution's work directory"
    data = f.read_bytes()
    if M.sha256_bytes(data) != want:
        return "HASH_MISMATCH", [], "coverage.dat no longer matches the sealed record"
    try:
        return "VALID", parse_coverage_dat(data), None
    except CoverageError as exc:
        return "MALFORMED", [], str(exc)


def observations(idx: Dict[str, Any], design_files: List[str], module_of_file: Dict[str, List[str]],
                 objectives_of_module: Dict[str, List[str]]) -> Dict[str, Any]:
    """Normalized observations for every execution that carries coverage, plus integrity findings.

    ``design_files``: the RTL files of the design (testbench points are kept but marked).
    """
    findings: List[Dict[str, Any]] = []
    groups: Dict[str, Dict[str, Any]] = {}
    seen_digests: Dict[str, str] = {}
    for eid, ex in sorted(idx["executions"].items()):
        cfg = ex.get("config") or {}
        if cfg.get("kind") != "verilator_run" or not (cfg.get("args") or {}).get("coverage"):
            continue
        integ, pts, why = read_execution(ex)
        if integ != "VALID":
            findings.append({"execution_id": eid, "integrity": integ, "problem": why})
            continue
        d = ex["outputs"]["coverage.dat"]
        if d in seen_digests:
            findings.append({"execution_id": eid, "integrity": "DUPLICATE",
                             "problem": f"same coverage.dat bytes as {seen_digests[d]}; counted once"})
            continue
        seen_digests[d] = eid
        ident = identity_of(ex, design_files)
        gk = hashlib.sha256(json.dumps(ident, sort_keys=True).encode()).hexdigest()[:16]
        g = groups.setdefault(gk, {"identity": ident, "executions": [], "points": {}, "raw": []})
        g["executions"].append(eid)
        g["raw"].append({"execution_id": eid, "path": "coverage.dat", "sha256": d, "campaign_id": ex["campaign_id"],
                         "revision": ex["revision"], "ended_at": ex.get("ended_at")})
        for p in pts:
            k = point_key(p)
            q = g["points"].setdefault(k, dict(p, count=0, hit_by=[]))
            q["count"] += p["count"]
            if p["count"] > 0:
                q["hit_by"].append(eid)
    obs: List[Dict[str, Any]] = []
    uncovered: List[Dict[str, Any]] = []
    for gk, g in sorted(groups.items()):
        per: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        for p in g["points"].values():
            t = point_type(p)
            if t is None or not p.get("module"):
                continue
            per.setdefault((p["module"], t), []).append(p)
        rtl = dict(g["identity"]["rtl"])
        for (mod, t), ps in sorted(per.items()):
            files = sorted({p["file"] for p in ps if p.get("file")})
            role = "design" if any(f in design_files for f in files) else "testbench"
            if role == "design" and not any(mod in (module_of_file.get(f) or []) for f in files):
                findings.append({"module": mod, "integrity": "NO_MODULE_MAPPING",
                                 "problem": f"points name module {mod} but its file does not declare it"})
            hit = sum(1 for p in ps if p["count"] > 0)
            o = {"schema": SCHEMA, "observation_id": _oid(gk, mod, t), "identity_group": gk,
                 "campaign_ids": sorted({r["campaign_id"] for r in g["raw"]}),
                 "execution_ids": sorted(g["executions"]),
                 "design_revisions": sorted({json.dumps(r["revision"], sort_keys=True) for r in g["raw"]}),
                 "rtl_source_hashes": {f: rtl.get(f) for f in files if f in rtl},
                 "tool": "verilator", "tool_version": g["identity"]["tool"], "adapter": "verilator_coverage_dat",
                 "adapter_version": ADAPTER_VERSION, "coverage_type": t, "scope": "module", "module": mod,
                 "module_role": role, "objectives": sorted(objectives_of_module.get(mod) or []),
                 "numerator": hit, "denominator": len(ps), "unit": f"verilator {t} points",
                 "percentage": round(100.0 * hit / len(ps), 2) if ps else None,
                 "raw": g["raw"], "collected_at": max((r.get("ended_at") or "") for r in g["raw"]) or None,
                 "integrity": "VALID" if ps else "INCOMPLETE_DENOMINATOR", "measured": True}
            obs.append(o)
            if role == "design":
                for p in sorted(ps, key=lambda p: (p.get("file") or "", p.get("line") or 0, p.get("label") or "")):
                    if p["count"] == 0:
                        uncovered.append({"observation_id": o["observation_id"], "module": mod, "coverage_type": t,
                                          "file": p.get("file"), "line": p.get("line"), "label": p.get("label"),
                                          "hier": p.get("hier"), "explanation": explain_uncovered(p, t)})
    return {"observations": obs, "uncovered": uncovered, "findings": findings,
            "groups": {k: {"identity": g["identity"], "executions": g["executions"]} for k, g in groups.items()}}


def explain_uncovered(p: Dict[str, Any], t: str) -> Dict[str, str]:
    """A likely explanation for a point with no hits.  Inferred from the point's own label only."""
    lab = (p.get("label") or "").lower()
    if t in ("line", "branch") and lab.startswith("default"):
        return {"class": "potentially_unreachable", "basis": "inferred",
                "why": "a default arm; reachable only if the case expression can take an unlisted value"}
    if t == "toggle":
        return {"class": "insufficient_stimulus_or_constant", "basis": "inferred",
                "why": "a bit that never changed in the recorded runs (stimulus, or a constant in this configuration)"}
    return {"class": "missing_stimulus_or_unknown", "basis": "inferred",
            "why": "no recorded run reached this point; missing stimulus, configuration, or unreachable logic"}


def availability(modules: List[str], obs: List[Dict[str, Any]]) -> Dict[str, Dict[str, str]]:
    """module -> coverage type -> MEASURED | NOT_MEASURED."""
    have = {(o["module"], o["coverage_type"]) for o in obs if o.get("measured") and o["integrity"] == "VALID"}
    return {m: {t: "MEASURED" if (m, t) in have else "NOT_MEASURED" for t in TYPES} for m in sorted(modules)}


def compare(old: List[Dict[str, Any]], new: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Per (module, type): the change between two sets of observations.  Only compared when the unit and
    the instrumentation match and the denominators are equal; otherwise the pair is NOT_COMPARABLE."""
    key = lambda o: (o["module"], o["coverage_type"])  # noqa: E731
    a = {key(o): o for o in old}
    b = {key(o): o for o in new}
    out = []
    for k in sorted(set(a) | set(b)):
        x, y = a.get(k), b.get(k)
        row = {"module": k[0], "coverage_type": k[1], "old": x and x["observation_id"], "new": y and y["observation_id"]}
        if x is None:
            row["change"] = "NEWLY_MEASURED"
        elif y is None:
            row["change"] = "NO_LONGER_MEASURED"
        elif (x["unit"], x["tool_version"], x["adapter_version"]) != (y["unit"], y["tool_version"], y["adapter_version"]):
            row["change"], row["why"] = "NOT_COMPARABLE", "tool, unit or adapter differs"
        elif x["denominator"] != y["denominator"]:
            row["change"], row["why"] = "NOT_COMPARABLE", (f"denominator {x['denominator']} -> {y['denominator']}: "
                                                           "the design or instrumentation changed")
        else:
            d = y["numerator"] - x["numerator"]
            row["change"] = "REGRESSED" if d < 0 else ("IMPROVED" if d > 0 else "UNCHANGED")
            row["delta_points"] = d
        out.append(row)
    return out
