"""Day 6 regression intelligence, checked against the labelled synthetic history
in ava_graph.intel.scenarios.  The labels were written before the engines and
describe what the fixture was built to contain; passing them shows the engines
recover that, not real-world accuracy."""
import copy
import json
import secrets
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evidence_helpers import HAVE_GIT  # noqa: E402

pytestmark = pytest.mark.skipif(not HAVE_GIT, reason="git not installed")

from ava_graph import api, forge  # noqa: E402
from ava_graph import queries as Q  # noqa: E402
from ava_graph.intel import clusters as CL  # noqa: E402
from ava_graph.intel import explain as E  # noqa: E402
from ava_graph.intel import history as H  # noqa: E402
from ava_graph.intel import impact as IM  # noqa: E402
from ava_graph.intel import investigate as I  # noqa: E402
from ava_graph.intel import recommend as R  # noqa: E402
from ava_graph.intel import scenarios as SC  # noqa: E402

L = SC.LABELS


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    w = SC.build(tmp_path_factory.mktemp("scenario"))
    yield w
    SC.cleanup(w)


def sha(w, c):
    return w["commits"][c][:12] if c else None


# ── the fixture itself ──────────────────────────────────────────────────
def test_the_fixture_is_what_it_claims(world):
    g = world["graph"]
    st = g.stats()["node_kinds"]
    assert st["Execution"] == 35 and st["Failure"] == 11 and st["Commit"] == 4  # 2 reproductions
    trust = {k: g.nodes[g.find("Execution", id=e)]["props"]["trust"] for k, e in world["executions"].items()}
    assert trust[("n2", "t-shift", 1)] == "CONTRADICTORY"
    assert {trust[k] for k in trust if k != ("n2", "t-shift", 1)} <= {"SUPPORTED", "FAILED"}
    dirty = H.facts(g, g.find("Execution", id=world["executions"][("n2", "t-lsu", 1)]))
    assert dirty["dirty"] is True
    assert all(len(g.out(f, "FAILURE_AFFECTS_MODULE")) == 1 for f in g.of_kind("Failure"))


def test_fixture_reports_satisfy_the_forge_contract(world):
    for rec, work in world["runs"].values():
        body = (work / "bug_report.json").read_bytes()
        rep = forge.parse_report(body)
        assert rep["status"] in ("failed", "passed")
        ev = forge.forge_event(world["graph"], rec["execution_id"])
        assert forge.parse_report(forge.forge_body(ev, body))
        assert (ev["ci"] is None) == (rec["execution_id"] == world["executions"][("n2", "t-lsu", 1)])


# ── regression detection ────────────────────────────────────────────────
@pytest.mark.parametrize("pair", list(L["compare"]))
def test_campaign_comparison_matches_the_labels(world, pair):
    r = H.compare_campaigns(world["graph"], *pair)
    got = {row["test"]: (row["status"], (row.get("cause") or {}).get("cause")) for row in r["tests"]}
    assert got == L["compare"][pair]


def test_regression_events_classify_every_pass_to_fail_step(world):
    ev = {e["test"]: e["cause"] for e in H.regression_events(world["graph"])}
    assert ev == {"t-add": "source_change", "t-addi": "source_change", "t-csr": "environment_or_configuration",
                  "t-lsu": "insufficient_provenance", "t-mul": "intermittent",
                  "t-shift": "contradictory_evidence"}
    alu = [e for e in H.regression_events(world["graph"]) if e["test"] == "t-add"][0]
    assert alu["repo_files_changed"] == ["rtl/alu.sv"]


def test_a_regression_names_only_the_commit_that_changed_what_it_read(world):
    r = H.compare_campaigns(world["graph"], "n1", "n2")
    row = next(x for x in r["tests"] if x["test"] == "t-add")
    shas = [c["sha"] for c in row["cause"]["commits_that_changed_what_it_read"]]
    assert shas == [sha(world, "c2")]
    # c3 only edits the README and comes before the n3 failures: it is never a candidate
    for key in (("n3", "t-add", 1), ("n3", "t-csr", 1)):
        inv = I.investigate(world["graph"], SC.failure_of(world, key))
        assert all(c["sha"] != sha(world, "c3") for h in inv["hypotheses"] for c in h["commits"])


def test_compare_revisions_and_executions(world):
    g = world["graph"]
    r = H.compare_revisions(g, sha(world, "c1"), sha(world, "c2"))
    assert set(r["regressions"]) == {"t-add", "t-addi"}
    e = H.compare_executions(g, world["executions"][("n1", "t-add", 1)], world["executions"][("n2", "t-add", 1)])
    assert e["status"] == "new_failure" and e["cause"]["cause"] == "source_change"
    with pytest.raises(Exception):
        H.compare_executions(g, world["executions"][("n1", "t-add", 1)], world["executions"][("n1", "t-mul", 1)])


def test_repeated_failures_span_campaigns(world):
    rep = {r["mnemonic"]: sorted(r["campaigns"]) for r in H.repeated_failures(world["graph"])}
    assert rep == {"add": ["n2", "n3"], "addi": ["n2", "n3"], "csrrw": ["n3", "n4"]}


# ── clustering ──────────────────────────────────────────────────────────
def test_clustering_scores_are_what_the_design_documents(world):
    g = world["graph"]
    truth = L["clusters"]
    fid = {k: SC.failure_of(world, k) for k in truth}
    gold = {fid[k]: v for k, v in truth.items()}
    s = {lvl: CL.pairwise_scores(CL.cluster(g, list(gold), lvl), gold) for lvl in CL.LEVELS}
    assert s["exact"]["precision"] == 1.0 and s["exact"]["recall"] < 1.0
    assert s["normalized"]["f1"] == 1.0 and s["module"]["f1"] == 1.0
    assert s["module_family"]["recall"] == 1.0 and s["module_family"]["pairs_false_positive"] > 0
    assert s["conditions"]["precision"] < 0.5


def test_related_failures_name_the_level(world):
    rel = CL.related_failures(world["graph"], SC.failure_of(world, ("n2", "t-add", 1)))
    assert set(rel) >= {"exact", "normalized", "module"}
    # the other failures with the exact signature: its reproduction and the same test in n3
    assert set(rel["exact"]["failures"]) == {SC.failure_of(world, ("n2", "t-add", 2)),
                                             SC.failure_of(world, ("n3", "t-add", 1))}


# ── root-cause investigation ────────────────────────────────────────────
@pytest.mark.parametrize("key", list(L["rootcause"]))
def test_investigation_tier_matches_the_labels(world, key):
    tier, kind, commit = L["rootcause"][key]
    inv = I.investigate(world["graph"], SC.failure_of(world, key))
    c = inv["conclusion"]
    assert (c["tier"], c["kind"], c["commit"]) == (tier, kind, sha(world, commit))
    assert c["is_verified_fact"] is False
    for h in inv["hypotheses"]:
        assert h["id"].startswith("H") and h["tier"] in I.TIERS
        for k in ("suspected_cause", "supporting_evidence", "contradicting_evidence", "relationships_traversed",
                  "commits", "modules", "tier_rationale", "missing_evidence", "recommended_investigation"):
            assert k in h
        assert h["relationships_traversed"][0]["edge"] == "FAILURE_OCCURS_IN_EXECUTION"


def test_a_confounded_failure_is_not_confirmed_and_history_contradicts_the_environment(world):
    inv = I.investigate(world["graph"], SC.failure_of(world, ("n3", "t-add", 1)))
    assert inv["comparison"]["class"] == "confounded"
    env = next(h for h in inv["hypotheses"] if h["kind"] == "environment")
    assert env["tier"] == "weak"
    assert any(c["execution"] == world["executions"][("n2", "t-add", 1)] for c in env["contradicting_evidence"])


def test_weak_records_gate_every_hypothesis(world):
    for key in (("n2", "t-lsu", 1), ("n2", "t-shift", 1)):
        inv = I.investigate(world["graph"], SC.failure_of(world, key))
        assert inv["gate"] and {h["tier"] for h in inv["hypotheses"]} == {"insufficient_evidence"}


def test_a_later_pass_on_fixed_sources_does_not_contradict_the_commit(world):
    inv = I.investigate(world["graph"], SC.failure_of(world, ("n3", "t-add", 1)))
    commit = next(h for h in inv["hypotheses"] if h["kind"] == "commit")
    assert commit["contradicting_evidence"] == []
    fixes = inv["history"]["fixes_of_this_signature"]
    assert any(f["then_passed"] == world["executions"][("n4", "t-add", 1)]
               and f["sources_changed"] == ["rtl/alu.sv"] for f in fixes)



# ── a weak or dirty baseline (the passing side) ─────────────────────────
def _weakened(world, keys, mode):
    """A copy of the fixture graph where the passing runs in ``keys`` are weak
    (trust INCOMPLETE) or dirty (their revision marked dirty).  The revision is
    shared by every run at that commit, so ``dirty`` weakens all of them."""
    g = copy.deepcopy(world["graph"])
    for k in keys:
        x = g.find("Execution", id=world["executions"][k])
        if mode == "trust":
            g.nodes[x]["props"]["trust"] = "INCOMPLETE"
        else:
            g.nodes[Q.revision_of(g, x)[1]]["props"]["dirty"] = True
    return g


@pytest.mark.parametrize("mode", ["trust", "dirty"])
def test_a_pass_on_a_weak_or_dirty_record_is_caveated(world, mode):
    ex = world["executions"]
    g = _weakened(world, [("n1", "t-sub", 1), ("n4", "t-add", 1)], mode)
    stable = H.compare_executions(g, ex[("n1", "t-sub", 1)], ex[("n2", "t-sub", 1)])
    assert stable["status"] == "stable_pass"
    assert "passing" in stable.get("caveat", "") and ex[("n1", "t-sub", 1)] in stable["caveat"]
    fixed = H.compare_executions(g, ex[("n3", "t-add", 1)], ex[("n4", "t-add", 1)])
    assert fixed["status"] == "fixed"
    assert "passing" in fixed.get("caveat", "") and ex[("n4", "t-add", 1)] in fixed["caveat"]
    clean = H.compare_executions(world["graph"], ex[("n1", "t-sub", 1)], ex[("n2", "t-sub", 1)])
    assert "caveat" not in clean


@pytest.mark.parametrize("mode", ["trust", "dirty"])
def test_a_weak_or_dirty_baseline_names_no_commit(world, mode):
    ex = world["executions"]
    g = _weakened(world, [("n1", "t-add", 1)], mode)
    inv = I.investigate(g, SC.failure_of(world, ("n2", "t-add", 1)))
    assert inv["gate"] is None
    assert inv["comparison"]["baseline"] == ex[("n1", "t-add", 1)]
    c = inv["conclusion"]
    assert c["tier"] not in ("confirmed", "strongly_supported") and c["commit"] is None
    commit = next(h for h in inv["hypotheses"] if h["kind"] == "commit")
    assert commit["tier"] == "weak"
    assert inv.get("baseline_gate") and inv["baseline_gate"] in commit["missing_evidence"]
    # the new_failure classification is unchanged: the comparison already says so
    row = H.compare_executions(g, ex[("n1", "t-add", 1)], ex[("n2", "t-add", 1)])
    assert row["status"] == "new_failure" and row["cause"]["cause"] == "insufficient_provenance"
    assert I.investigate(world["graph"], SC.failure_of(world, ("n2", "t-add", 1))).get("baseline_gate") is None


# ── impact and recommendations ──────────────────────────────────────────
@pytest.mark.parametrize("path", list(L["impact"]))
def test_impact_matches_the_labels_and_every_test_has_a_path(world, path):
    r = IM.change_impact(world["graph"], files=[path])
    direct, inferred = L["impact"][path]
    assert {t["test"] for t in r["tests"]["direct"]} == direct
    assert {t["test"] for t in r["tests"]["inferred"]} == inferred
    for t in r["tests"]["direct"] + r["tests"]["inferred"]:
        assert t["rules"] and all(e["path"] for e in t["evidence"])
    assert all(n["why"] for n in r["tests"]["not_affected"])


def test_impact_of_a_commit_and_of_a_module(world):
    g = world["graph"]
    by_commit = IM.change_impact(g, commit=sha(world, "c2"))
    assert {t["test"] for t in by_commit["tests"]["direct"]} == L["impact"]["rtl/alu.sv"][0]
    assert [e["test"] for e in by_commit["historical_regressions_on_these_files"]] == ["t-add", "t-addi"]
    docs = IM.change_impact(g, commit=sha(world, "c3"))
    assert docs["tests"]["direct"] == [] and docs["modules"]["direct"] == []
    by_mod = IM.change_impact(g, modules=["mul"])
    assert [m["module"] for m in by_mod["modules"]["transitive"]] == ["alu", "top"]


@pytest.mark.parametrize("path", list(L["recommend"]))
def test_recommendations_match_the_labels(world, path):
    mand, excl = L["recommend"][path]
    r = R.recommend_tests(world["graph"], files=[path])
    assert {x["test"] for x in r["recommendations"] if x["priority"] == "mandatory"} == mand
    assert {x["test"] for x in r["excluded"]} == excl
    for x in r["recommendations"]:
        assert x["status"].startswith("not run") and x["why_selected"] and x["diagnostic_value"]


def test_an_intermittent_test_is_recommended_with_repeats(world):
    r = R.recommend_tests(world["graph"], files=["rtl/mul.sv"])
    mul = next(x for x in r["recommendations"] if x["test"] == "t-mul")
    assert mul["repeats"] == R.REPEATS_FOR_INTERMITTENT and mul["history"]["intermittent"]


def test_a_recommendation_never_claims_more_history_than_was_recorded(world):
    for path in ("rtl/alu.sv", "rtl/mul.sv"):
        r = R.recommend_tests(world["graph"], files=[path])
        for x in r["recommendations"]:
            runs = x["history"]["recorded_runs"]
            if runs:
                assert "no recorded run" not in x["why_selected"] + x["diagnostic_value_why"]
            else:
                assert "no recorded failure" not in x["diagnostic_value_why"]
            assert len(set(x["why_selected"].split("; "))) == len(x["why_selected"].split("; "))


# ── explanations and the API ────────────────────────────────────────────
def test_explanations_label_every_item_and_render_ascii(world):
    eid = world["executions"][("n2", "t-add", 1)]
    doc = E.explain_execution(world["graph"], eid)
    assert doc["keys"]["run"] == eid and doc["disclaimer"]
    for sec in ("what_failed", "what_changed", "what_could_be_related", "hypotheses", "affected_modules",
                "next_tests"):
        assert doc[sec], sec
        assert all(i["kind"] in ("recorded", "derived", "inferred", "hypothesis") for i in doc[sec])
    assert all(i["kind"] == "hypothesis" for i in doc["hypotheses"])
    md = E.render_markdown(doc)
    md.encode("ascii")
    assert "not verified causes" in md
    sig = doc["keys"]["signatures"][0]
    by_sig = E.explain_signature(world["graph"], sig)
    assert by_sig["keys"]["run"] == world["executions"][("n3", "t-add", 1)]
    assert E.explain_signature(world["graph"], "0" * 12)["known"] is False


def test_the_explanation_carries_forges_test_key_when_given_the_report(world):
    eid = world["executions"][("n2", "t-add", 1)]
    _, work = world["runs"][eid]
    rep = json.loads((work / "bug_report.json").read_text(encoding="utf-8"))
    doc = E.explain_execution(world["graph"], eid, report=rep)
    assert doc["keys"]["test_key"] == forge.test_key(rep)


@pytest.mark.parametrize("op,args", [
    ("compare_campaigns", {"base": "n1", "new": "n2"}),
    ("compare_executions", {"base": "fx-n1-t-add-1", "new": "fx-n2-t-add-1"}),
    ("regression_events", {}),
    ("cluster_failures", {"level": "module"}),
    ("investigate_failure", {"execution_id": "fx-n2-t-add-1", "index": 0}),
    ("change_impact", {"files": ["rtl/alu.sv"]}),
    ("recommend_tests", {"files": ["rtl/csr.sv"]}),
    ("explain_execution", {"execution_id": "fx-n3-t-csr-1", "format": "markdown"}),
])
def test_day6_operations_are_reader_operations(world, op, args):
    tok = secrets.token_hex(8)
    svc = api.GraphService(world["graph"], {api.hash_token(tok): "reader"}, rate_per_minute=10**6)
    res = svc.handle(tok, {"op": op, "args": args})
    assert res["ok"], res


@pytest.mark.parametrize("op,args", [
    ("change_impact", {}), ("change_impact", {"files": "rtl/alu.sv"}),
    ("cluster_failures", {"level": "vibes"}), ("explain_execution", {"execution_id": "bad id"}),
    ("compare_executions", {"base": "nope", "new": "fx-n1-t-add-1"}),
])
def test_day6_operations_refuse_bad_arguments(world, op, args):
    tok = secrets.token_hex(8)
    svc = api.GraphService(world["graph"], {api.hash_token(tok): "reader"}, rate_per_minute=10**6)
    res = svc.handle(tok, {"op": op, "args": args})
    assert not res["ok"]
