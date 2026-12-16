"""Verification graph audit: it finds the faults it is meant to find and changes nothing."""
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from evidence_helpers import HAVE_GIT  # noqa: E402

from ava_evidence import manifest as m  # noqa: E402
from ava_graph import audit, schema as S  # noqa: E402
from ava_graph.store import GraphStore  # noqa: E402


def _checks(r, sev):
    return {f["check"] for f in r["findings"] if f["severity"] == sev}


def _mods(g, *names):
    return [g.upsert_node("Module", {"repo": "r", "path": f"{n}.sv", "name": n})[0] for n in names]


def test_a_clean_graph_passes_and_is_not_changed():
    g = GraphStore()
    a, b = _mods(g, "a", "b")
    g.upsert_edge("MODULE_DEPENDS_ON_MODULE", a, b, strength=S.RECORDED, provenance=["file:a.sv@1"])
    before = json.dumps(g.to_dict(), sort_keys=True)
    r = audit.audit(g)
    assert r["ok"] and r["errors"] == 0
    assert json.dumps(g.to_dict(), sort_keys=True) == before


def test_a_module_cycle_is_a_warning_and_a_commit_cycle_an_error():
    g = GraphStore()
    a, b = _mods(g, "a", "b")
    for s, d in ((a, b), (b, a)):
        g.upsert_edge("MODULE_DEPENDS_ON_MODULE", s, d, strength=S.RECORDED, provenance=["file:x@1"])
    r = audit.audit(g)
    assert r["ok"] and "cycles" in _checks(r, "warning")
    c1, _ = g.upsert_node("Commit", {"sha": "1"})
    c2, _ = g.upsert_node("Commit", {"sha": "2"})
    for s, d in ((c1, c2), (c2, c1)):
        g.upsert_edge("COMMIT_CHILD_OF", s, d, strength=S.RECORDED, provenance=["git:x"])
    r = audit.audit(g)
    assert not r["ok"] and "cycles" in _checks(r, "error")


def test_a_tampered_id_a_dangling_edge_and_a_forged_strength_are_errors():
    g = GraphStore()
    a, b = _mods(g, "a", "b")
    eid, _ = g.upsert_edge("MODULE_DEPENDS_ON_MODULE", a, b, strength=S.RECORDED,
                           provenance=["file:a.sv@1"])
    g.nodes[a]["props"]["name"] = "renamed"                    # id no longer matches its key
    f, _ = g.upsert_node("Failure", {"execution": "x", "index": 0})
    e2, _ = g.upsert_edge("FAILURE_AFFECTS_MODULE", f, b, strength=S.INFERRED,
                          provenance=["annotation:t@1"])
    g.edges[e2]["strength"] = S.RECORDED                       # stronger than its kind allows
    g.edges[eid]["dst"] = "Module:" + "0" * 20                 # dangling, index now stale
    r = audit.audit(g)
    assert not r["ok"]
    assert {"ids", "references", "edge_rules"} <= _checks(r, "error")


def test_control_characters_in_untrusted_metadata_are_reported():
    g = GraphStore()
    c, _ = g.upsert_node("Commit", {"sha": "1"}, {"subject": "fine"})
    g.nodes[c]["props"]["subject"] = "bad\x1b[31m"
    r = audit.audit(g)
    assert "properties" in _checks(r, "warning")


@pytest.mark.skipif(not HAVE_GIT, reason="git not installed")
def test_trust_that_disagrees_with_its_assessment_is_an_error(tmp_path):
    import graph_helpers as H
    g, _, runs, _ = H.scenario(tmp_path)
    assert audit.audit(g)["ok"]
    x = g.find("Execution", id=runs["bad"][0]["execution_id"])
    g.nodes[x]["props"]["trust"] = "VERIFIED"                   # more authority than the record has
    r = audit.audit(g)
    assert not r["ok"] and "trust" in _checks(r, "error")


@pytest.mark.skipif(not HAVE_GIT, reason="git not installed")
def test_records_on_disk_that_changed_or_are_missing_are_reported(tmp_path):
    import graph_helpers as H
    g, _, runs, _ = H.scenario(tmp_path)
    roots = tmp_path / "runs"
    for d in ("a", "b"):
        (roots / d).mkdir(parents=True)
    rec = runs["bad"][0]
    (roots / "a" / "execution_record.json").write_bytes(m.dumps(m.seal({**rec, "seed": 5})))
    other = runs["good"][0]
    (roots / "b" / "execution_record.json").write_bytes(
        m.dumps({**other, "execution_id": "not-in-graph"}))
    r = audit.audit(g, [roots])
    stale = [f for f in r["findings"] if f["check"] == "stale"]
    assert any(f["severity"] == "warning" and "digest differs" in f["message"] for f in stale)
    info = [f for f in stale if f["severity"] == "info"][0]
    assert info["checked"] == 2 and info["not_in_graph"] == 1


def test_a_hub_node_is_flagged_as_an_expensive_traversal(monkeypatch):
    monkeypatch.setattr(audit, "HUB_LIMIT", 3)
    g = GraphStore()
    r_, _ = g.upsert_node("Repository", {"url": "r"})
    for i in range(5):
        f, _ = g.upsert_node("SourceFile", {"repo": "r", "path": f"{i}.sv"})
        g.upsert_edge("FILE_IN_REPOSITORY", f, r_, strength=S.RECORDED, provenance=["git:x"])
    assert "expensive_traversal" in _checks(audit.audit(g), "warning")
