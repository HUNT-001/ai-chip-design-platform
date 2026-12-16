"""A. Provenance: capture, canonical serialisation, hashing, store, transfer."""
import json
import os
import sys
import threading
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evidence_helpers import make_repo, make_run, needs_git, reseal, git  # noqa: E402

from ava_evidence import manifest as m  # noqa: E402
from ava_evidence import validate as v  # noqa: E402
from ava_evidence.store import DuplicateExecutionId, EvidenceStore, StoreError  # noqa: E402


@needs_git
def test_valid_manifest_captures_what_was_observed(tmp_path):
    repo = make_repo(tmp_path)
    rec, work = make_run(tmp_path, repo=repo)
    assert rec["schema"] == m.SCHEMA
    assert m.re.match(r"^[0-9a-f]{40}$", rec["source"]["commit"])
    assert rec["source"]["dirty"] is False
    assert rec["seed"] == 7
    ex = rec["execution"]
    assert ex["exit_status"] == 0 and ex["outcome"] == "pass"
    assert ex["observed_by"] == "process_exit"
    assert m.parse_utc(ex["ended_at"]) >= m.parse_utc(ex["started_at"])
    assert ex["command"][0] == "{python}"            # recorded unexpanded
    by_path = {a["path"]: a for a in rec["artifacts"]}
    assert by_path["out.txt"]["sha256"] == m.sha256_file(work / "out.txt")
    assert by_path["in.txt"]["role"] == "input" and by_path["core.sv"]["role"] == "source"
    assert rec["test"]["config_sha256"] == m.config_digest({"isa": "rv32imc"})
    res = v.validate(rec, base_dir=work)
    assert res.state == v.COMPLETE, res.to_dict()
    assert res.integrity == "intact"


def test_serialisation_is_deterministic():
    a = {"b": 1, "a": [3, {"z": "é", "y": None}]}
    b = json.loads(json.dumps(a))
    b = {"a": b["a"], "b": b["b"]}
    assert m.canonical_json(a) == m.canonical_json(b)
    assert m.canonical_json(a) == '{"a":[3,{"y":null,"z":"é"}],"b":1}'.encode("utf-8")
    rec = m.new_record(activity="replay", test_id="x", execution_id="exec-000001")
    s1, s2 = m.seal(rec), m.seal(json.loads(m.dumps(m.seal(rec))))
    assert s1["record_digest"] == s2["record_digest"]
    assert m.dumps(s1) == m.dumps(s2)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), {1, 2}, b"bytes", object()])
def test_non_json_values_are_refused_not_stringified(bad):
    with pytest.raises(m.RecordError):
        m.canonical_json({"x": bad})


@needs_git
def test_missing_metadata_is_not_invalid_metadata(tmp_path):
    rec, work = make_run(tmp_path, repo=make_repo(tmp_path))
    missing = reseal({**rec, "seed": None})
    res = v.validate(missing, base_dir=work)
    assert res.state == v.INCOMPLETE and "missing:seed" in res.codes("missing")
    invalid = reseal({**rec, "seed": "7"})
    res = v.validate(invalid, base_dir=work)
    assert res.state == v.INVALID and "invalid:seed" in res.codes("invalid")
    no_commit = reseal({**rec, "source": {**rec["source"], "commit": None}})
    assert "missing:source.commit" in v.validate(no_commit).codes("missing")
    bad_commit = reseal({**rec, "source": {**rec["source"], "commit": "xyz"}})
    assert "invalid:source.commit" in v.validate(bad_commit).codes("invalid")


@needs_git
def test_missing_optional_field_does_not_invalidate(tmp_path):
    rec, work = make_run(tmp_path, repo=make_repo(tmp_path))
    assert rec["campaign_id"] is None
    res = v.validate(rec, base_dir=work)
    assert res.state == v.COMPLETE
    assert "missing:campaign_id" in res.codes("info")


@needs_git
def test_changed_source_is_detected(tmp_path):
    rec, work = make_run(tmp_path, repo=make_repo(tmp_path))
    (work / "core.sv").write_text("module core; wire x; endmodule\n", encoding="utf-8")
    res = v.validate(rec, base_dir=work)
    assert res.state == v.INVALID and res.integrity == "broken"
    assert "invalid:artifact_modified:core.sv" in res.codes()


@pytest.mark.parametrize("bad_hash", ["abc", "G" * 64, "A" * 64, 123])
def test_invalid_hash_values(tmp_path, bad_hash):
    rec, _ = make_run(tmp_path)
    arts = [dict(a) for a in rec["artifacts"]]
    arts[0]["sha256"] = bad_hash
    res = v.validate(reseal({**rec, "artifacts": arts}))
    assert res.state == v.INVALID
    assert any(c.startswith("invalid:artifact_hash:") for c in res.codes())


def test_edit_after_sealing_is_detected(tmp_path):
    rec, _ = make_run(tmp_path, exit_code=1)
    forged = json.loads(m.dumps(rec))
    forged["execution"]["exit_status"] = 0
    forged["execution"]["outcome"] = "pass"
    res = v.validate(forged)
    assert res.state == v.INVALID and "invalid:record_digest" in res.codes()


def test_duplicate_execution_ids(tmp_path):
    store = EvidenceStore(tmp_path / "store")
    rec, _ = make_run(tmp_path)
    assert store.put(rec) == "stored"
    assert store.put(rec) == "exists"
    other = reseal({**rec, "seed": 8})
    with pytest.raises(DuplicateExecutionId):
        store.put(other)
    assert store.get(rec["execution_id"])["record_digest"] == rec["record_digest"]


def test_concurrent_writers_of_one_id_store_exactly_one(tmp_path):
    store = EvidenceStore(tmp_path / "store")
    rec, _ = make_run(tmp_path)
    variants = [reseal({**rec, "seed": s}) for s in range(10, 26)]
    outcomes = []

    def put(r):
        try:
            outcomes.append(store.put(r))
        except DuplicateExecutionId:
            outcomes.append("dup")

    threads = [threading.Thread(target=put, args=(r,)) for r in variants]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert outcomes.count("stored") == 1 and outcomes.count("dup") == len(variants) - 1
    stored = store.get(rec["execution_id"])
    assert stored["record_digest"] == m.record_digest(stored)


def test_store_refuses_unsealed_and_unsafe_ids(tmp_path):
    store = EvidenceStore(tmp_path / "store")
    rec, _ = make_run(tmp_path)
    with pytest.raises(StoreError):
        store.put({k: v_ for k, v_ in rec.items() if k != "record_digest"})
    with pytest.raises(StoreError):
        store.put(reseal({**rec, "execution_id": "../../etc/x"}))
    assert store.get("../../etc/passwd") is None


@pytest.mark.parametrize("path", ["../x", "/etc/passwd", "C:/x", "a/../../b", "a\\b", "./a", ""])
def test_artifact_paths_cannot_escape(tmp_path, path):
    with pytest.raises(m.RecordError):
        m.artifact(tmp_path, path, "input")
    rec, _ = make_run(tmp_path)
    arts = [dict(a) for a in rec["artifacts"]]
    arts[0]["path"] = path
    assert v.validate(reseal({**rec, "artifacts": arts})).state == v.INVALID


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_symlink_out_of_base_is_refused(tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    (tmp_path / "secret").write_text("x", encoding="utf-8")
    try:
        (base / "link").symlink_to(tmp_path / "secret")
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create symlinks (Windows without developer mode)")
    with pytest.raises(m.RecordError):
        m.resolve_inside(base, "link")


def test_remote_url_credentials_are_not_recorded():
    assert m._strip_credentials("https://user:tok@github.com/o/r.git") == "https://github.com/o/r.git"
    assert m._strip_credentials("git@github.com:o/r.git") == "git@github.com:o/r.git"


@needs_git
def test_dirty_tree_is_recorded_and_flagged(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "core.sv").write_text("module core; wire y; endmodule\n", encoding="utf-8")
    (repo / "new_untracked.py").write_text("x = 1\n", encoding="utf-8")
    ident = m.git_identity(repo)
    assert ident["dirty"] is True
    assert {"core.sv", "new_untracked.py"} <= set(ident["dirty_paths"])
    rec, work = make_run(tmp_path, repo=repo)
    res = v.validate(rec, base_dir=work)
    assert "weak:source.dirty" in res.codes("warning")


def test_environment_capture_has_no_variables_or_names():
    env = m.environment()
    assert set(env) == {"os", "os_release", "machine", "python"}


@needs_git
def test_transfer_preserves_provenance(tmp_path):
    rec, work = make_run(tmp_path, repo=make_repo(tmp_path))
    a = EvidenceStore(tmp_path / "a")
    a.put(rec)
    assert set(a.add_artifacts(rec, work).values()) == {"stored"}
    out = a.export_bundle([rec["execution_id"]], tmp_path / "bundle.zip")
    b = EvidenceStore(tmp_path / "b")
    rep = b.import_bundle(tmp_path / "bundle.zip", label="laptop")
    assert rep["stored"] == [rec["execution_id"]] and not rep["refused"]
    got = b.get(rec["execution_id"])
    assert m.dumps(got) == m.dumps(rec)                     # byte-identical
    origin = b.import_origin(rec["execution_id"])
    assert origin["bundle_sha256"] == out["sha256"] and origin["label"] == "laptop"
    bases = b.checkout(rec["execution_id"], tmp_path / "restored")
    res = v.validate(got, base_dir=bases)
    assert res.state == v.COMPLETE and res.integrity == "intact"


def _bundle(path, members):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)


@pytest.mark.parametrize("name", ["../evil.json", "/abs.json", "records/../../x.json",
                                  "notes.txt", "records/a.json"])
def test_bundle_with_unexpected_members_is_refused(tmp_path, name):
    _bundle(tmp_path / "b.zip", {"bundle.json": json.dumps({"bundle_schema": "ava-evidence-bundle/1.0",
                                                           "records": {}}), name: "{}"})
    with pytest.raises(StoreError):
        EvidenceStore(tmp_path / "s").import_bundle(tmp_path / "b.zip")


def test_bundle_with_altered_record_or_artifact_is_refused(tmp_path):
    rec, _ = make_run(tmp_path)
    eid = rec["execution_id"]
    forged = json.loads(m.dumps(rec))
    forged["execution"]["outcome"] = "fail"
    wrong = "0" * 64
    _bundle(tmp_path / "b.zip", {
        "bundle.json": m.dumps({"bundle_schema": "ava-evidence-bundle/1.0",
                                "records": {eid: rec["record_digest"]}, "artifacts": {}}),
        f"records/{eid}.json": m.dumps(forged),
        f"artifacts/{wrong}": b"not that content"})
    store = EvidenceStore(tmp_path / "s")
    rep = store.import_bundle(tmp_path / "b.zip")
    assert eid in rep["refused"] and store.get(eid) is None
    assert wrong in rep["artifacts"]["refused"]
    assert not (store.artifacts_dir / wrong).exists()


def test_deeply_nested_json_is_refused_not_crashing(tmp_path):
    store = EvidenceStore(tmp_path / "s")
    store.records_dir.mkdir(parents=True)
    (store.records_dir / "deep-record-1.json").write_text("[" * 100000 + "]" * 100000, encoding="utf-8")
    assert store.get("deep-record-1") is None
    _bundle(tmp_path / "b.zip", {"bundle.json": "[" * 100000 + "]" * 100000})
    with pytest.raises(StoreError):
        store.import_bundle(tmp_path / "b.zip")


def test_bundle_with_a_link_member_is_refused(tmp_path):
    zi = zipfile.ZipInfo("records/linked-record-1.json")
    zi.external_attr = (0o120777 << 16)                     # a symlink entry
    with zipfile.ZipFile(tmp_path / "b.zip", "w") as z:
        z.writestr("bundle.json", json.dumps({"bundle_schema": "ava-evidence-bundle/1.0",
                                              "records": {}}))
        z.writestr(zi, "/etc/passwd")
    with pytest.raises(StoreError):
        EvidenceStore(tmp_path / "s").import_bundle(tmp_path / "b.zip")


def test_bundle_size_limits_are_enforced(tmp_path, monkeypatch):
    import ava_evidence.store as st
    monkeypatch.setattr(st, "MAX_MEMBER_BYTES", 10)
    _bundle(tmp_path / "b.zip", {"bundle.json": json.dumps({"bundle_schema": "ava-evidence-bundle/1.0",
                                                           "records": {}}),
                                 "artifacts/" + "a" * 64: b"x" * 11})
    with pytest.raises(StoreError):
        EvidenceStore(tmp_path / "s").import_bundle(tmp_path / "b.zip")
