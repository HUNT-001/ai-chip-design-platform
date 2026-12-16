"""Verification graph: schema rules and the store (ids, idempotency, journal, snapshots)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ava_graph import schema as S  # noqa: E402
from ava_graph.store import GraphError, GraphStore  # noqa: E402

PROV = ["record:x@abc"]


def _pair(g):
    c, _ = g.upsert_node("Commit", {"sha": "a" * 40}, {"subject": "s"})
    f, _ = g.upsert_node("SourceFile", {"repo": "r", "path": "rtl/alu.sv"})
    return c, f


def test_every_edge_kind_names_known_node_kinds_and_a_strength():
    d = S.describe()
    kinds = {n["kind"] for n in d["nodes"]}
    assert d["schema"] == S.SCHEMA_VERSION
    for e in d["edges"]:
        assert e["src"] in kinds and e["dst"] in kinds, e
        assert e["strength"] in S.STRENGTHS and e["meaning"]


def test_the_relationships_the_brief_names_are_in_the_schema():
    names = {e["kind"] for e in S.describe()["edges"]}
    for k in ("COMMIT_MODIFIES_FILE", "FILE_CONTAINS_MODULE", "MODULE_DEPENDS_ON_MODULE",
              "CAMPAIGN_CONTAINS_TEST", "EXECUTION_RUNS_TEST", "EXECUTION_USES_CONFIGURATION",
              "EXECUTION_PRODUCES_EVIDENCE", "FAILURE_OCCURS_IN_EXECUTION",
              "COMMIT_PRECEDES_FAILURE", "FAILURE_AFFECTS_MODULE",
              "EVIDENCE_SUPPORTS_ASSESSMENT", "BUG_ASSOCIATED_WITH_FAILURE"):
        assert k in names


def test_ids_are_stable_and_depend_only_on_the_natural_key():
    a = S.node_id("Commit", {"sha": "abc"})
    assert a == S.node_id("Commit", {"sha": "abc"})
    assert a != S.node_id("Commit", {"sha": "abd"})
    assert S.ID_RE.match(a)
    # None and the string "None" are different keys
    assert S.node_id("Revision", {"repo": "r", "commit": "c", "dirty": None}) != \
        S.node_id("Revision", {"repo": "r", "commit": "c", "dirty": "None"})


def test_unknown_kinds_and_missing_keys_are_refused():
    with pytest.raises(S.SchemaError):
        S.node_id("Thing", {"id": 1})
    with pytest.raises(S.SchemaError):
        S.node_id("Commit", {})


def test_edges_must_go_the_schema_direction():
    g = GraphStore()
    c, f = _pair(g)
    g.upsert_edge("COMMIT_MODIFIES_FILE", c, f, strength=S.RECORDED, provenance=["git:" + "a" * 40])
    with pytest.raises(S.SchemaError, match="goes Commit -> SourceFile"):
        g.upsert_edge("COMMIT_MODIFIES_FILE", f, c, strength=S.RECORDED, provenance=PROV)


def test_an_edge_cannot_claim_more_strength_than_its_kind_allows():
    g = GraphStore()
    f, _ = g.upsert_node("Failure", {"execution": "x", "index": 0})
    m, _ = g.upsert_node("Module", {"repo": "r", "path": "a.sv", "name": "alu"})
    with pytest.raises(S.SchemaError, match="at best inferred"):
        g.upsert_edge("FAILURE_AFFECTS_MODULE", f, m, strength=S.RECORDED, provenance=PROV)
    g.upsert_edge("FAILURE_AFFECTS_MODULE", f, m, strength=S.INFERRED,
                  provenance=["annotation:test@1"])


@pytest.mark.parametrize("prov", [[], ["no-scheme"], ["record:"], ["record:has space"], [None]])
def test_an_edge_needs_well_formed_provenance(prov):
    g = GraphStore()
    c, f = _pair(g)
    with pytest.raises(S.SchemaError):
        g.upsert_edge("COMMIT_MODIFIES_FILE", c, f, strength=S.RECORDED, provenance=prov)


def test_an_edge_needs_both_ends_to_exist():
    g = GraphStore()
    c, _ = g.upsert_node("Commit", {"sha": "a"})
    with pytest.raises(GraphError, match="does not exist"):
        g.upsert_edge("COMMIT_MODIFIES_FILE", c, S.node_id("SourceFile", {"repo": "r", "path": "x"}),
                      strength=S.RECORDED, provenance=PROV)


def test_upserts_are_idempotent():
    g = GraphStore()
    c, f = _pair(g)
    g.upsert_edge("COMMIT_MODIFIES_FILE", c, f, strength=S.RECORDED, provenance=PROV)
    rev = g.revision
    assert g.upsert_node("Commit", {"sha": "a" * 40}, {"subject": "s"}) == (c, False)
    _, changed = g.upsert_edge("COMMIT_MODIFIES_FILE", c, f, strength=S.RECORDED, provenance=PROV)
    assert not changed and g.revision == rev
    assert g.stats()["edges"] == 1


def test_a_second_source_adds_provenance_and_the_strongest_strength_wins():
    g = GraphStore()
    a, _ = g.upsert_node("Module", {"repo": "r", "path": "a.sv", "name": "a"})
    b, _ = g.upsert_node("Module", {"repo": "r", "path": "b.sv", "name": "b"})
    g.upsert_edge("MODULE_DEPENDS_ON_MODULE", a, b, strength=S.INFERRED, provenance=["file:a.sv@1"])
    eid, changed = g.upsert_edge("MODULE_DEPENDS_ON_MODULE", a, b, strength=S.RECORDED,
                                 provenance=["file:a.sv@2"])
    assert changed
    e = g.edges[eid]
    assert e["strength"] == S.RECORDED and e["provenance"] == ["file:a.sv@1", "file:a.sv@2"]


def test_properties_must_be_plain_data():
    g = GraphStore()
    with pytest.raises(GraphError):
        g.upsert_node("Commit", {"sha": "a"}, {"bad": object()})


def test_snapshot_round_trip_and_journal_replay(tmp_path):
    g = GraphStore()
    c, f = _pair(g)
    g.upsert_edge("COMMIT_MODIFIES_FILE", c, f, strength=S.RECORDED, provenance=PROV,
                  props={"status": "M"})
    snap = tmp_path / "g.json"
    g.save(snap)
    m, _ = g.upsert_node("Module", {"repo": "r", "path": "rtl/alu.sv", "name": "alu"})
    g.upsert_edge("FILE_CONTAINS_MODULE", f, m, strength=S.RECORDED, provenance=["file:rtl/alu.sv@1"])
    assert g.flush_journal(snap) == 2
    h = GraphStore.load(snap)
    assert h.to_dict() == g.to_dict()
    assert h.out(f, "FILE_CONTAINS_MODULE") == [m]
    assert h.inn(f, "COMMIT_MODIFIES_FILE") == [c]


def test_a_tampered_snapshot_is_refused(tmp_path):
    g = GraphStore()
    _pair(g)
    doc = g.to_dict()
    doc["nodes"][0]["props"][list(S.NODE_KINDS[doc["nodes"][0]["kind"]].key)[0]] = "changed"
    with pytest.raises(GraphError, match="does not match its key"):
        GraphStore.from_dict(doc)
    doc = g.to_dict()
    doc["schema"] = "ava-graph/0"
    with pytest.raises(GraphError, match="schema"):
        GraphStore.from_dict(doc)


def test_a_snapshot_edge_that_breaks_the_schema_is_refused():
    g = GraphStore()
    c, f = _pair(g)
    g.upsert_edge("COMMIT_MODIFIES_FILE", c, f, strength=S.RECORDED, provenance=PROV)
    doc = json.loads(json.dumps(g.to_dict()))
    doc["edges"][0]["src"], doc["edges"][0]["dst"] = f, c
    with pytest.raises(S.SchemaError):
        GraphStore.from_dict(doc)
