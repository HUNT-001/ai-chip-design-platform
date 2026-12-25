"""The real-tools CI job must fail when its tests skip.

`tests/*_realtools.py` skip themselves when Verilator, Icarus, Yosys or z3 are missing, and on
the main CI legs they always are, so all three cases report `s` on every pull request. A job
that installs the tools only helps if a skip there fails it: otherwise the next time an install
breaks, the job goes green having run nothing. `scripts/ci_require_ran.py` reads pytest's JUnit
XML and fails on any skip, on no test at all, and on a named file that contributed no test.
"""

import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "scripts" / "ci_require_ran.py"


def _xml(tmp_path, cases):
    body = "".join(
        f'<testcase classname="{c}" name="t{i}" file="{f}">{extra}</testcase>'
        for i, (f, c, extra) in enumerate(cases))
    p = tmp_path / "junit.xml"
    p.write_text(f'<?xml version="1.0"?><testsuites><testsuite name="pytest">{body}</testsuite></testsuites>',
                 encoding="utf-8")
    return p


def _check(xml, *files):
    return subprocess.run([sys.executable, str(CHECK), str(xml), *files], capture_output=True, text=True)


A, B = "tests/test_a_realtools.py", "tests/test_b_realtools.py"
CA, CB = "tests.test_a_realtools", "tests.test_b_realtools"


def test_every_test_run_and_passed_is_accepted(tmp_path):
    r = _check(_xml(tmp_path, [(A, CA, ""), (B, CB, "")]), A, B)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("extra", ['<skipped message="EDA tools not installed"/>',
                                   '<skipped type="pytest.xfail" message="x"/>'])
def test_a_skipped_test_fails_the_check(tmp_path, extra):
    r = _check(_xml(tmp_path, [(A, CA, ""), (B, CB, extra)]), A, B)
    assert r.returncode == 1 and "skipped" in r.stdout, r.stdout + r.stderr


def test_no_test_at_all_fails_the_check(tmp_path):
    r = _check(_xml(tmp_path, []), A)
    assert r.returncode == 1, r.stdout + r.stderr


def test_a_named_file_with_no_test_fails_the_check(tmp_path):
    r = _check(_xml(tmp_path, [(A, CA, "")]), A, B)
    assert r.returncode == 1 and B in r.stdout, r.stdout + r.stderr


def test_a_missing_or_unreadable_report_is_not_a_pass(tmp_path):
    assert _check(tmp_path / "absent.xml", A).returncode == 3
    bad = tmp_path / "bad.xml"
    bad.write_text("<testsuites", encoding="utf-8")
    assert _check(bad, A).returncode == 3


def test_the_ci_job_runs_every_realtools_file_and_checks_for_skips():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    job = wf["jobs"]["realtools"]
    assert not job.get("continue-on-error"), "a failure here must show as a failure"
    run = "\n".join(s.get("run", "") for s in job["steps"])
    for tool in ("verilator", "iverilog", "yosys", "z3"):
        assert tool in run, tool
    assert "tests/*_realtools.py" in run and "ci_require_ran.py" in run
    assert "AVA_REQUIRE_BWRAP" in run
    assert sorted(ROOT.glob("tests/*_realtools.py")), "the glob must name at least one file"
