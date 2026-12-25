"""One normalized result model for every tool, without losing what each tool said.

``normalize(rec, work, row)`` turns one stage's sealed record (and the
scheduler's row for it) into one or more results.  A result keeps the
tool-specific detail under ``tool_specific`` and a pointer to the raw file it
was read from (``raw``: path and sha256 from the record), so the normalized
form can always be checked against the original.

Classifications (none is collapsed into another):

    PASS          the check ran and found nothing wrong at its strength
    FAIL          the check ran and found a mismatch or a counterexample
    ERROR         the tool or driver ended without a verdict
    TIMEOUT       killed at the stage's timeout
    CANCELLED     never started: the campaign was cancelled
    SKIPPED       the tool reported the test as skipped
    NOT_RUN       never started: a prerequisite failed, or the tool is missing
    INCONCLUSIVE  ran, but its own output does not settle the check
    UNPROVEN      a proof was attempted and did not close (base case held)
    INVALID       the output contradicts the exit status, or the record is broken
    INCOMPLETE    the expected output is missing or unreadable

``strength`` says what a PASS is worth: ``build`` (compiled, no check),
``sampled`` (random vectors), ``directed`` (a fixed vector list),
``bounded`` (BMC to a depth: no counterexample within it), ``exhaustive``
(an unbounded proof: base case and induction).
"""
from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional

from ava_evidence import manifest as M

from . import stages as ST

CLASSES = ("PASS", "FAIL", "ERROR", "TIMEOUT", "CANCELLED", "SKIPPED", "NOT_RUN", "INCONCLUSIVE",
           "UNPROVEN", "INVALID", "INCOMPLETE")
VERDICTS = ("PASS", "FAIL")
SIM_LINE = re.compile(r"^SIM_RESULT (PASS|FAIL) n=(\d+) fails=(\d+)\s*$", re.M)
SIM_MISMATCH = re.compile(r"MISMATCH op=(\d+) a=([0-9a-f]{8}) b=([0-9a-f]{8})")
COCOTB_MISMATCH = re.compile(r"MISMATCH (\w+) op=(\d+) a=([0-9a-f]{8}) b=([0-9a-f]{8})")
SCHEMA = "ava-vcampaign-result/1.0"


def _art(rec: Dict[str, Any], path: str) -> Optional[Dict[str, Any]]:
    for a in rec.get("artifacts") or []:
        if a.get("path") == path and a.get("base", "run") == "run":
            return a
    return None


def _read(rec: Dict[str, Any], work: Optional[Path], path: str) -> Optional[str]:
    """The file's text, only if its bytes still match the record."""
    a = _art(rec, path)
    if a is None or work is None or not a.get("sha256"):
        return None
    f = Path(work) / path
    if not f.is_file() or M.sha256_file(f) != a["sha256"]:
        return None
    return f.read_text(encoding="utf-8", errors="replace")


def design_digest(rec: Dict[str, Any], spec_stage: Dict[str, Any], spec: Dict[str, Any]) -> str:
    """What was checked: the design's own RTL bytes (spec.design.sources, as the record hashed them)
    and the design parameters.  Testbenches and harnesses are left out, so a simulation and a formal
    check of the same RTL land in the same group."""
    want = set(spec["design"].get("sources") or [])
    srcs = sorted((a.get("path"), a.get("sha256")) for a in rec.get("artifacts") or []
                  if a.get("role") == "source" and a.get("base") == "repo" and a.get("path") in want)
    args = spec_stage.get("args") or {}
    params = {k: int(v) for k, v in {**(args.get("params") or {}), **(args.get("defines") or {})}.items()
              if k in (spec["design"].get("params") or {})}
    return hashlib.sha256(json.dumps({"rtl": srcs, "params": params}, sort_keys=True).encode()).hexdigest()


def design_of(rec: Optional[Dict[str, Any]], stage: Dict[str, Any], spec: Dict[str, Any],
              records: Optional[Dict[str, Dict[str, Any]]] = None) -> Optional[str]:
    """A stage that runs what an earlier stage built checks that build's design: follow the lineage."""
    if not rec:
        return None
    if ST.KINDS[stage["kind"]]["consumes"]:
        by_id = {s["id"]: s for s in spec["stages"]}
        for up in (rec.get("lineage") or {}).get("upstream") or []:
            u = (records or {}).get(up.get("execution_id"))
            if u and u.get("record_digest") == up.get("record_digest") and up.get("stage") in by_id:
                return design_digest(u, by_id[up["stage"]], spec)
        return None
    return design_digest(rec, stage, spec)


_RECORDS: Dict[str, Dict[str, Any]] = {}


def _base(rec: Optional[Dict[str, Any]], stage: Dict[str, Any], cid: str, item: str, cls: str,
          spec: Dict[str, Any]) -> Dict[str, Any]:
    ex = (rec or {}).get("execution") or {}
    src = (rec or {}).get("source") or {}
    tools = [t for t in (rec or {}).get("tools") or [] if t.get("name") != "python"]
    eid = (rec or {}).get("execution_id")
    return {
        "schema": SCHEMA, "result_id": f"{eid or cid + ':' + stage['id']}#{item}",
        "campaign_id": cid, "execution_id": eid, "stage": stage["id"], "kind": stage["kind"],
        "role": ST.KINDS[stage["kind"]]["role"], "check": stage.get("check"), "item": item,
        "objectives": list(stage.get("objectives") or []),
        "tools": [{"name": t.get("name"), "version": t.get("version")} for t in tools],
        "adapter": ((rec or {}).get("test") or {}).get("config", {}).get("adapter"),
        "design": spec["design"]["name"], "design_digest": design_of(rec, stage, spec, _RECORDS),
        "revision": {"commit": src.get("commit"), "dirty": src.get("dirty")},
        "config_sha256": ((rec or {}).get("test") or {}).get("config_sha256"),
        "seed": (rec or {}).get("seed"), "exit_status": ex.get("exit_status"),
        "started_at": ex.get("started_at"), "ended_at": ex.get("ended_at"), "runtime_s": ex.get("duration_s"),
        "record_digest": (rec or {}).get("record_digest"),
        "classification": cls, "strength": None, "reason": "", "raw": [], "tool_specific": {},
        "failure_signatures": [],
    }


def _raw(rec: Dict[str, Any], *paths: str) -> List[Dict[str, Any]]:
    out = []
    for p in paths:
        a = _art(rec, p)
        if a is not None:
            out.append({"path": p, "sha256": a.get("sha256"), "role": a.get("role")})
    return out


def _sig(check: Optional[str], a_hex: str) -> str:
    """A failure signature: which check failed, at which ``a`` operand."""
    return hashlib.sha256(f"{check}|a={a_hex}".encode()).hexdigest()[:12]


def not_run(stage: Dict[str, Any], cid: str, spec: Dict[str, Any], row: Dict[str, Any]) -> Dict[str, Any]:
    cls = {"blocked": "NOT_RUN", "cancelled": "CANCELLED"}.get(row.get("outcome"), "NOT_RUN")
    r = _base(None, stage, cid, "stage", cls, spec)
    r["reason"] = row.get("reason") or row.get("outcome") or "not run"
    return r


def normalize(rec: Dict[str, Any], work: Optional[Path], stage: Dict[str, Any], spec: Dict[str, Any],
              records: Optional[Dict[str, Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """``records``: the campaign's records by execution id, to follow a run stage back to its build."""
    _RECORDS.clear()
    _RECORDS.update(records or {})
    cid = rec.get("campaign_id") or ""
    ex = rec.get("execution") or {}
    if rec.get("record_digest") != M.record_digest(rec):
        r = _base(rec, stage, cid, "stage", "INVALID", spec)
        r["reason"] = "the record does not match its digest"
        return [r]
    err = ex.get("error")
    if ex.get("exit_status") is None:
        cls = "TIMEOUT" if err == "timeout" else ("NOT_RUN" if str(err).startswith("tool unavailable") else "ERROR")
        r = _base(rec, stage, cid, "stage", cls, spec)
        r["reason"] = str(err or "no exit status")
        return [r]
    oc = ex.get("outcome")
    kind = stage["kind"]
    role = ST.KINDS[kind]["role"]
    if role == "build":
        cls = {"pass": "PASS", "fail": "FAIL"}.get(oc, "ERROR")
        r = _base(rec, stage, cid, "build", cls, spec)
        r["strength"] = "build"
        r["raw"] = _raw(rec, f".evidence_logs/{rec['execution_id']}/stdout.txt",
                        f".evidence_logs/{rec['execution_id']}/stderr.txt")
        r["reason"] = "compiled" if cls == "PASS" else f"build exit {ex.get('exit_status')}"
        out_missing = [a["path"] for a in rec.get("artifacts") or []
                       if a.get("role") == "output" and a.get("required") and not a.get("sha256")]
        if cls == "PASS" and out_missing:
            r["classification"], r["reason"] = "INVALID", f"exit 0 but outputs missing: {out_missing}"
        return [r]
    if kind in ("verilator_run", "icarus_run"):
        return [_norm_sim(rec, work, stage, spec, cid, oc)]
    if kind == "cocotb_test":
        return _norm_cocotb(rec, work, stage, spec, cid, oc)
    if kind == "formal":
        return [_norm_formal(rec, work, stage, spec, cid, oc)]
    r = _base(rec, stage, cid, "stage", "INCONCLUSIVE", spec)
    r["reason"] = f"no normalizer for {kind}"
    return [r]


def _consistent(r: Dict[str, Any], oc: Optional[str]) -> Dict[str, Any]:
    """The tool's own output decided ``classification``; flag a disagreeing exit status."""
    want = {"PASS": "pass", "FAIL": "fail"}.get(r["classification"])
    if want and oc != want:
        r["tool_specific"]["exit_outcome"] = oc
        r["reason"] = f"tool output says {r['classification']} but the exit status says {oc}"
        r["classification"] = "INVALID"
    return r


def _norm_sim(rec, work, stage, spec, cid, oc) -> Dict[str, Any]:
    r = _base(rec, stage, cid, "testbench", "INCOMPLETE", spec)
    r["raw"] = _raw(rec, "sim.log")
    r["strength"] = "sampled"
    text = _read(rec, work, "sim.log")
    if text is None:
        r["reason"] = "sim.log missing or changed since the record was sealed"
        return r
    hits = SIM_LINE.findall(text)
    if len(hits) != 1:
        r["reason"] = f"{len(hits)} SIM_RESULT lines in sim.log (expected 1)"
        return r
    verdict, n, fails = hits[0][0], int(hits[0][1]), int(hits[0][2])
    if n == 0:      # the testbench compared nothing: no verdict either way (#257)
        r["tool_specific"] = {"vectors": 0, "fails": fails, "result_line": f"SIM_RESULT {verdict} n=0 fails={fails}"}
        r["reason"] = "the testbench checked 0 vectors"
        return r
    r["classification"] = "PASS" if verdict == "PASS" and fails == 0 else "FAIL"
    r["tool_specific"] = {"vectors": n, "fails": fails, "result_line": f"SIM_RESULT {verdict} n={n} fails={fails}"}
    r["failure_signatures"] = sorted({_sig(stage.get("check"), m[1]) for m in SIM_MISMATCH.findall(text)})
    r["tool_specific"]["mismatch_a"] = sorted({m[1] for m in SIM_MISMATCH.findall(text)})
    r["reason"] = f"{n} random vectors, {fails} mismatches"
    return _consistent(r, oc)


def _norm_cocotb(rec, work, stage, spec, cid, oc) -> List[Dict[str, Any]]:
    text = _read(rec, work, "results.xml")
    log = _read(rec, work, f".evidence_logs/{rec['execution_id']}/stdout.txt") or ""
    if text is None:
        r = _base(rec, stage, cid, "suite", "INCOMPLETE", spec)
        r["reason"] = "results.xml missing or changed since the record was sealed"
        r["raw"] = _raw(rec, "results.xml")
        if oc == "pass":
            r["classification"], r["reason"] = "INVALID", "exit status says pass but results.xml is missing"
        return [r]
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        r = _base(rec, stage, cid, "suite", "INVALID" if oc == "pass" else "INCOMPLETE", spec)
        r["reason"] = f"results.xml does not parse: {exc}"
        return [r]
    cases = list(root.iter("testcase"))
    if not cases:
        r = _base(rec, stage, cid, "suite", "INVALID" if oc == "pass" else "INCOMPLETE", spec)
        r["reason"] = "results.xml lists no test"
        return [r]
    out = []
    any_fail = False
    for c in cases:
        name = c.get("name") or "?"
        cls = "FAIL" if (c.find("failure") is not None or c.find("error") is not None) else (
            "SKIPPED" if c.find("skipped") is not None else "PASS")
        any_fail |= cls == "FAIL"
        r = _base(rec, stage, cid, f"test:{name}", cls, spec)
        r["raw"] = _raw(rec, "results.xml")
        r["strength"] = "directed" if "corner" in name else "sampled"
        mism = [m for m in COCOTB_MISMATCH.findall(log) if m[0] == name]
        r["tool_specific"] = {"testcase": name, "classname": c.get("classname"), "sim_time_ns": c.get("sim_time_ns"),
                              "mismatch_a": sorted({m[2] for m in mism})}
        r["failure_signatures"] = sorted({_sig(stage.get("check"), m[2]) for m in mism})
        r["reason"] = "cocotb testcase " + cls.lower()
        out.append(r)
    suite_oc = "fail" if any_fail else "pass"
    if oc != suite_oc:
        for r in out:
            r["tool_specific"]["exit_outcome"] = oc
            r["classification"] = "INVALID"
            r["reason"] = f"results.xml says {suite_oc} but the exit status says {oc}"
    return out


def _norm_formal(rec, work, stage, spec, cid, oc) -> Dict[str, Any]:
    a = stage.get("args") or {}
    r = _base(rec, stage, cid, "assertions", "INCOMPLETE", spec)
    r["raw"] = _raw(rec, "formal_result.json", "bmc.log", "induction.log", "cex.vcd")
    text = _read(rec, work, "formal_result.json")
    if text is None:
        r["reason"] = "formal_result.json missing or changed since the record was sealed"
        return r
    try:
        fr = json.loads(text)
    except ValueError:
        r["classification"], r["reason"] = "INVALID", "formal_result.json does not parse"
        return r
    st = fr.get("status")
    r["tool_specific"] = {"status": st, "mode": fr.get("mode"), "depth": fr.get("depth"), "solver": fr.get("solver")}
    bmc = _read(rec, work, "bmc.log") or ""
    failed = re.findall(r"Assert failed in (\S+): (\S+)", bmc)
    r["tool_specific"]["failed_assertions"] = sorted({f"{m}:{loc}" for m, loc in failed})
    if st == "PROVEN":
        r["classification"], r["strength"] = "PASS", "exhaustive"
        r["reason"] = f"base case to depth {fr.get('depth')} and induction both passed"
    elif st == "PASS":
        r["classification"], r["strength"] = "PASS", "bounded"
        r["reason"] = f"no assertion fails within {fr.get('depth')} steps; nothing is claimed beyond that depth"
    elif st == "FAIL":
        r["classification"], r["strength"] = "FAIL", "bounded"
        cex = _read(rec, work, "cex.vcd")
        vals = vcd_values(cex) if cex else {}
        r["tool_specific"]["counterexample"] = vals
        if "a" in vals:
            r["failure_signatures"] = [_sig(stage.get("check"), vals["a"])]
        r["reason"] = "counterexample found" + (f" at a={vals['a']}" if "a" in vals else "")
    elif st == "UNPROVEN":
        r["classification"], r["strength"] = "UNPROVEN", "bounded"
        r["reason"] = "base case passed, induction did not close: neither proved nor refuted"
    else:
        r["classification"], r["reason"] = "ERROR", f"formal driver status {st!r}"
    if r["classification"] in VERDICTS:
        return _consistent(r, oc)
    return r


def vcd_values(text: str, names=("op", "a", "b")) -> Dict[str, str]:
    """First values of the named top-level signals in a counterexample VCD, as 8-digit hex."""
    ids: Dict[str, str] = {}
    scope: List[str] = []
    for line in text.splitlines():
        t = line.split()
        if not t:
            continue
        if t[0] == "$scope" and len(t) > 2:
            scope.append(t[2])
        elif t[0] == "$upscope":
            scope.pop() if scope else None
        elif t[0] == "$var" and len(t) >= 5 and len(scope) == 1 and t[4] in names:
            ids.setdefault(t[3], t[4])
    out: Dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("b") and " " in line:
            val, ident = line[1:].split(" ", 1)
            nm = ids.get(ident)
            if nm and nm not in out and set(val) <= {"0", "1"}:
                out[nm] = f"{int(val, 2):08x}"
        elif len(line) >= 2 and line[0] in "01" and line[1:] in ids and ids[line[1:]] not in out:
            out[ids[line[1:]]] = f"{int(line[0]):08x}"
    return out
