"""The graph's Forge adapter against AVA Triage for Jira's own triage code.

golden.json was written by running Forge's src/core/triage.js on the reports in
tests/fixtures/forge_contract/reports (see the README there).  The live test
re-runs that JavaScript when node and a Forge clone (AVA_FORGE_DIR) are
available, so a change on either side shows up here.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures" / "forge_contract"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from ava_graph import forge  # noqa: E402

GOLDEN = json.loads((FIX / "golden.json").read_text(encoding="utf-8"))


def ours(name: str) -> dict:
    body = (FIX / "reports" / name).read_bytes()
    try:
        r = forge.parse_report(body)
    except forge.ForgeContractError as e:
        return {"error": str(e)}
    return {"status": r["status"], "test_key": forge.test_key(r),
            "findings": [{k: f[k] for k in ("sig", "type", "field", "mnemonic", "occurrences",
                                            "labels")} for f in forge.findings(r)]}


@pytest.mark.parametrize("name", sorted(GOLDEN["reports"]))
def test_the_adapter_agrees_with_forge(name):
    assert ours(name) == GOLDEN["reports"][name]


def test_the_golden_file_covers_failures_passes_incomplete_and_rejections():
    rep = GOLDEN["reports"].values()
    assert {r.get("status") for r in rep if "status" in r} >= {"failed", "passed", "incomplete"}
    assert sum(1 for r in rep if "error" in r) >= 4
    assert any(len(r.get("findings", [])) > 1 for r in rep)
    assert any(f["occurrences"] > 1 for r in rep for f in r.get("findings", []))
    assert GOLDEN["forge_commit"]


@pytest.mark.skipif(not (shutil.which("node") and os.environ.get("AVA_FORGE_DIR")),
                    reason="needs node and AVA_FORGE_DIR pointing at an ava-triage-forge clone")
def test_live_forge_code_agrees(tmp_path):
    out = tmp_path / "live.json"
    subprocess.run(["node", str(FIX / "make_golden.mjs"), str(out)], check=True,
                   env={**os.environ}, capture_output=True)
    live = json.loads(out.read_text(encoding="utf-8"))
    for name, want in live["reports"].items():
        assert ours(name) == want, name


@pytest.mark.parametrize("run_id,ok", [("20261216T164230Z-1d83fd27ee3b4987", True),
                                       ("a" * 80, True), ("a" * 81, False), ("", False),
                                       ("bad id", False), ("x/../y", False)])
def test_run_ids_follow_forges_rule(run_id, ok):
    if ok:
        assert forge.check_run_id(run_id) == run_id
    else:
        with pytest.raises(forge.ForgeContractError):
            forge.check_run_id(run_id)


def test_labels_are_sanitised_like_forge():
    f = {"sig": "abc123abc123", "type": "REGMISMATCH", "mnemonic": "c.addi16sp"}
    assert forge.labels(f) == ["ava", "ava-regmismatch", "ava-instr-c.addi16sp", "ava-sig-abc123abc123"]
    f["mnemonic"] = "a b/c"
    assert forge.labels(f)[2] == "ava-instr-a-b-c"


def test_an_oversized_report_is_refused():
    with pytest.raises(forge.ForgeContractError, match="too large"):
        forge.parse_report(b" " * (forge.MAX_REPORT_BYTES + 1))


# ── the graph side of the contract ──────────────────────────────────────
from evidence_helpers import HAVE_GIT  # noqa: E402
import graph_helpers as H  # noqa: E402


@pytest.mark.skipif(not HAVE_GIT, reason="git not installed")
def test_context_for_a_forge_issue_separates_confirmed_and_inferred(tmp_path):
    g, _, runs, c = H.scenario(tmp_path)
    sig = GOLDEN["reports"]["bug_report_reg.json"]["findings"][0]["sig"]
    ctx = forge.context_for_signature(g, sig)
    assert ctx["known"] and ctx["finding"]["label"] == f"ava-sig-{sig}"
    assert ctx["confirmed"]["failures"] == 1 and ctx["confirmed"]["tests"] == ["t-add"]
    assert ctx["confirmed"]["last_seen"]["commit"] == c["c2"]
    assert ctx["inferred"] == {}
    assert ctx["root_cause_of_latest"]["why_it_changed"]["established"]
    assert ctx["authority"] == "FAILED"
    unknown = forge.context_for_signature(g, "0" * 12)
    assert unknown["known"] is False and unknown["missing"]
    with pytest.raises(forge.ForgeContractError):
        forge.context_for_signature(g, "NOT-A-SIG")


@pytest.mark.skipif(not HAVE_GIT, reason="git not installed")
def test_forge_event_points_at_the_sealed_report(tmp_path):
    g, _, runs, _ = H.scenario(tmp_path)
    rec, work = runs["bad"]
    ev = forge.forge_event(g, rec["execution_id"])
    assert ev["query"] == {"run": rec["execution_id"]} and ev["headers"] == ["x-ava-token"]
    art = [a for a in rec["artifacts"] if a["path"] == "bug_report.json"][0]
    assert ev["body_sha256"] == art["sha256"]
    with pytest.raises(forge.ForgeContractError):
        forge.forge_event(g, "no-such-execution")
