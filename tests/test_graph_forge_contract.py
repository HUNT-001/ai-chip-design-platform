"""The graph's Forge adapter against AVA Triage for Jira's own triage code.

golden.json was written by running Forge's src/core/triage.js on the reports in
tests/fixtures/forge_contract/reports (see the README there).  The live test
re-runs that JavaScript when node and a Forge clone (AVA_FORGE_DIR) are
available, so a change on either side shows up here.
"""
import json
import os
import re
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
                                            "labels")} for f in forge.findings(r)],
            "ci": r.get("ci")}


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


def test_golden_covers_forges_ci_rules():
    r = GOLDEN["reports"]
    assert r["ci_github.json"]["ci"]["pr_id"] == "221"             # a number becomes a string
    assert r["ci_unknown_keys_dropped.json"]["ci"] == {"commit": "658ea75d"}
    assert r["ci_empty_values.json"]["ci"] is None
    assert all("error" in r[n] for n in r if n.startswith("bad_ci_"))


@pytest.mark.parametrize("raw,err", [
    ({"commit": "a" * 65}, "ci.commit is longer than 64 characters"),
    ({"commit": "abc123\n"}, "ci.commit has characters that are not allowed"),
    ({"pr_id": True}, "ci.pr_id must be a string"),
    ({"pr_id": -1}, "ci.pr_id must be a string"),
    ({"workspace": "x" * 9000}, "ci is too large"),
])
def test_ci_rejections_match_forges_wording(raw, err):
    with pytest.raises(forge.ForgeContractError, match="^" + re.escape(err) + "$"):
        forge.parse_ci(raw)


@pytest.mark.skipif(not HAVE_GIT, reason="git not installed")
def test_forge_event_names_the_clean_commit(tmp_path):
    g, _, runs, commits = H.scenario(tmp_path)
    rec, _ = runs["bad"]
    ev = forge.forge_event(g, rec["execution_id"])
    # the scenario's remote is not GitHub, so only the commit is named
    assert ev["ci"] == {"commit": commits["c2"]}, ev["ci_note"]


@pytest.mark.skipif(not HAVE_GIT, reason="git not installed")
def test_a_dirty_tree_sends_no_commit(tmp_path):
    repo = H.make_repo(tmp_path)
    (repo / "rtl" / "alu.sv").write_bytes(b"module alu; endmodule // edited, not committed\n")
    rec, work = H.run(tmp_path, repo, name="dirty")
    assert rec["source"]["dirty"] is True
    g = H.build(repo, [(rec, work)])
    ev = forge.forge_event(g, rec["execution_id"])
    assert ev["ci"] is None and "dirty" in ev["ci_note"]
    body = (work / "bug_report.json").read_bytes()
    assert forge.forge_body(ev, body) == body                    # sent unchanged


@pytest.mark.parametrize("remote,full", [
    ("https://github.com/HUNT-001/ai-chip-design-platform.git", "HUNT-001/ai-chip-design-platform"),
    ("git@github.com:HUNT-001/ava.git", "HUNT-001/ava"),
    ("https://gitlab.com/HUNT-001/x.git", None),
    ("https://github.com.evil.example/HUNT-001/x", None),
    ("unknown", None),
])
def test_only_a_github_remote_names_a_repository(remote, full):
    g = forge.GraphStore()
    xid, _ = g.upsert_node("Execution", {"id": "x-123456"})
    rid, _ = g.upsert_node("Revision", {"repo": remote, "commit": "a" * 40, "dirty": False})
    g.upsert_edge("EXECUTION_AT_REVISION", xid, rid, strength="recorded", provenance=["record:x"])
    ci, _ = forge.ci_for_execution(g, xid)
    assert ci["commit"] == "a" * 40
    assert ci.get("repo_full_name") == full
    assert (ci.get("provider") == "github") == (full is not None)


@pytest.mark.skipif(not HAVE_GIT, reason="git not installed")
def test_forge_body_adds_ci_only_to_the_sealed_bytes(tmp_path):
    g, _, runs, commits = H.scenario(tmp_path)
    rec, work = runs["bad"]
    ev = forge.forge_event(g, rec["execution_id"])
    raw = (work / "bug_report.json").read_bytes()
    body = forge.forge_body(ev, raw)
    sent = forge.parse_report(body)
    assert sent["ci"]["commit"] == commits["c2"]
    original = json.loads(raw)
    assert {k: v for k, v in json.loads(body).items() if k != "ci"} == original
    with pytest.raises(forge.ForgeContractError, match="no longer match"):
        forge.forge_body(ev, raw + b" ")
    other = dict(original, ci={"commit": "b" * 40})
    tampered = json.dumps(other).encode()
    with pytest.raises(forge.ForgeContractError, match="different ci"):
        forge.forge_body(dict(ev, body_sha256=forge.hashlib.sha256(tampered).hexdigest()), tampered)


@pytest.mark.skipif(not (HAVE_GIT and shutil.which("node") and os.environ.get("AVA_FORGE_DIR")),
                    reason="needs git, node and AVA_FORGE_DIR pointing at an ava-triage-forge clone")
def test_forges_own_code_keeps_the_commit_we_send(tmp_path):
    """End to end: sealed record, graph, forge_event, forge_body, then Forge's
    own parseReport and findings on the exact bytes we would POST."""
    g, _, runs, commits = H.scenario(tmp_path)
    rec, work = runs["bad"]
    ev = forge.forge_event(g, rec["execution_id"])
    body = forge.forge_body(ev, (work / "bug_report.json").read_bytes())
    (tmp_path / "body.json").write_bytes(body)
    script = (
        "import { readFileSync } from 'node:fs';"
        "import { pathToFileURL } from 'node:url';"
        "import { join } from 'node:path';"
        "const t = await import(pathToFileURL(join(process.env.AVA_FORGE_DIR, 'src/core/triage.js')).href);"
        "const r = t.parseReport(readFileSync(process.argv[1], 'utf8'));"
        "console.log(JSON.stringify({ci: r.ci ?? null, sigs: t.findings(r, 'x').map((f) => f.sig),"
        " test_key: t.testKey(r)}));"
    )
    out = subprocess.run(["node", "--input-type=module", "-e", script, str(tmp_path / "body.json")],
                         check=True, capture_output=True, text=True, encoding="utf-8").stdout
    got = json.loads(out)
    mine = forge.parse_report(body)
    assert got["ci"] == ev["ci"] and got["ci"]["commit"] == commits["c2"]
    assert got["sigs"] == [f["sig"] for f in forge.findings(mine)]
    assert got["test_key"] == forge.test_key(mine)
