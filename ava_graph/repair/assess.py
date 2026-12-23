"""Repair assessment, VOE checks of the repair's evidence, and the human approval step.

    voe = verify(case_dir, cand_dir, repo)                 # every record, hash and approval re-checked
    a = assess(case_dir, cand_dir, voe)                    # separate dimensions, no single score
    ready_for_review(cand_dir, a, voe)                     # VALIDATION_PASSED -> REQUIRES_HUMAN_REVIEW
    decide(cand_dir, "Pavan", "approve", note="...", repo=repo, case_dir=case_dir)

VOE (``verify``) re-checks, from the files on disk and never from a summary:

* each original failing execution: its record digest, the hashes of its run artifacts, and the
  hash of every repo source it read against the git blob at the commit the record names
* each experiment and validation execution the same way, and that the candidate's runs name the
  candidate commit and the control runs the failing revision (baseline-versus-patch traceability)
* the patch: ``patch.diff`` against the digest in ``candidate.json``, the diff the validation ran
  against the same digest, the audit chain, and every approval entry's actor

A repair with any finding is ``INVALID`` and cannot reach REQUIRES_HUMAN_REVIEW or APPROVED.
SHA-256 shows bytes did not change since they were recorded; it is not a signature.

Approval needs a named engineer (not ``system``, not an ``ava*`` actor), is
appended to the hash-chained log, and records a decision only: nothing is
applied, committed, pushed or merged, and every answer says so.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from ava_evidence import manifest as M

from ..intel import patch as P
from ..vcampaign import orchestrate as O
from . import repair as RP

SCHEMA = "ava-repair-assessment/1.0"
VOE_SCHEMA = "ava-repair-voe/1.0"


def _blob_sha(repo: Path, commit: str, path: str) -> Optional[str]:
    p = subprocess.run(["git", "-C", str(repo), "show", f"{commit}:{path}"], capture_output=True, check=False)
    return M.sha256_bytes(p.stdout) if p.returncode == 0 else None


def check_campaign(cdir: Path, repo: Path, expect_commit: Optional[str] = None) -> List[str]:
    """Findings for every record of one Day 14 campaign directory."""
    out = []
    cdir = Path(cdir)
    if not cdir.is_dir():
        return [f"{cdir.name}: campaign directory missing"]
    for eid, rec in O.load_records(cdir).items():
        if rec.get("record_digest") != M.record_digest(rec):
            out.append(f"{eid}: record digest mismatch")
            continue
        src = rec.get("source") or {}
        commit = src.get("commit")
        if expect_commit and commit != expect_commit:
            out.append(f"{eid}: ran at {str(commit)[:12]}, expected {expect_commit[:12]}")
        if src.get("dirty"):
            out.append(f"{eid}: dirty tree")
        run = O.run_root(cdir) / eid
        for a in rec.get("artifacts") or []:
            if not a.get("sha256"):
                continue
            if a.get("base", "run") == "run":
                f = run / a["path"]
                if not f.is_file() or M.sha256_file(f) != a["sha256"]:
                    out.append(f"{eid}: artifact {a['path']} missing or changed")
            elif a.get("base") == "repo" and commit:
                b = _blob_sha(repo, commit, a["path"])
                if b is not None and b != a["sha256"]:
                    out.append(f"{eid}: source {a['path']} differs from its blob at {commit[:12]}")
    return out


def verify(case_dir: Path, cand_dir: Path, repo: Path) -> Dict[str, Any]:
    case_dir, cand_dir = Path(case_dir), Path(cand_dir)
    man = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    findings: List[str] = []
    checked: Dict[str, Any] = {}
    for name, sha in (man.get("artifacts") or {}).items():
        f = case_dir / name
        if not f.is_file() or M.sha256_file(f) != sha:
            findings.append(f"case artifact {name} missing or changed")
    fc = check_campaign(Path(man["failing_campaign"]), repo, man["failing_revision"])
    findings += [f"original: {x}" for x in fc]
    checked["original_campaign"] = man["failing_campaign"]
    for x in sorted((case_dir / "experiments").glob("X-*.json")) if (case_dir / "experiments").is_dir() else []:
        e = json.loads(x.read_text(encoding="utf-8"))
        if e.get("cdir"):
            findings += [f"experiment {e['experiment_id']}: {y}" for y in
                         check_campaign(Path(e["cdir"]), repo, None)]
            if e.get("diff_sha256"):
                df = x.with_suffix(".diff")
                if not df.is_file() or P._sha(df.read_bytes()) != e["diff_sha256"]:
                    findings.append(f"experiment {e['experiment_id']}: diff missing or changed")
    try:
        rec = RP.load(cand_dir)
    except RP.RepairError as exc:
        return {"schema": VOE_SCHEMA, "vstate": "INVALID", "findings": [str(exc)], "checked": checked}
    val_p = cand_dir / "validation.json"
    if val_p.is_file():
        val = json.loads(val_p.read_text(encoding="utf-8"))
        logged = [e["data"].get("validation_sha256") for e in P.read_log(cand_dir / "audit.jsonl")
                  if e["action"] == "validation_recorded"]
        if not logged or logged[-1] != M.sha256_file(val_p):
            findings.append("validation.json does not match the digest the audit log recorded")
        if val.get("diff_sha256") != rec["diff_sha256"]:
            findings.append("validation ran a different diff than the candidate holds")
        st = val.get("steps") or {}
        cand_commit = (st.get("isolation") or {}).get("candidate_commit")
        for cid, d in _validation_campaigns(val).items():
            findings += [f"candidate {cid}: {y}" for y in check_campaign(Path(d["cdir"]), repo, None)]
            for eid, rr in O.load_records(Path(d["cdir"])).items() if Path(d["cdir"]).is_dir() else []:
                c = (rr.get("source") or {}).get("commit")
                want = cand_commit if d["side"] == "candidate" else rec["revision"]
                if want and c != want:
                    findings.append(f"{d['side']} run {eid} ran at {str(c)[:12]}, expected {want[:12]}")
        checked["validation_campaigns"] = sorted(_validation_campaigns(val))
    approvals = [e for e in P.read_log(cand_dir / "audit.jsonl") if e["action"] in ("approve", "validation_approved")]
    for e in approvals:
        a = str(e.get("actor") or "")
        if not a or a == "system" or a.lower().startswith("ava"):
            findings.append(f"approval entry {e['seq']} has no named engineer ({a!r})")
    checked["approvals"] = [{"seq": e["seq"], "actor": e["actor"], "action": e["action"]} for e in approvals]
    checked["audit"] = P.verify_log(cand_dir / "audit.jsonl")
    return {"schema": VOE_SCHEMA, "vstate": "INVALID" if findings else "VALIDATED", "findings": findings,
            "checked": checked,
            "meaning": "digests and provenance re-checked from disk; SHA-256 is not a signature"}


def _validation_campaigns(val: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    out = {}
    for k, side in (("control", "control"), ("full_regression_candidate", "candidate")):
        s = (val.get("steps") or {}).get(k) or {}
        if s.get("cdir"):
            out[s["campaign_id"]] = {"cdir": s["cdir"], "side": side}
    for r in ((val.get("steps") or {}).get("plan") or {}).get("rounds") or []:
        if r.get("cdir"):
            out[r["campaign_id"]] = {"cdir": r["cdir"], "side": "candidate"}
    return out


def assess(case_dir: Path, cand_dir: Path, voe: Dict[str, Any]) -> Dict[str, Any]:
    case_dir, cand_dir = Path(case_dir), Path(cand_dir)
    rec = RP.load(cand_dir)
    req = json.loads((cand_dir / "request.json").read_text(encoding="utf-8"))
    rset = json.loads((case_dir / "rootcause.json").read_text(encoding="utf-8"))
    rca = next((g for g in rset["groups"] if set(g["members"]) == set(rec["failure_ids"])),
               {"hypotheses": [], "status": "UNKNOWN"})
    val = json.loads((cand_dir / "validation.json").read_text(encoding="utf-8")) if (cand_dir / "validation.json").is_file() else {}
    st = val.get("steps") or {}
    top = req.get("top_hypothesis") or {}
    cmp = st.get("comparison") or {}
    formal = st.get("formal") or {}
    dims = {
        "diagnostic_evidence": {"value": top.get("tier"), "status": rca.get("status"),
                                "evidence": [e["kind"] for e in req.get("supporting_evidence") or []],
                                "contradicting": [e["kind"] for e in req.get("contradicting_evidence") or []]},
        "source_localization": {"value": next((h.get("localization_level") for h in rca["hypotheses"]
                                               if h["hypothesis_id"] == top.get("hypothesis_id")), None),
                                "region": f"{top.get('path')}:{(top.get('region') or {}).get('first_line')}-"
                                          f"{(top.get('region') or {}).get('last_line')}",
                                "file_sha256": (top.get("region") or {}).get("file_sha256")},
        "patch_scope": {"files": rec["changed_files"], "lines": rec["changed_lines"], "strategy": rec["strategy"],
                        "static_problems": (st.get("integrity_and_scope") or {}).get("problems")},
        "compile_and_static": {"lint": _ran(st.get("lint")), "synthesis": _ran(st.get("synthesis"))},
        "functional": {"original_fixed": cmp.get("original_fixed"), "per_test": cmp.get("original_failures"),
                       "reproduced_on_control": cmp.get("original_reproduced_on_control")},
        "regression": {"newly_failing": cmp.get("newly_failing"), "still_failing": cmp.get("still_failing"),
                       "tests_compared": len(cmp.get("tests") or {}),
                       "mandatory": (st.get("plan") or {}).get("mandatory"),
                       "added_by_expansion": (st.get("plan") or {}).get("added_by_expansion"),
                       "plan_stop": (st.get("plan") or {}).get("stop")},
        "formal": {"applicable": formal.get("applicable"), "ran": formal.get("executed"),
                   "results": formal.get("results")},
        "evidence_completeness": {"voe": voe.get("vstate"), "findings": voe.get("findings")},
        "reproducibility": {"revision": rec["revision"], "diff_sha256": rec["diff_sha256"],
                            "candidate_commit": (st.get("isolation") or {}).get("candidate_commit"),
                            "tools": st.get("tools"), "command": rec.get("reproduce"),
                            "failure_reproduced_before_repair": any(h.get("reproduced") for h in rca["hypotheses"])},
    }
    remaining = []
    if top.get("tier") != "confirmed":
        remaining.append(f"the diagnosis is {top.get('tier')}, not confirmed by an intervention")
    if not formal.get("applicable"):
        remaining.append("no formal test exists for the changed module")
    if rec["strategy"] == "RESTORE_REGION":
        remaining.append("the repair undoes the change in this region; if that change was intended, the intent "
                         "is lost and the engineer must reapply it correctly")
    if rec["strategy"] == "SINGLE_EDIT":
        remaining.append("the edit was found by search: it makes the tested checks pass; whether it is the intended "
                         "behaviour is the reviewer's call")
    remaining.append("only the selected and control tests ran; behaviour outside them is untested")
    dims["remaining_uncertainty"] = remaining
    answers = {
        "failure_investigated": rec["failure_ids"],
        "diagnosed_root_cause": top.get("behavior"),
        "diagnostic_strength": top.get("tier"),
        "files_and_modules_changed": {"files": rec["changed_files"], "module": top.get("module")},
        "why_proposed": rec.get("rationale"),
        "validation_performed": sorted(k for k, v in st.items() if isinstance(v, dict) and v.get("executed")),
        "original_failure_gone": cmp.get("original_fixed"),
        "other_tests_regressed": cmp.get("newly_failing"),
        "mandatory_objectives_met": (st.get("plan") or {}).get("stop") == "OBJECTIVES_MET",
        "evidence_complete_and_reproducible": voe.get("vstate") == "VALIDATED",
        "remaining_risks": remaining,
        "human_action_required": "approve or reject this candidate; approval records a decision and applies nothing",
    }
    out = {"schema": SCHEMA, "candidate_id": rec["candidate_id"], "validation_outcome": val.get("outcome"),
           "state": rec["state"], "dimensions": dims, "answers": answers, "single_score": None,
           "note": "dimensions are reported separately on purpose; there is no combined confidence score"}
    (cand_dir / "assessment.json").write_text(json.dumps(out, indent=1, sort_keys=True, default=str) + "\n",
                                             encoding="utf-8")
    P.append_log(cand_dir / "audit.jsonl", "system", "assessment_recorded",
                 {"assessment_sha256": M.sha256_file(cand_dir / "assessment.json")})
    return out


def _ran(step: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    s = step or {}
    return {"executed": bool(s.get("executed")), "ok": s.get("ok"), "tool": s.get("tool"), "reason": s.get("reason")}


def ready_for_review(cand_dir: Path, a: Dict[str, Any], voe: Dict[str, Any]) -> str:
    st = RP.state(cand_dir)
    if st != "VALIDATION_PASSED":
        raise RP.RepairError(f"candidate is {st}; only VALIDATION_PASSED can go to review")
    if voe.get("vstate") != "VALIDATED":
        raise RP.RepairError(f"VOE is {voe.get('vstate')}: {voe.get('findings')[:3]}")
    return RP.transition(cand_dir, "system", "ready_for_review", {"voe": voe["vstate"],
                                                                  "validation": a["validation_outcome"]})


def decide(cand_dir: Path, engineer: str, decision: str, note: str = "", *, repo: Optional[Path] = None,
           case_dir: Optional[Path] = None) -> Dict[str, Any]:
    if decision not in ("approve", "reject"):
        raise RP.RepairError("decision is approve or reject")
    if decision == "approve":
        if repo is None or case_dir is None:
            raise RP.RepairError("approval re-checks the evidence (VOE) and needs the repository and the case")
        v = verify(case_dir, cand_dir, repo)
        if v["vstate"] != "VALIDATED":
            raise RP.RepairError(f"approval refused: VOE is {v['vstate']}: {v['findings'][:3]}")
    new = RP.transition(cand_dir, engineer, decision, {"note": note[:500]})
    return {"candidate": Path(cand_dir).name, "state": new, "engineer": engineer, "applied": False,
            "committed": False, "pushed": False, "merged": False,
            "next": "an approved patch is applied by the engineer with their own tools" if new == "APPROVED" else ""}
