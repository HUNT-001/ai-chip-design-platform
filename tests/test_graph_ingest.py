"""Verification graph ingestion from sealed AVA records, git and RTL sources."""
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import graph_helpers as H  # noqa: E402
from evidence_helpers import HAVE_GIT  # noqa: E402

from ava_evidence import manifest as m  # noqa: E402
from ava_graph import schema as S  # noqa: E402
from ava_graph.ingest import git as gitin, records, rtl  # noqa: E402

pytestmark = pytest.mark.skipif(not HAVE_GIT, reason="git not installed")
GOLDEN = json.loads((HERE / "fixtures" / "forge_contract" / "golden.json").read_text(encoding="utf-8"))


@pytest.fixture
def scen(tmp_path):
    return H.scenario(tmp_path)


def _x(g, rec):
    return g.find("Execution", id=rec["execution_id"])


def test_records_become_executions_with_their_facts(scen):
    g, repo, runs, c = scen
    good, bad = _x(g, runs["good"][0]), _x(g, runs["bad"][0])
    assert g.nodes[good]["props"]["outcome"] == "pass"
    assert g.nodes[bad]["props"]["outcome"] == "fail"
    assert g.nodes[bad]["props"]["trust"] == "FAILED"
    t = g.out(bad, "EXECUTION_RUNS_TEST")
    assert t == g.out(good, "EXECUTION_RUNS_TEST") and g.nodes[t[0]]["props"]["id"] == "t-add"
    assert g.out(bad, "EXECUTION_USES_CONFIGURATION") == g.out(good, "EXECUTION_USES_CONFIGURATION")
    rev = g.out(bad, "EXECUTION_AT_REVISION")[0]
    commit = g.out(rev, "REVISION_OF_COMMIT")[0]
    assert g.nodes[commit]["props"]["sha"] == c["c2"]


def test_a_bug_report_gives_failures_with_forge_signatures(scen):
    g, _, runs, c = scen
    bad = _x(g, runs["bad"][0])
    fails = g.inn(bad, "FAILURE_OCCURS_IN_EXECUTION")
    want = GOLDEN["reports"]["bug_report_reg.json"]["findings"]
    assert len(fails) == sum(f["occurrences"] for f in want) == 1
    fp = g.nodes[fails[0]]["props"]
    assert (fp["signature"], fp["type"], fp["field"], fp["mnemonic"]) == \
        (want[0]["sig"], want[0]["type"], want[0]["field"], want[0]["mnemonic"])
    bug = g.inn(fails[0], "BUG_ASSOCIATED_WITH_FAILURE")
    assert g.nodes[bug[0]]["props"]["signature"] == want[0]["sig"]
    pre = g.inn(fails[0], "COMMIT_PRECEDES_FAILURE")
    assert [g.nodes[p]["props"]["sha"] for p in pre] == [c["c2"]]
    # the passing run reports no failure
    assert g.inn(_x(g, runs["good"][0]), "FAILURE_OCCURS_IN_EXECUTION") == []


def test_every_edge_has_provenance_and_fits_the_schema(scen):
    g = scen[0]
    for e in g.edges.values():
        S.check_edge(e["kind"], e["src"], e["dst"], e["strength"], e["provenance"])


def test_source_copies_link_to_git_files_only_when_the_bytes_match(scen):
    g, _, runs, _ = scen
    bad = _x(g, runs["bad"][0])
    linked = {g.nodes[f]["props"]["path"]
              for e in g.out_edges(bad, "EXECUTION_READS_EVIDENCE")
              for f in g.out(e["dst"], "EVIDENCE_COPY_OF_FILE")}
    assert linked == {"rtl/core.sv", "rtl/alu.sv"}


def test_a_source_copy_that_differs_from_git_is_not_linked(tmp_path):
    repo = H.make_repo(tmp_path)
    rec, work = H.run(tmp_path, repo, name="w")
    # change the copy, then reseal, so the record is intact but the copy is not git's file
    (work / "_src" / "rtl" / "alu.sv").write_text("module alu; endmodule // edited\n", encoding="utf-8")
    rec["artifacts"] = [m.artifact(work, a["path"], a["role"]) if a["path"] == "_src/rtl/alu.sv"
                        else a for a in rec["artifacts"]]
    rec = m.seal(rec)
    g = H.build(repo, [(rec, work)])
    x = _x(g, rec)
    linked = {g.nodes[f]["props"]["path"] for e in g.out_edges(x, "EXECUTION_READS_EVIDENCE")
              for f in g.out(e["dst"], "EVIDENCE_COPY_OF_FILE")}
    assert linked == {"rtl/core.sv"}


def test_ingesting_the_same_record_twice_changes_nothing(scen):
    g, _, runs, _ = scen
    rev, stats = g.revision, g.stats()
    rec, work = runs["bad"]
    res = records.ingest_record(g, rec, work)
    assert res.status == "unchanged"
    assert g.revision == rev and g.stats() == stats


def test_a_tampered_record_is_quarantined_and_adds_nothing(tmp_path):
    repo = H.make_repo(tmp_path)
    rec, work = H.run(tmp_path, repo, name="w")
    rec["execution"]["outcome"] = "fail"           # altered after sealing (it passed)
    g = H.build(repo, [])
    before = g.stats()
    res = records.ingest_record(g, rec, work)
    assert res.status == "quarantined" and "digest" in res.reason
    assert g.stats() == before


def test_an_artifact_changed_after_sealing_is_quarantined(tmp_path):
    repo = H.make_repo(tmp_path)
    rec, work = H.run(tmp_path, repo, name="w")
    (work / "bug_report.json").write_text('{"status": "passed", "mismatches": []}', encoding="utf-8")
    g = H.build(repo, [])
    res = records.ingest_record(g, rec, work)
    assert res.status == "quarantined"
    assert g.find("Execution", id=rec["execution_id"]) is None


def test_the_same_execution_id_with_another_digest_is_a_conflict(scen):
    g, _, runs, _ = scen
    rec, work = runs["bad"]
    other = m.seal({**rec, "seed": 99})
    res = records.ingest_record(g, other, work)
    assert res.status == "conflict"
    assert g.nodes[_x(g, rec)]["props"]["record_digest"] == rec["record_digest"]


def test_evidence_refs_become_citations_and_the_cited_record_can_arrive_later(tmp_path):
    repo = H.make_repo(tmp_path)
    first, w1 = H.run(tmp_path, repo, name="first")
    citing, w2 = H.run(tmp_path, repo, name="citing")
    citing["evidence_refs"] = [{"execution_id": first["execution_id"],
                                "record_digest": first["record_digest"]}]
    citing = m.seal(citing)
    g = H.build(repo, [(citing, w2)])
    stub = g.find("Execution", id=first["execution_id"])
    assert g.out(_x(g, citing), "EXECUTION_CITES_EXECUTION") == [stub]
    assert "record_digest" not in g.nodes[stub]["props"]        # a stub, not an execution
    assert records.ingest_record(g, first, w1).status == "ingested"
    assert g.nodes[stub]["props"]["record_digest"] == first["record_digest"]


def test_git_history_has_parents_and_changed_files(scen):
    g, _, _, c = scen
    c1, c2 = g.find("Commit", sha=c["c1"]), g.find("Commit", sha=c["c2"])
    assert g.out(c2, "COMMIT_CHILD_OF") == [c1]
    assert [g.nodes[f]["props"]["path"] for f in g.out(c2, "COMMIT_MODIFIES_FILE")] == ["rtl/alu.sv"]
    assert g.nodes[c2]["props"]["committed_utc"].endswith("Z")


def test_git_ingest_is_idempotent(scen):
    g, repo, _, _ = scen
    rev = g.revision
    gitin.ingest_commits(g, H.REPO_URL, gitin.read_log(repo))
    assert g.revision == rev


def test_rtl_modules_and_instances(scen):
    g = scen[0]
    core = g.find("Module", repo=H.REPO_URL, path="rtl/core.sv", name="core")
    alu = g.find("Module", repo=H.REPO_URL, path="rtl/alu.sv", name="alu")
    e = g.edge("MODULE_DEPENDS_ON_MODULE", core, alu)
    assert e and e["strength"] == S.RECORDED and e["props"].get("instance") == "u_alu"


def test_an_instance_with_several_candidates_is_only_inferred(tmp_path):
    files = {"a/top.sv": "module top; leaf u(); endmodule\n",
             "b/leaf.sv": "module leaf; endmodule\n",
             "c/leaf.sv": "module leaf; endmodule\n"}
    for p, t in files.items():
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / p).write_text(t, encoding="utf-8")
    from ava_graph.store import GraphStore
    g = GraphStore()
    rtl.ingest_rtl(g, "r", rtl.scan_tree(tmp_path))
    top = g.find("Module", repo="r", path="a/top.sv", name="top")
    deps = list(g.out_edges(top, "MODULE_DEPENDS_ON_MODULE"))
    assert len(deps) == 2 and {d["strength"] for d in deps} == {S.INFERRED}


def test_comments_and_strings_do_not_create_modules():
    mods = rtl.parse_hdl('// module fake;\n/* module fake2; */\nmodule real_one; '
                         '$display("module nope;"); endmodule\n')
    assert [x["name"] for x in mods] == ["real_one"]


def test_the_pipeline_on_this_repository_is_idempotent(tmp_path):
    """Build from this checkout's own RTL and history (no records), then update."""
    from ava_graph import pipeline
    root = Path(__file__).resolve().parent.parent
    if not (root / ".git").exists():
        pytest.skip("not a git checkout")
    out = pipeline.build([], repo=root, git_range="HEAD~1..HEAD" if _depth(root) > 1 else None)
    g = out["graph"]
    assert out["report"]["rtl"]["modules"] > 0 and g.of_kind("Commit")
    rev = g.revision
    pipeline.update(g, [], repo=root)
    assert g.revision == rev


def _depth(root):
    import subprocess
    return int(subprocess.run(["git", "-C", str(root), "rev-list", "--count", "HEAD"],
                              capture_output=True, text=True).stdout.strip() or 0)
