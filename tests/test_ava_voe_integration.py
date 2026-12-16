"""D. AVA -> record -> VOE intake: ingestion, validation, lookup, trust, errors.

The AVA run directories here are synthetic: hand-written files in AVA's
formats, labelled as such.  No simulator runs in these tests.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evidence_helpers import ROOT, make_repo, make_run, reseal  # noqa: E402

sys.path.insert(0, str(ROOT / "voe"))
sys.path.insert(0, str(ROOT / "phase3"))
from ava_evidence import ava_adapter, manifest as m, trust as t, validate as v  # noqa: E402
from evidence_intake import EvidenceIntake  # noqa: E402
from evidence_channels import Evidence, verify_witness  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
SYNTHETIC = "synthetic test fixture, not a real AVA run"


def ava_run_dir(tmp, status="completed", bugs=(), seed=42, with_timing=True, conf=None):
    run = tmp / f"run-{status}-{len(bugs)}"
    run.mkdir()
    (run / "rtl_commit.jsonl").write_text('{"pc":"0x80000000"}\n', encoding="utf-8")
    (run / "iss_commit.jsonl").write_text('{"pc":"0x80000000"}\n', encoding="utf-8")
    (run / "test.elf").write_bytes(b"\x7fELF synthetic")
    rtl = tmp / "rtl" / "core.sv"
    rtl.parent.mkdir(exist_ok=True)
    rtl.write_text("module core; endmodule\n", encoding="utf-8")
    manifest = {"schema_version": "2.1.0", "run_id": f"seed_{seed}_20261216_110000",
                "rtl_sources": [str(rtl)], "dut_module": "core", "note": SYNTHETIC}
    if with_timing:
        manifest["started_at"] = "2026-12-16T11:00:00Z"
    (run / "run_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    results = {"run_id": f"seed_{seed}_20261216_110000", "status": status,
               "semantic_map": {"dut_module": "core"},
               "initial_results": {"bugs": list(bugs)},
               "metadata": {"version": "AVA-v4.0.1", "seed": seed, "isa": "rv32imc",
                            "timestamp": "2026-12-16T11:00:09.000000+00:00" if with_timing else None,
                            "note": SYNTHETIC}}
    (run / "ava_results_core_20261216_110009.json").write_text(json.dumps(results), encoding="utf-8")
    if conf:
        (run / "confidence_report.json").write_text(json.dumps(conf), encoding="utf-8")
    return run


TOOLS = [{"name": "verilator", "version": "Verilator 5.020 (synthetic)"},
         {"name": "spike", "version": "1.1.1-dev (synthetic)"}]


def test_ava_run_without_tool_versions_is_honestly_incomplete(tmp_path):
    run = ava_run_dir(tmp_path)
    rec, report = ava_adapter.record_from_ava_run(run, repo=make_repo(tmp_path))
    res = v.validate(rec, base_dir=run)
    assert res.state == v.INCOMPLETE
    assert "missing:tool_version:rtl_simulator" in res.codes("missing")
    assert any(g["field"] == "tools" for g in report["gaps"])
    assert rec["execution_id"] == "seed_42_20261216_110000" and rec["producer"] == "ava"


def test_ava_run_with_measured_tools_is_complete_and_supported(tmp_path):
    run = ava_run_dir(tmp_path)
    rec, _ = ava_adapter.record_from_ava_run(run, repo=make_repo(tmp_path), tools=TOOLS)
    res = v.validate(rec, base_dir=run)
    assert res.state == v.COMPLETE, res.to_dict()
    assert len(list((run / "inputs" / "rtl").glob("*_core.sv"))) == 1   # copied in, then hashed
    a = t.assess(rec, base_dir=run)
    assert a.overall == t.SUPPORTED and a.reproducibility == "NOT_VERIFIED"


@pytest.mark.parametrize("status,overall", [("failed", t.FAILED), ("incomplete", t.INCOMPLETE)])
def test_ava_status_maps_to_trust(tmp_path, status, overall):
    run = ava_run_dir(tmp_path, status=status)
    rec, _ = ava_adapter.record_from_ava_run(run, repo=make_repo(tmp_path), tools=TOOLS)
    assert t.assess(rec, base_dir=run).overall == overall


def test_completed_status_with_recorded_bugs_is_contradictory(tmp_path):
    run = ava_run_dir(tmp_path, bugs=[{"kind": "reg_mismatch"}])
    rec, _ = ava_adapter.record_from_ava_run(run, repo=make_repo(tmp_path), tools=TOOLS)
    res = v.validate(rec, base_dir=run)
    assert res.state == v.CONTRADICTORY
    assert "contradiction:observation:ava-results.bugs" in res.codes()


def test_verified_confidence_band_is_not_trust_evidence(tmp_path):
    run = ava_run_dir(tmp_path, status="incomplete", conf={"band": "VERIFIED", "score": 1.0})
    rec, report = ava_adapter.record_from_ava_run(run, repo=make_repo(tmp_path), tools=TOOLS)
    assert t.assess(rec, base_dir=run).overall == t.INCOMPLETE
    assert any(g["field"] == "confidence_report.band" for g in report["gaps"])


def test_empty_run_dir_still_yields_an_inspectable_record(tmp_path):
    run = tmp_path / "empty"
    run.mkdir()
    rec, report = ava_adapter.record_from_ava_run(run)
    assert rec["record_digest"] == m.record_digest(rec)
    assert t.assess(rec, base_dir=run).overall == t.UNVERIFIED
    assert report["gaps"]


def test_replay_evidence_migration(tmp_path):
    out = tmp_path / "replay"
    proc = subprocess.run([sys.executable, str(ROOT / "validation/ibex/replay_evidence.py"),
                           "-o", str(out)], cwd=ROOT, capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0, proc.stderr[-2000:]
    rec, report = ava_adapter.record_from_replay(out / "evidence.json", ROOT)
    res = v.validate(rec, base_dir={"run": out, "repo": ROOT})
    assert res.integrity == "intact"
    assert not res.codes("invalid") and not res.codes("contradiction")
    # evidence.json carries no timestamps by design, so the record cannot be COMPLETE
    assert set(res.codes("missing")) == {"missing:execution.started_at",
                                         "missing:execution.ended_at"}
    assert rec["execution"]["outcome"] == "pass"
    assert any(n["field"] == "scope" for n in report["gaps"])     # no simulator ran


def test_voe_ingests_validates_and_links_evidence(tmp_path):
    rec, work = make_run(tmp_path, repo=make_repo(tmp_path))
    intake = EvidenceIntake(tmp_path / "voe-store")
    res = intake.ingest(rec, base_dir=work)
    assert res.accepted and res.stored == "stored"
    assert res.validation["state"] == v.COMPLETE and res.assessment["overall"] == t.SUPPORTED
    for w in res.witnesses:                       # the kernel's own witness check agrees
        assert verify_witness(w) == (True, "verified"), w
    assert intake.lookup(rec["execution_id"])["record_digest"] == rec["record_digest"]
    rep = intake.report(rec["execution_id"])
    assert rep["assessment"]["overall"] == t.SUPPORTED          # from the stored copies
    assert all(e["stored_copy"] and Path(e["stored_copy"]).is_file() for e in rep["evidence"]
               if e["role"] != "log")
    ev = Evidence(**intake.to_voe_evidence(rec["execution_id"], base_dir=work))
    assert ev.status == "pass" and verify_witness(ev.witness)[0]


def test_tampering_after_intake_is_seen_by_both_sides(tmp_path):
    rec, work = make_run(tmp_path, repo=make_repo(tmp_path))
    intake = EvidenceIntake(tmp_path / "voe-store")
    res = intake.ingest(rec, base_dir=work)
    out_w = next(w for w in res.witnesses if Path(w.split("#sha256:")[0]).name == "out.txt")
    (work / "out.txt").write_text("forged\n", encoding="utf-8")
    assert verify_witness(out_w)[0] is False
    assert intake.assessment(rec["execution_id"], base_dir=work).overall == t.INVALID
    ev = intake.to_voe_evidence(rec["execution_id"], base_dir=work)
    assert ev["status"] == "unsupported" and ev["witness"] == ""


def test_failed_and_incomplete_records_stay_inspectable(tmp_path):
    intake = EvidenceIntake(tmp_path / "voe-store")
    failed, w1 = make_run(tmp_path, repo=make_repo(tmp_path), exit_code=1)
    weak, w2 = make_run(tmp_path)                                  # no commit
    for rec, w in ((failed, w1), (weak, w2)):
        assert intake.ingest(rec, base_dir=w).accepted
    assert intake.report(failed["execution_id"])["assessment"]["overall"] == t.FAILED
    assert intake.report(weak["execution_id"])["assessment"]["overall"] == t.INCOMPLETE
    assert intake.to_voe_evidence(failed["execution_id"], base_dir=w1)["status"] == "fail"


def test_intake_quarantines_what_it_cannot_trust(tmp_path):
    intake = EvidenceIntake(tmp_path / "voe-store")
    rec, _ = make_run(tmp_path)
    future = reseal({**rec, "schema": "ava-evidence/2.0"})
    assert intake.ingest(future).stored == "quarantined"
    altered = json.loads(m.dumps(rec))
    altered["seed"] = 1
    r = intake.ingest(altered)
    assert not r.accepted and "altered" in r.reason
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert intake.ingest(bad).reason == "not JSON"
    reasons = sorted(p.read_text(encoding="utf-8") for p in (tmp_path / "voe-store/quarantine").glob("*.reason.txt"))
    assert len(reasons) == 3
    assert intake.lookup(rec["execution_id"]) is None
    assert intake.report("missing-record-01") is None


def test_ava_hook_writes_a_record_and_never_raises(tmp_path, monkeypatch):
    ava_patched = pytest.importorskip("ava_patched")
    run = ava_run_dir(tmp_path)
    results = json.loads(next(run.glob("ava_results_*.json")).read_text(encoding="utf-8"))
    fake = SimpleNamespace(rtl_sources=[])
    ava_patched.AVA._write_execution_record(fake, results, run)
    rec = json.loads((run / "execution_record.json").read_text(encoding="utf-8"))
    assert rec["record_digest"] == m.record_digest(rec) and rec["producer"] == "ava"
    assert {"verilator", "spike"} <= {x["name"] for x in rec["tools"]}
    (run / "execution_record.json").unlink()

    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(ava_adapter, "write_record_for_run", boom)
    ava_patched.AVA._write_execution_record(fake, results, run)     # logged, not raised
    assert not (run / "execution_record.json").exists()
