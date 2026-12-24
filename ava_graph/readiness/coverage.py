"""Coverage adapters and the normalized coverage observation.

Only a tool's own coverage output becomes an observation.  Nothing is inferred from a
test's name, from the source, or from a passing run.  A metric that no adapter
measured is reported ``NOT_MEASURED`` (never 0 and never 100).

Adapters (``ADAPTERS``; the table in EDA_COVERAGE_ADAPTER_MATRIX.md is this table):

``verilator_coverage_dat``  ``coverage.dat`` written by a ``--coverage`` Verilator binary (the build
                            links drivers/vl_cov_main.cpp, which writes it).  Each point is one line
                            ``C '<key\\x02value\\x01...>' <count>``.  Pages (Verilator 5.020):
                            ``v_line/<module>`` (statement-block points: line coverage),
                            ``v_branch/<module>`` (if/else arms: branch coverage),
                            ``v_toggle/<module>`` (toggle), ``v_user/<module>`` (``cover property``:
                            functional coverage), ``v_expr/<module>`` (expression terms, newer
                            Verilator only: condition coverage).  Anything else is kept raw and not
                            counted.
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
INTEGRITY = ("VALID", "MISSING_REPORT", "MALFORMED", "HASH_MISMATCH", "DUPLICATE", "REVISION_MISMATCH",
             "INCOMPLETE_DENOMINATOR", "TOOL_VERSION_MISMATCH", "NO_MODULE_MAPPING", "STALE")

ADAPTERS: Dict[str, Dict[str, Any]] = {
    "verilator_coverage_dat": {
        "tool": "verilator", "stage_kinds": ["verilator_run"], "artifact": "coverage.dat",
        "measures": {"line": "v_line points (statement blocks)",
                     "branch": "v_branch points (if/else arms)",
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
    """Verilator 5.020 pages: v_line (block points, labels block/elsif/...), v_branch (if/else arms),
    v_toggle, v_user (cover), v_expr (expression terms, newer Verilator only)."""
    return {"v_line": "line", "v_branch": "branch", "v_toggle": "toggle", "v_user": "functional",
            "v_expr": "condition"}.get(p["family"])


def normalize_points(pts: List[Dict[str, Any]], known_files: Iterable[str], known_modules: Iterable[str]) -> None:
    """In place: an absolute ``f`` (Verilator writes the path it was given) becomes the repository path it
    ends with; a parameterised module name (``mc_fifo__W1c``) becomes the module it specialises, with the
    variant kept.  Points whose file or module cannot be matched keep their raw values."""
    files = sorted(set(known_files), key=len, reverse=True)
    mods = set(known_modules)
    for p in pts:
        f = p.get("file") or ""
        if f not in files:
            hit = next((k for k in files if f.endswith("/" + k)), None)
            if hit:
                p["raw_file"], p["file"] = f, hit
        m = p.get("module") or ""
        if m not in mods and "__" in m and m.split("__", 1)[0] in mods:
            p["variant"], p["module"] = m, m.split("__", 1)[0]


def point_key(p: Dict[str, Any]) -> str:
    """A point of the module's source, whichever instance hit it: file, line, column, page family, label.
    (Verilator keys points per instance; module coverage is the union over instances.)"""
    return "\x1f".join(str(p.get(k)) for k in ("family", "file", "line", "column", "label"))


def _oid(*parts: Any) -> str:
    return "COV-" + hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:16]


def sources_with_upstream(idx: Dict[str, Any], eid: str) -> Dict[str, Optional[str]]:
    """The repository files a run read, plus those its build (lineage upstream) read: a run stage reads
    only its driver; the RTL it simulates was read by the build that made its binary."""
    ex = idx["executions"][eid]
    out: Dict[str, Optional[str]] = {}
    for u in ex.get("upstream") or []:
        if u in idx["executions"]:
            out.update(idx["executions"][u]["sources"])
    out.update(ex["sources"])
    return out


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
                 objectives_of_module: Dict[str, List[str]], known_files: Optional[List[str]] = None,
                 known_modules: Optional[List[str]] = None) -> Dict[str, Any]:
    """Normalized observations, one per (module, coverage type, bytes of the module's file, tool version).

    Two runs are merged for a module only when they read that module's file with the same sha256 and
    used the same Verilator: that is the identity a module's coverage depends on.  A run of another
    testbench that also instantiates the module adds its hits; a run of another revision of the file
    lands in its own observation.
    """
    findings: List[Dict[str, Any]] = []
    buckets: Dict[Tuple[Any, ...], Dict[str, Any]] = {}
    seen_digests: Dict[str, str] = {}
    mods_known = (known_modules or []) + [m for ms in module_of_file.values() for m in ms]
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
        srcs = sources_with_upstream(idx, eid)
        normalize_points(pts, (known_files or []) + list(design_files) + sorted(srcs), mods_known)
        tool = ex["tools"].get("verilator")
        for p in pts:
            t = point_type(p)
            if t is None or not p.get("module"):
                continue
            fh = srcs.get(p.get("file"))
            if fh is None:
                findings.append({"execution_id": eid, "integrity": "REVISION_MISMATCH",
                                 "problem": f"point in {p.get('file')} which the run's records did not read"})
                continue
            key = (p["module"], t, p["file"], fh, tool)
            b = buckets.setdefault(key, {"points": {}, "raw": {}})
            q = b["points"].setdefault(point_key(p), dict(p, count=0, hit_by=[], instances=[]))
            q["count"] += p["count"]
            if p.get("hier") not in q["instances"]:
                q["instances"].append(p.get("hier"))
            if p["count"] > 0 and eid not in q["hit_by"]:
                q["hit_by"].append(eid)
            b["raw"][eid] = {"execution_id": eid, "path": "coverage.dat", "sha256": d, "campaign_id": ex["campaign_id"],
                             "revision": ex["revision"], "ended_at": ex.get("ended_at")}
    obs: List[Dict[str, Any]] = []
    uncovered: List[Dict[str, Any]] = []
    seen_findings = set()
    findings = [f for f in findings if not (json.dumps(f, sort_keys=True) in seen_findings or
                                             seen_findings.add(json.dumps(f, sort_keys=True)))]
    for (mod, t, f, fh, tool), b in sorted(buckets.items()):
        ps = list(b["points"].values())
        raw = [b["raw"][e] for e in sorted(b["raw"])]
        role = "design" if f in design_files else "testbench"
        if role == "design" and mod not in (module_of_file.get(f) or []):
            findings.append({"module": mod, "integrity": "NO_MODULE_MAPPING",
                             "problem": f"points name module {mod} but {f} does not declare it"})
        hit = sum(1 for p in ps if p["count"] > 0)
        o = {"schema": SCHEMA, "observation_id": _oid(mod, t, f, fh, tool), "identity": {"file": f, "sha256": fh,
             "tool_version": tool, "instrumentation": "verilator --coverage", "adapter": ADAPTER_VERSION},
             "campaign_ids": sorted({r["campaign_id"] for r in raw}), "execution_ids": [r["execution_id"] for r in raw],
             "design_revisions": sorted({json.dumps(r["revision"], sort_keys=True) for r in raw}),
             "rtl_source_hashes": {f: fh}, "tool": "verilator", "tool_version": tool,
             "adapter": "verilator_coverage_dat", "adapter_version": ADAPTER_VERSION, "coverage_type": t,
             "scope": "module", "module": mod, "module_role": role,
             "objectives": sorted(objectives_of_module.get(mod) or []), "numerator": hit, "denominator": len(ps),
             "unit": f"verilator {t} points", "percentage": round(100.0 * hit / len(ps), 2) if ps else None,
             "instances": sorted({i for p in ps for i in p["instances"] if i}),
             "raw": raw, "collected_at": max((r.get("ended_at") or "") for r in raw) or None,
             "integrity": "VALID" if ps else "INCOMPLETE_DENOMINATOR", "measured": True}
        obs.append(o)
        if role == "design":
            for p in sorted(ps, key=lambda p: (p.get("line") or 0, p.get("label") or "", str(p.get("column")))):
                if p["count"] == 0:
                    uncovered.append({"observation_id": o["observation_id"], "module": mod, "coverage_type": t,
                                      "file": f, "line": p.get("line"), "label": p.get("label"),
                                      "instances": p["instances"], "explanation": explain_uncovered(p, t)})
    return {"observations": obs, "uncovered": uncovered, "findings": findings}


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
    """module -> coverage type -> MEASURED | NO_POINTS | NOT_MEASURED.

    NO_POINTS: the module was instrumented in a valid run (it has points of some type) but Verilator
    emitted no point of this type for it (for example no if/else arm: no branch points).  That is a fact
    about the module's text, not a zero."""
    ok = [o for o in obs if o.get("measured") and o["integrity"] == "VALID"]
    have = {(o["module"], o["coverage_type"]) for o in ok}
    inst = {o["module"] for o in ok}
    return {m: {t: "MEASURED" if (m, t) in have else ("NO_POINTS" if m in inst and t in
                                                       ("line", "branch", "toggle") else "NOT_MEASURED")
                for t in TYPES} for m in sorted(modules)}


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
