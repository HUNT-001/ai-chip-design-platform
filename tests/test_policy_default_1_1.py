"""Policy 1.1.0 is the default everywhere a policy is not named (#255 follow-up).

1.1.0 (`phase18/policy-1.1.0.json`) leaves readiness INCOMPLETE while a requirement
is unmapped. It was added beside 1.0.0, but every entry point that picks a policy
when none is given still picked `phase18/policy.json` (1.0.0): the readiness CLI,
the API's assess and verify, the controlled scenarios and
`scripts/day18_end_to_end.py`. So a default run still said
READY_FOR_ENGINEERING_REVIEW with REQ-TOP-02 unmapped.

1.0.0 must stay loadable, and its scenario expectations, fixed before any run,
must still hold when it is named.
"""

import importlib.util
import json
from pathlib import Path

from ava_graph import api as API
from ava_graph.readiness import __main__ as CLI
from ava_graph.readiness import scenarios as SC

ROOT = Path(__file__).resolve().parents[1]
P10, P11 = "phase18/policy.json", "phase18/policy-1.1.0.json"
READY = ("READY_FOR_ENGINEERING_REVIEW", "CONDITIONALLY_READY")


def _version(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))["version"]


def test_the_two_policy_files_are_what_this_test_assumes():
    assert _version(P10) == "1.0.0" and _version(P11) == "1.1.0"


def test_cli_assess_defaults_to_1_1_0(monkeypatch, tmp_path):
    seen = {}

    def fake_run(repo, cat, req, pol, dirs, **kw):
        seen["policy"] = pol
        raise SystemExit(0)

    monkeypatch.setattr(CLI.SV, "run", fake_run)
    try:
        CLI.main(["assess", "--as-of", "2026-12-24", "--out", str(tmp_path)])
    except SystemExit:
        pass
    assert seen.get("policy") and _version(seen["policy"]) == "1.1.0", seen


def test_api_readiness_inputs_default_to_1_1_0():
    ins = API._readiness_inputs(None, {"as_of": "2026-12-24"})
    assert _version(ins["policy"]) == "1.1.0", ins


def test_day18_end_to_end_script_defaults_to_1_1_0():
    spec = importlib.util.spec_from_file_location("day18_e2e", ROOT / "scripts" / "day18_end_to_end.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert _version(mod.POL) == "1.1.0"


def test_scenarios_default_to_1_1_0():
    assert SC.load_inputs(ROOT)["policy"]["version"] == "1.1.0"


def test_a_default_run_with_req_top_02_unmapped_is_not_ready(tmp_path):
    s = next(x for x in SC.SCENARIOS if x["id"] == "S01")
    a = SC.run_scenario(s, ROOT, tmp_path)["assessment"]
    assert a["requirements"]["REQ-TOP-02"]["mapping"] == "UNMAPPED"
    assert a["readiness"]["state"] not in READY, a["readiness"]["state"]


def test_every_scenario_holds_under_both_policies(tmp_path):
    for pol in (P10, P11):
        rows = SC.run_all(ROOT, tmp_path / Path(pol).stem, policy=pol)
        bad = [(r["id"], r["problems"]) for r in rows if not r["ok"]]
        assert len(rows) == 26 and not bad, (pol, bad)


def test_1_0_0_still_reaches_ready_when_named(tmp_path):
    s = next(x for x in SC.SCENARIOS if x["id"] == "S01")
    a = SC.run_scenario(s, ROOT, tmp_path, policy=P10)["assessment"]
    assert a["inputs"]["policy"]["version"] == "1.0.0"
    assert a["readiness"]["state"] == "READY_FOR_ENGINEERING_REVIEW"
