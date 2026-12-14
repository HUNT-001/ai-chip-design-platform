"""validation/ibex/replay_evidence.py: the offline replay of the recorded Ibex/Spike evidence.

The replay must never show a verdict for a log it could not verify, must say
that no simulator ran, and must be byte-identical across runs so the page can
be shipped as evidence.  Rows are narrowed here for speed; the command line
always replays the whole table.
"""
import importlib.util
import json
import shutil
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
VAL = REPO / "validation" / "ibex"
FIX = VAL / "fixtures"

#: one register row, one store row, one row the text trace cannot express.
ROWS = ["register_name", "store_data", "csr_value"]


def _load():
    spec = importlib.util.spec_from_file_location("replay_evidence_under_test",
                                                  VAL / "replay_evidence.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def rp():
    return _load()


def _run(rp, out: Path, *extra, rows=ROWS):
    rc = rp.main(["-o", str(out), *extra], rows=rows)
    doc = json.loads((out / "evidence.json").read_text(encoding="utf-8"))
    page = (out / "evidence.html").read_text(encoding="utf-8")
    return rc, doc, page


def _copy_fixtures(tmp_path: Path) -> Path:
    dst = tmp_path / "fixtures"
    dst.mkdir()
    for p in FIX.iterdir():
        if p.suffix in (".elf", ".log"):
            shutil.copyfile(p, dst / p.name)
    return dst


def test_the_recorded_fixtures_replay_on_both_comparators(rp, tmp_path):
    rc, doc, _ = _run(rp, tmp_path / "out")
    assert doc["provenance_ok"] is True
    assert doc["simulators_run"] is False and doc["spike_sha256"] is None
    assert sorted(doc["pairs"]) == ["arith_branch", "csr", "loadstore", "muldiv"]
    for prog, res in doc["pairs"].items():
        for c in ("orchestrator", "agent_d"):
            assert res["base"][c]["exit"] in (0, 1, 3), (prog, c)
            assert res["rows"]["csr_value"][c]["class"] == "inexpressible", (prog, c)
            assert res["rows"]["register_name"][c]["class"] == "detected", (prog, c)
    assert rc == doc["exit"]


def test_two_replays_are_byte_identical(rp, tmp_path):
    _run(rp, tmp_path / "a")
    _run(rp, tmp_path / "b")
    for name in ("evidence.json", "evidence.html"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes(), name
    assert str(tmp_path) not in (tmp_path / "a" / "evidence.json").read_text(encoding="utf-8")


def test_a_fixture_that_differs_from_provenance_replays_nothing(rp, tmp_path):
    fx = _copy_fixtures(tmp_path)
    data = bytearray((fx / "csr.ibex.log").read_bytes())
    data[-2] ^= 0x01
    (fx / "csr.ibex.log").write_bytes(bytes(data))
    rc, doc, page = _run(rp, tmp_path / "out", "--fixtures", str(fx))
    assert rc == 3 and doc["exit"] == 3
    assert doc["provenance_ok"] is False
    assert doc["pairs"] == {} and doc["summary"] is None
    assert "csr.ibex.log: sha256 differs from PROVENANCE.md" in doc["provenance_problems"]
    assert "Provenance check failed" in page and "completed (exit 0)" not in page


def test_a_missing_fixture_replays_nothing(rp, tmp_path):
    fx = _copy_fixtures(tmp_path)
    (fx / "muldiv.spike.log").unlink()
    rc, doc, _ = _run(rp, tmp_path / "out", "--fixtures", str(fx))
    assert rc == 3 and doc["pairs"] == {}
    assert "muldiv.spike.log: missing" in doc["provenance_problems"]


def test_a_missed_row_fails_the_replay(rp, tmp_path, monkeypatch):
    # Synthetic comparator result, not a recorded one: it stands in for a
    # comparator that lets an injected error through.
    def fake_pair(rm, pair_dir, prog, rows):
        ok = {"exit": 1, "class": "detected"}
        return {"base": {"orchestrator": {"exit": 0, "class": "missed"},
                         "agent_d": {"exit": 0, "class": "missed"}},
                "rows": {"store_data": {"orchestrator": {"exit": 0, "class": "missed"},
                                        "agent_d": ok}}}
    monkeypatch.setattr(rp, "_run_pair", fake_pair)
    rc, doc, page = _run(rp, tmp_path / "out")
    assert rc == 1
    assert "arith_branch/store_data/orchestrator" in doc["summary"]["missed"]
    assert "agent_d" not in " ".join(doc["summary"]["missed"])


def test_the_page_is_static_and_names_what_is_not_checked(rp, tmp_path):
    _, doc, page = _run(rp, tmp_path / "out")
    assert "<script" not in page.lower()
    assert "Neither simulator was run" in page
    for row in doc["inexpressible"]:
        assert f"<code>{row}</code>" in page, row
