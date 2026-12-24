"""From files on disk to an assessment, a dossier and the Forge readiness panel.

    a, d = run(repo, catalog_path, requirements_path, policy_path, campaign_dirs, as_of=..., waiver_log=...)
    panel = forge_panel(d)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ava_evidence import manifest as M

from . import assess as AS
from . import dossier as DS
from . import evidence as EV
from . import waivers as WV


def _load(p: Path) -> Dict[str, Any]:
    return json.loads(Path(p).read_text(encoding="utf-8"))


def find_campaigns(root: Path) -> List[Path]:
    return sorted(p.parent for p in Path(root).rglob("vspec.json") if (p.parent / "analysis.json").is_file())


def run(repo: Path, catalog_path: str, requirements_path: str, policy_path: str, campaign_dirs: Sequence[Path], *,
        as_of: str, waiver_log: Optional[Path] = None, mutation_path: Optional[Path] = None,
        approvals: Optional[List[Dict[str, Any]]] = None, budget_s: Optional[float] = None
        ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    repo = Path(repo)
    cat = _load(repo / catalog_path)
    reqs = _load(repo / requirements_path)
    pol = _load(repo / policy_path)
    idx = EV.load(campaign_dirs)
    ws: Dict[str, Any] = {}
    if waiver_log is not None:
        ws = WV.WaiverLog(waiver_log).states(as_of, pol["version"])
    mut = _load(mutation_path) if mutation_path else None
    files = {p: M.sha256_file(repo / p) for p in (catalog_path, requirements_path, policy_path)}
    a = AS.assess(repo=repo, catalog=cat, requirements=reqs, policy=pol, evidence=idx, waivers=ws, as_of=as_of,
                  mutation=mut, approvals=approvals, budget_s=budget_s, input_files=files)
    a["executions_detail"] = {e: {"command": None, "stage": x["stage"], "campaign_id": x["campaign_id"],
                                  "revision": x["revision"], "tools": x["tools"], "voe": x["voe"]["overall"]}
                              for e, x in idx["executions"].items()}
    cmd = (f"python -m ava_graph.readiness assess --repo . --catalog {catalog_path} --requirements "
           f"{requirements_path} --policy {policy_path} --campaigns <dir> --as-of {as_of}"
           + (" --waivers <waivers.jsonl>" if waiver_log else "") + (" --mutation <mutation.json>" if mutation_path
                                                                       else ""))
    tools = sorted({(t, v) for x in idx["executions"].values() for t, v in x["tools"].items()})
    d = DS.build(a, reproduce=[cmd, "python -m ava_graph.readiness verify --dossier <dossier.json> (same inputs)"],
                 toolchain={"tools": [{"name": t, "version": v} for t, v in tools],
                            "python": sys.version.split()[0]})
    return a, d


def write(out: Path, a: Dict[str, Any], d: Dict[str, Any]) -> Dict[str, str]:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    files = {"assessment.json": json.dumps(a, indent=1, sort_keys=True, default=str),
             "dossier.json": json.dumps(d, indent=1, sort_keys=True, default=str),
             "READINESS_REPORT.md": DS.markdown(d)}
    for n, t in files.items():
        (out / n).write_text(t + ("" if t.endswith("\n") else "\n"), encoding="utf-8")
    return {n: M.sha256_file(out / n) for n in files}


def forge_panel(d: Dict[str, Any], a: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """What the Forge readiness view shows.  Every figure carries the ids of the records it came from."""
    r = d["assessment"]["readiness"]
    return {
        "design": d["design"], "commit": d["identity"]["commit"], "dirty": d["identity"]["dirty_design_files"],
        "state": r["state"], "rationale": r["rationale"], "not_claimed": r["not_claimed"],
        "policy": d["identity"]["policy"],
        "gates": [{"gate": g["gate_id"], "kind": g["kind"], "outcome": g["outcome"], "why": g["rationale"],
                   "evidence": g["evidence"], "violations": g["violations"][:20], "waivers": g["waivers"]}
                  for g in d["assessment"]["gates"]],
        "requirements": [{"requirement": k, **v} for k, v in sorted(d["plan"]["requirements"].items())],
        "requirement_states": {k: v["state"] for k, v in (a or {}).get("requirements", {}).items()},
        "coverage": d["results"]["coverage"], "coverage_availability": d["results"]["coverage_availability"],
        "formal": d["results"]["formal"],
        "open_gaps": [{k: g[k] for k in ("gap_id", "class", "severity", "mandatory", "subject", "why", "records",
                                         "recommended_action")} for g in d["closure"]["open_gaps"]],
        "waived_gaps": [{k: g[k] for k in ("gap_id", "class", "subject", "waivers")} for g in d["closure"]["waived_gaps"]],
        "closure_plan": {k: d["closure"]["plan"][k] for k in ("plan_id", "run_tests", "estimated_s",
                                                              "protected_actions", "manual_actions")},
        "evidence": {"executions": len(d["evidence"]["executions"]), "stale": len(d["evidence"]["stale"]),
                     "problems": d["evidence"]["problems"]},
        "digests": {"dossier": d["dossier_digest"], "assessment": d["assessment_digest"], "inputs": d["inputs_digest"]},
    }


def compare(old: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Any]:
    """Two dossiers (two revisions, or two policy versions) side by side."""
    from . import coverage as CV
    og = {g["gate_id"]: g["outcome"] for g in old["assessment"]["gates"]}
    ng = {g["gate_id"]: g["outcome"] for g in new["assessment"]["gates"]}
    ogap = {g["gap_id"] for g in old["closure"]["open_gaps"]}
    ngap = {g["gap_id"] for g in new["closure"]["open_gaps"]}
    return {"old": {"commit": old["identity"]["commit"], "state": old["assessment"]["readiness"]["state"],
                    "policy": old["identity"]["policy"]},
            "new": {"commit": new["identity"]["commit"], "state": new["assessment"]["readiness"]["state"],
                    "policy": new["identity"]["policy"]},
            "policy_changed": old["identity"]["policy"]["sha256"] != new["identity"]["policy"]["sha256"],
            "gates_changed": {k: [og.get(k), ng.get(k)] for k in sorted(set(og) | set(ng)) if og.get(k) != ng.get(k)},
            "tests_changed": {k: [old["results"]["tests"].get(k), v] for k, v in new["results"]["tests"].items()
                              if old["results"]["tests"].get(k) != v},
            "gaps_closed": sorted(ogap - ngap), "gaps_new": sorted(ngap - ogap),
            "coverage": CV.compare(old["results"]["coverage"] and [dict(o, adapter_version=CV.ADAPTER_VERSION)
                                                                  for o in old["results"]["coverage"]] or [],
                                   [dict(o, adapter_version=CV.ADAPTER_VERSION) for o in new["results"]["coverage"]])}
