"""Policy 1.1.0: a requirement with no test cannot sit under a READY state.

Under policy 1.0.0 the traceability and requirement gates are scoped to
*mandatory* requirements. REQ-TOP-02 (back-pressure throughput) names an
objective the catalog does not have, so it is UNMAPPED, an open
REQUIREMENT_UNMAPPED gap in every assessment. It is not mandatory, so no gate
sees it, and the Day 18 run's assessment 3
(`docs/day18/raw/e2e/assessment-3-with-mutation/READINESS_REPORT.md`) reads
**State: READY_FOR_ENGINEERING_REVIEW** with REQ-TOP-02 UNMAPPED in its own table.

1.0.0 stays as committed: its thresholds were fixed before any data, and
waivers are tied to the version they were granted under. Policy 1.1.0
(`phase18/policy-1.1.0.json`) adds the rule:

* an unmapped requirement, mandatory or not, leaves the state INCOMPLETE at best;
* an explicit waiver in force for that gap lifts it to CONDITIONALLY_READY at most,
  never to READY_FOR_ENGINEERING_REVIEW;
* an unmapped *mandatory* requirement still FAILs, as under 1.0.0.

Each case runs the real assessment over the scenarios' synthetic all-pass evidence
index, with the same base gates the controlled scenarios use. The first case is the
control: it shows the effect exists under 1.0.0. Without it, a 1.1.0 that reports
INCOMPLETE for some other reason would also pass.
"""

import copy
import hashlib
import json
from pathlib import Path

import pytest

from ava_graph.readiness import assess as AS
from ava_graph.readiness import policy as PO
from ava_graph.readiness import scenarios as SC

ROOT = Path(__file__).resolve().parents[1]
POL_10 = ROOT / "phase18" / "policy.json"
POL_11 = ROOT / "phase18" / "policy-1.1.0.json"
# sha256 of phase18/policy.json as committed in d0d154e. 1.0.0 must not change under anyone's feet.
POL_10_SHA256 = "06c5e7604807203258ac6e569ec1919ffcc2d75bd2e9a31936bd91290456da05"


def _assess(tmp_path, policy_file, *, waivers=None, edit=None):
    repo = SC.prepare(ROOT, tmp_path)
    ins = SC.load_inputs(repo)
    pol = json.loads(Path(policy_file).read_text(encoding="utf-8"))
    pol["gates"] = [g for g in pol["gates"] if g["kind"] in SC.BASE_GATES]
    reqs = copy.deepcopy(ins["requirements"])
    if edit:
        edit(reqs)
    return AS.assess(repo=repo, catalog=ins["catalog"], requirements=reqs, policy=pol,
                     evidence=SC.synthetic_index(repo, ins["catalog"]), waivers=waivers or {},
                     as_of=SC.AS_OF, mutation=None)


def _top02_gap(a):
    return next(g for g in a["gaps"] if g["class"] == "REQUIREMENT_UNMAPPED" and g["subject"] == "REQ-TOP-02")


def test_policy_1_0_0_is_unchanged():
    assert hashlib.sha256(POL_10.read_bytes()).hexdigest() == POL_10_SHA256
    assert json.loads(POL_10.read_text(encoding="utf-8"))["version"] == "1.0.0"


def test_control_under_1_0_0_an_unmapped_optional_requirement_reaches_ready(tmp_path):
    a = _assess(tmp_path, POL_10)
    assert a["requirements"]["REQ-TOP-02"]["mapping"] == "UNMAPPED"
    assert not _top02_gap(a)["waived"]
    assert a["readiness"]["state"] == "READY_FOR_ENGINEERING_REVIEW"


def test_policy_1_1_0_validates_and_keeps_every_1_0_0_gate():
    p10 = json.loads(POL_10.read_text(encoding="utf-8"))
    p11 = json.loads(POL_11.read_text(encoding="utf-8"))
    assert p11["version"] == "1.1.0" and p11["id"] == p10["id"] and p11["schema"] == p10["schema"]
    assert PO.validate(p11, json.loads((ROOT / "phase18" / "catalog.json").read_text(encoding="utf-8"))) == []
    g10 = {g["id"]: g for g in p10["gates"]}
    g11 = {g["id"]: g for g in p11["gates"]}
    assert all(g11.get(k) == v for k, v in g10.items()), "1.1.0 may add gates, not weaken 1.0.0's"


def test_under_1_1_0_an_unmapped_requirement_is_incomplete(tmp_path):
    a = _assess(tmp_path, POL_11)
    assert a["inputs"]["policy"]["version"] == "1.1.0"
    assert a["readiness"]["state"] == "INCOMPLETE", a["readiness"]
    hit = [g for g in a["gates"] if g["kind"] == "traceability" and g["outcome"] == "INCOMPLETE"]
    assert hit and any(v["subject"] == "REQ-TOP-02" for g in hit for v in g["violations"]), a["gates"]


def _waiver_for(gap_id, version, **kw):
    return SC._waiver_states([SC._wv({"gaps": [gap_id], "objectives": []}, policy_version=version, **kw)],
                             SC.AS_OF, version)


def test_under_1_1_0_a_waiver_in_force_gives_at_most_conditionally_ready(tmp_path):
    gid = _top02_gap(_assess(tmp_path / "probe", POL_11))["gap_id"]
    a = _assess(tmp_path / "waived", POL_11, waivers=_waiver_for(gid, "1.1.0"))
    assert _top02_gap(a)["waived"]
    assert a["readiness"]["state"] == "CONDITIONALLY_READY", a["readiness"]


@pytest.mark.parametrize("why, kw", [("granted under 1.0.0", {"version": "1.0.0"}),
                                      ("expired", {"version": "1.1.0", "review_by": "2026-12-01"}),
                                      ("never approved", {"version": "1.1.0", "approved_by": None})])
def test_under_1_1_0_a_waiver_not_in_force_leaves_it_incomplete(tmp_path, why, kw):
    gid = _top02_gap(_assess(tmp_path / "probe", POL_11))["gap_id"]
    v = kw.pop("version")
    states = SC._waiver_states([SC._wv({"gaps": [gid], "objectives": []}, policy_version=v, **kw)],
                               SC.AS_OF, "1.1.0")
    a = _assess(tmp_path / "w", POL_11, waivers=states)
    assert not _top02_gap(a)["waived"], why
    assert a["readiness"]["state"] == "INCOMPLETE", (why, a["readiness"])


def test_under_1_1_0_an_unmapped_mandatory_requirement_still_fails(tmp_path):
    def unmap(reqs):
        r = next(r for r in reqs["requirements"] if r["id"] == "REQ-RF-01")
        r["objectives"] = []
    a = _assess(tmp_path, POL_11, edit=unmap)
    assert a["readiness"]["state"] == "NOT_READY", a["readiness"]


@pytest.mark.parametrize("val", ["PASS", "WAIVED", "NOT_APPLICABLE", "fail"])
def test_validate_refuses_an_unmapped_outcome_that_could_pass(val):
    p = json.loads(POL_11.read_text(encoding="utf-8"))
    next(g for g in p["gates"] if g["id"] == "G01b-trace-all")["params"]["unmapped_outcome"] = val
    errs = PO.validate(p, json.loads((ROOT / "phase18" / "catalog.json").read_text(encoding="utf-8")))
    assert any("unmapped_outcome" in e for e in errs), errs
