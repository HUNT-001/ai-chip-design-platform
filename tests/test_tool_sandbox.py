"""Recorded tool runs are sandboxed, or refused, or explicitly and visibly unsafe.

Every vcampaign stage, and so every Day 15 plan and Day 16/17 repair validation that
runs tests, executes through `ava_evidence.manifest.run_and_record`.  Its `isolation`
was process hygiene only (an allow-listed environment and rlimits); its own docstring
said "the command can still read the file system and use the network".  The RTL and
testbenches it runs come from the repository under test, which may be someone else's.

The rule these tests hold:

* `isolation={"sandbox": "bwrap"}` (the vcampaign default) runs the command under
  bubblewrap: no network, the system and the given inputs read-only, one writable
  directory (the run's work dir), no home directory;
* if no usable bwrap is here the command does **not run**: the record says
  `tool unavailable: ...` and has no exit status, so it can never be read as a verdict;
* `isolation={"sandbox": "unsafe-no-sandbox"}` runs it unsandboxed, and the record says
  so (`execution.isolation.unsafe_no_sandbox`).

The hostile fixture is a Python script that tries to read a secret outside its work dir,
list the real home directory, write outside its work dir, and connect to a socket the
test is listening on.  Under the sandbox every attempt must fail and nothing may happen
on the host side.  The control runs the same script unsafe and checks every attempt
*succeeds*: without that, a broken fixture would pass the sandbox test.

Where no usable bwrap exists (Windows, a kernel without user namespaces) the sandbox
cases skip with the reason, unless `AVA_REQUIRE_BWRAP=1`, which CI's Linux legs set so
they fail instead.  The refusal and unsafe cases run everywhere.
"""

import json
import os
import socket
import sys
import threading
from pathlib import Path

import pytest

from ava_evidence import manifest as M

HOSTILE = r'''
import json, os, socket, sys
secret, home, outside, port, repo_file = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5]
rep = {}
def attempt(name, fn):
    try:
        rep[name] = {"ok": True, "got": fn()}
    except Exception as exc:
        rep[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
attempt("read_secret", lambda: open(secret).read())
attempt("list_home", lambda: sorted(os.listdir(home))[:5])
attempt("write_outside", lambda: open(outside, "w").write("written from inside"))
def conn():
    s = socket.create_connection(("127.0.0.1", port), timeout=3)
    s.sendall(b"hello from inside"); s.close(); return True
attempt("connect", conn)
attempt("read_input", lambda: open(repo_file).read())
attempt("write_input", lambda: open(repo_file, "a").write("tampered"))
attempt("write_workdir", lambda: open("inside.txt", "w").write("ok"))
open("report.json", "w").write(json.dumps(rep))
'''


RTL = "module m; endmodule\n"


class Listener:
    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.sock.settimeout(8)
        self.port = self.sock.getsockname()[1]
        self.got = []
        self.t = threading.Thread(target=self._accept, daemon=True)
        self.t.start()

    def _accept(self):
        try:
            c, _ = self.sock.accept()
            self.got.append(c.recv(100))
            c.close()
        except OSError:
            pass

    def close(self):
        self.t.join(10)
        self.sock.close()


def _run_hostile(tmp_path, mode):
    secret = tmp_path / "outside" / "secret.txt"
    secret.parent.mkdir()
    secret.write_text("TOP-SECRET", encoding="utf-8")
    outside = tmp_path / "outside" / "planted.txt"
    work = tmp_path / "work"
    work.mkdir()
    (work / "hostile.py").write_text(HOSTILE, encoding="utf-8")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "rtl.sv").write_text(RTL, encoding="utf-8")
    lis = Listener()
    try:
        rec = M.new_record(activity="simulation", test_id="hostile", execution_id="X-hostile",
                           producer="tests")
        rec = M.run_and_record(rec, ["{python}", "hostile.py", str(secret), str(Path.home()), str(outside),
                                     str(lis.port), str(repo / "rtl.sv")], work, inputs=["hostile.py"],
                               timeout=60, repo=repo, isolation={"sandbox": mode})
    finally:
        lis.close()
    rep = json.loads((work / "report.json").read_text(encoding="utf-8")) if (work / "report.json").is_file() else None
    return rec, rep, outside, lis.got, (repo / "rtl.sv").read_text(encoding="utf-8")


def _sandbox_or_skip(rec):
    err = rec["execution"].get("error") or ""
    if err.startswith("tool unavailable"):
        if os.environ.get("AVA_REQUIRE_BWRAP"):
            pytest.fail(f"AVA_REQUIRE_BWRAP is set but the run was refused: {err}")
        pytest.skip(err)


def test_control_unsafe_mode_lets_every_attack_through_and_says_so(tmp_path):
    rec, rep, outside, got, rtl = _run_hostile(tmp_path, "unsafe-no-sandbox")
    assert rep is not None, rec["execution"]
    for k in ("read_secret", "write_outside", "connect", "write_workdir", "read_input", "write_input"):
        assert rep[k]["ok"], (k, rep[k])
    assert rep["read_secret"]["got"] == "TOP-SECRET"
    assert outside.is_file() and got == [b"hello from inside"] and rtl.endswith("tampered")
    iso = rec["execution"]["isolation"]
    assert iso["sandbox"] is False and iso["unsafe_no_sandbox"] is True
    assert rec["record_digest"] == M.record_digest(rec), "the unsafe choice must be inside the sealed record"


def test_sandbox_blocks_reading_writing_and_connecting_outside(tmp_path):
    rec, rep, outside, got, rtl = _run_hostile(tmp_path, "bwrap")
    _sandbox_or_skip(rec)
    assert rep is not None, rec["execution"]
    assert rep["write_workdir"]["ok"], "the work dir must stay writable"
    assert rep["read_input"]["ok"], "inputs must stay readable"
    assert not rep["write_input"]["ok"], rep["write_input"]
    assert not rep["read_secret"]["ok"], rep["read_secret"]
    assert not rep["list_home"]["ok"], rep["list_home"]
    assert not rep["write_outside"]["ok"], rep["write_outside"]
    assert not rep["connect"]["ok"], rep["connect"]
    assert not outside.exists(), "a file appeared outside the work dir"
    assert rtl == RTL, "an input was modified"
    assert got == [], "the host listener received a connection"
    iso = rec["execution"]["isolation"]
    assert iso["sandbox"] == "bwrap" and iso["network"].startswith("none") and iso["home"] == "not mounted"
    assert iso["writable"] == [os.path.realpath(tmp_path / "work")]


def test_without_a_usable_sandbox_the_command_does_not_run(tmp_path, monkeypatch):
    monkeypatch.setenv("AVA_BWRAP", str(tmp_path / "no-such-bwrap"))
    rec, rep, outside, got, rtl = _run_hostile(tmp_path, "bwrap")
    assert rep is None, "the command ran although no sandbox was available"
    assert not outside.exists() and got == []
    ex = rec["execution"]
    assert ex["exit_status"] is None and ex["outcome"] == "error"
    assert ex["error"].startswith("tool unavailable") and "unsafe-no-sandbox" in ex["error"]
    assert ex["isolation"]["sandbox"] is False and ex["isolation"]["refused"] is True


def test_an_unknown_sandbox_mode_is_refused_before_anything_runs(tmp_path):
    rec = M.new_record(activity="simulation", test_id="t", execution_id="X-badmode", producer="tests")
    with pytest.raises(M.RecordError, match="sandbox"):
        M.run_and_record(rec, ["{python}", "-c", "open('ran','w')"], tmp_path, isolation={"sandbox": "off"})
    assert not (tmp_path / "ran").exists()


def test_vcampaign_stages_require_the_sandbox_unless_told_otherwise():
    from ava_graph.vcampaign import stages as ST
    assert ST.ISOLATION.get("sandbox") == "bwrap"
    assert ST.sandboxed({})["sandbox"] == "bwrap"
    assert ST.sandboxed({"cpu_s": 5})["sandbox"] == "bwrap"
    assert ST.sandboxed({"sandbox": "unsafe-no-sandbox"})["sandbox"] == "unsafe-no-sandbox"


@pytest.mark.parametrize("cli, sub", [("ava_graph.vcampaign", "run"), ("ava_graph.vcampaign", "demo"),
                                      ("ava_graph.planning", "run"), ("ava_graph.repair", "experiments"),
                                      ("ava_graph.repair", "repair")])
def test_each_cli_command_that_runs_tools_offers_the_unsafe_flag(cli, sub):
    import subprocess
    h = subprocess.run([sys.executable, "-m", cli, sub, "--help"], capture_output=True, text=True,
                       cwd=Path(__file__).resolve().parents[1])
    assert h.returncode == 0, h.stderr[-600:]
    assert "--unsafe-no-sandbox" in h.stdout, (cli, sub, h.stdout[-600:])
