"""Deterministic cross-tool correlation and explicit conflict records.

Rules (each one is a function of the normalized results, nothing else):

C1 same check, same design digest, both verdicts present   -> conflict
   type by what disagrees:
     SIM_PASS_FORMAL_CEX      a simulation PASS beside a formal counterexample
     TESTBENCH_DISAGREEMENT   two simulation results (tests or testbenches) disagree
     TOOL_VERSION_DISAGREEMENT  the same stage kind at different tool versions disagrees
     NONDETERMINISTIC         the same kind, tool version and config disagree
C2 a stage whose tool output and exit status disagree, or whose evidence
   VOE could not back (INVALID / INCOMPLETE beside a pass exit)   -> conflict EVIDENCE_DISAGREES
C3 a FAIL or ERROR at a build stage                              -> conflict-free note
   NO_VERIFICATION_REACHED on every downstream result (the design was never checked)
C4 the same failure signature (check + failing ``a`` operand) in results from
   different stages                                               -> correlation SHARED_FAILURE_INPUT
C5 PASS results of the same check and design digest from different tools
                                                                  -> correlation AGREES, with what
   the two runs share (same RTL bytes, same testbench), so agreement is never read as independence
C6 across campaigns: the same check, PASS at one design digest and FAIL at
   another                                                        -> correlation REGRESSION_CANDIDATE
   (the PASS ran first) or FIX_CANDIDATE (the FAIL ran first),
   naming what differs (RTL hashes, parameters, revision).  It says where to look, not why.

Strengths follow the graph's vocabulary: C1, C2, C3, C5 are ``derived``
(computed from recorded results); C4 and C6 are ``inferred`` and carry a score,
supporting and contradicting observations, and their limits.
"""
from __future__ import annotations

import hashlib
from itertools import combinations
from typing import Any, Dict, List, Sequence

from . import normalize as N

SIM_KINDS = ("verilator_run", "icarus_run", "cocotb_test")


def _cid(kind: str, ids: Sequence[str]) -> str:
    return kind + ":" + hashlib.sha256("|".join(sorted(ids)).encode()).hexdigest()[:16]


def _ver(r: Dict[str, Any]) -> str:
    return ";".join(f"{t['name']}={t['version']}" for t in sorted(r["tools"], key=lambda t: t["name"]))


def _shared(a: Dict[str, Any], b: Dict[str, Any]) -> List[str]:
    out = []
    if a.get("design_digest") and a["design_digest"] == b.get("design_digest"):
        out.append("same RTL bytes and parameters")
    tb = lambda r: (r.get("tool_specific") or {}).get("testbench") or (  # noqa: E731
        "sim/tb_alu.sv" if r["kind"] in ("verilator_run", "icarus_run") else r["kind"])
    if tb(a) == tb(b):
        out.append(f"same testbench and golden model ({tb(a)})")
    names_a = {t["name"] for t in a["tools"]}
    if names_a & {t["name"] for t in b["tools"]}:
        out.append("share a tool: " + ", ".join(sorted(names_a & {t["name"] for t in b["tools"]})))
    return out


def conflicts(results: List[Dict[str, Any]], assessments: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    groups: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in results:
        if r["classification"] in N.VERDICTS and r.get("check") and r.get("design_digest"):
            groups.setdefault((r["check"], r["design_digest"]), []).append(r)
    for (check, dd), rs in sorted(groups.items()):
        passes = [r for r in rs if r["classification"] == "PASS"]
        fails = [r for r in rs if r["classification"] == "FAIL"]
        if not passes or not fails:
            continue
        sim_pass = [r for r in passes if r["kind"] in SIM_KINDS]
        sim_fail = [r for r in fails if r["kind"] in SIM_KINDS]
        formal_fail = [r for r in fails if r["kind"] == "formal"]
        formal_pass = [r for r in passes if r["kind"] == "formal"]
        found: List[tuple] = []
        if sim_pass and formal_fail:
            found.append(("SIM_PASS_FORMAL_CEX", sim_pass, formal_fail,
                          "simulation sampled the input space and found nothing; the formal check covered it "
                          "and found a counterexample.  The two are not logically inconsistent (a sample can "
                          "miss a point), but the objective cannot be claimed met while the counterexample stands"))
        if formal_pass and sim_fail:
            found.append(("FORMAL_PASS_SIM_FAIL", formal_pass, sim_fail,
                          "a formal pass beside a simulation failure on the same design: the property, the "
                          "testbench's golden model or the formal bound does not cover what the test checks"))
        if sim_pass and sim_fail:
            kinds = {r["kind"] for r in sim_pass + sim_fail}
            vers = {_ver(r) for r in sim_pass + sim_fail}
            cfgs = {r.get("config_sha256") for r in sim_pass + sim_fail}
            items = {r["item"] for r in sim_pass + sim_fail}
            if len(kinds) == 1 and len(vers) > 1:
                typ, why = "TOOL_VERSION_DISAGREEMENT", "the same stage kind at different tool versions disagrees"
            elif len(kinds) == 1 and len(vers) == 1 and len(cfgs) == 1 and len(items) == 1:
                typ, why = "NONDETERMINISTIC", "the same tool, version, configuration and test gave both verdicts"
            else:
                typ = "TESTBENCH_DISAGREEMENT"
                why = ("simulation results on the same design disagree; one stimulus set reached a failing "
                       "input the other did not, or one testbench or golden model is wrong")
            found.append((typ, sim_pass, sim_fail, why))
        if not found:
            found.append(("RESULTS_DISAGREE", passes, fails,
                          "results of the same check on the same design disagree"))
        for typ, ps, fs, why in found:
            out.append({"conflict_id": _cid(typ, [r["result_id"] for r in ps + fs]), "type": typ, "check": check,
                        "design_digest": dd, "pass": sorted(r["result_id"] for r in ps),
                        "fail": sorted(r["result_id"] for r in fs), "strength": "derived",
                        "resolved": False, "explanation": why,
                        "resolution": "not resolved by choosing a side: the FAIL is kept, and the campaign "
                                      "assessment marks the objective CONFLICTED"})
    for r in results:  # C2
        a = assessments.get(r.get("execution_id") or "", {})
        exit_pass = r.get("exit_status") == 0
        if r["classification"] == "INVALID" or (exit_pass and a.get("overall") in ("INVALID", "INCOMPLETE")):
            out.append({"conflict_id": _cid("EVIDENCE_DISAGREES", [r["result_id"]]), "type": "EVIDENCE_DISAGREES",
                        "check": r.get("check"), "design_digest": r.get("design_digest"),
                        "pass": [], "fail": [], "results": [r["result_id"]], "strength": "derived",
                        "resolved": False,
                        "explanation": f"{r['reason'] or 'the evidence does not back the tool'}; trust "
                                       f"{a.get('overall')} ({a.get('rule')})",
                        "resolution": "the result does not count toward any objective"})
    return out


def no_verification(results: List[Dict[str, Any]], spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    """C3: results downstream of a build that did not pass were never a check of the design."""
    by_stage = {s["id"]: s for s in spec["stages"]}
    bad_build = {r["stage"] for r in results if r["role"] == "build" and r["classification"] != "PASS"}
    notes = []
    for r in results:
        st = by_stage[r["stage"]]
        ups = set(st.get("requires") or [])
        if ups & bad_build:
            notes.append({"result_id": r["result_id"], "type": "NO_VERIFICATION_REACHED",
                          "builds": sorted(ups & bad_build),
                          "explanation": "a build this stage needs did not pass, so the design was never "
                                         "checked here; this is not a design failure"})
    return notes


def correlations(results: List[Dict[str, Any]], history: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    sig_map: Dict[str, List[Dict[str, Any]]] = {}
    for r in results:
        for s in r.get("failure_signatures") or []:
            sig_map.setdefault(s, []).append(r)
    for sig, rs in sorted(sig_map.items()):
        stages = sorted({r["stage"] for r in rs})
        if len(stages) < 2:
            continue
        same_check = [r for r in results if r.get("check") == rs[0].get("check")
                      and r["classification"] == "FAIL"]
        support = [r["result_id"] for r in rs]
        contra = [r["result_id"] for r in same_check if r["result_id"] not in support]
        out.append({"correlation_id": _cid("SHARED_FAILURE_INPUT", support), "type": "SHARED_FAILURE_INPUT",
                    "signature": sig, "results": sorted(support), "stages": stages,
                    "kinds": sorted({r["kind"] for r in rs}), "strength": "inferred", "confirmed": False,
                    "score": round(len(support) / max(1, len(support) + len(contra)), 3),
                    "supporting": sorted(support), "contradicting": sorted(contra),
                    "limits": "the same failing operand in different tools points to one defect location; "
                              "it does not show that one defect causes both (two defects could share it)"})
    groups: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in results:
        if r["classification"] == "PASS" and r.get("check") and r.get("design_digest") and r["role"] != "build":
            groups.setdefault((r["check"], r["design_digest"]), []).append(r)
    for (check, dd), rs in sorted(groups.items()):
        for a, b in combinations(sorted(rs, key=lambda r: r["result_id"]), 2):
            if {t["name"] for t in a["tools"]} == {t["name"] for t in b["tools"]} and a["stage"] == b["stage"]:
                continue
            if _ver(a) == _ver(b):
                continue
            out.append({"correlation_id": _cid("AGREES", [a["result_id"], b["result_id"]]), "type": "AGREES",
                        "check": check, "results": [a["result_id"], b["result_id"]], "strength": "derived",
                        "confirmed": True, "shared": _shared(a, b),
                        "strengths": [a.get("strength"), b.get("strength")],
                        "limits": "agreement between runs that share inputs or a golden model is not "
                                  "independent confirmation of what they share"})
    seen = set()
    for old in history:
        for r in results:
            if old.get("check") != r.get("check") or old.get("design_digest") == r.get("design_digest"):
                continue
            if old.get("kind") != r.get("kind") or old.get("item") != r.get("item"):
                continue
            pair = (old["classification"], r["classification"])
            if pair not in (("PASS", "FAIL"), ("FAIL", "PASS")):
                continue
            key = (old["result_id"], r["result_id"])
            if key in seen:
                continue
            seen.add(key)
            good, bad = (old, r) if pair == ("PASS", "FAIL") else (r, old)
            first, _ = sorted((old, r), key=lambda x: str(x.get("started_at")))
            typ = "REGRESSION_CANDIDATE" if first is good else "FIX_CANDIDATE"
            out.append({"correlation_id": _cid(typ, list(key)), "type": typ,
                        "check": r["check"], "passing": good["result_id"], "failing": bad["result_id"],
                        "passing_revision": good["revision"], "failing_revision": bad["revision"],
                        "differs": _differs(good, bad), "strength": "inferred", "confirmed": False,
                        "score": 1.0 if good["revision"] == bad["revision"] else 0.5,
                        "limits": "the inputs differ in what 'differs' lists; that is where to look, not a "
                                  "proof that the difference causes the failure"})
    return out


def _differs(a: Dict[str, Any], b: Dict[str, Any]) -> List[str]:
    out = []
    if a["revision"].get("commit") != b["revision"].get("commit"):
        out.append("commit")
    if a["revision"].get("dirty") != b["revision"].get("dirty"):
        out.append("dirty state")
    if a.get("design_digest") != b.get("design_digest"):
        out.append("design (RTL bytes or parameters)")
    if a.get("config_sha256") != b.get("config_sha256"):
        out.append("stage configuration")
    if _ver(a) != _ver(b):
        out.append("tool versions")
    return out
