"""The README quick start works from a fresh clone on a stock Ubuntu 24.04 / WSL.

Followed exactly, from a fresh clone, it failed at three steps:

* `pip install -r requirements.txt` exits 1: Ubuntu's Python is externally managed (PEP 668), so
  the quick start has to make a virtual environment first.
* `./run_tests.sh` gives "Permission denied": the file is committed as 100644.
* inside a venv, `run_tests.sh` refuses to run (no pytest-asyncio), and once that is installed
  two test modules cannot import `jsonschema` and `ollama`. CI installs all three by hand
  (ci.yml "Install dependencies"); requirements.txt had none of them.

requirements-ml.txt also pinned ollama 0.3.3, which needs httpx < 0.28, against requirements.txt's
httpx 0.28.1, so the two files could not be installed together.
"""

import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")


def _quickstart():
    m = re.search(r"^## Quick Start\n(.*?)^---", README, re.S | re.M)
    assert m, "no Quick Start section"
    return m.group(1)


def _pins(name):
    out = {}
    for ln in (ROOT / name).read_text(encoding="utf-8").splitlines():
        ln = ln.split("#", 1)[0].strip()
        if ln:
            pkg, _, ver = ln.partition("==")
            out[re.sub(r"[-_.]+", "-", pkg.split("[")[0]).lower()] = ver
    return out


def test_the_quick_start_makes_a_virtual_environment_before_pip():
    qs = _quickstart()
    venv, pip = qs.find("python3 -m venv"), qs.find("pip install -r requirements.txt")
    assert 0 <= venv < pip, "pip install into Ubuntu's system Python fails (PEP 668)"


def test_the_quick_start_runs_the_suite_in_a_way_that_can_execute():
    mode = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-s", "run_tests.sh"],
                          capture_output=True, text=True, check=True).stdout.split()[0]
    qs = _quickstart()
    if mode != "100755":
        assert "./run_tests.sh" not in qs, f"run_tests.sh is committed as {mode}"
    assert "bash run_tests.sh" in qs or mode == "100755"


def test_requirements_pin_every_package_ci_installs_for_the_suite():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    step = next(s for s in wf["jobs"]["lint-and-test"]["steps"] if s.get("name") == "Install dependencies")
    wanted = set()
    for ln in step["run"].splitlines():
        if ln.strip().startswith("pip install"):
            for tok in ln.split()[2:]:
                tok = tok.strip('"')
                if not tok.startswith("-"):
                    wanted.add(re.sub(r"[-_.]+", "-", re.split(r"[<>=!~\[]", tok)[0]).lower())
    assert {"pytest", "pytest-asyncio", "jsonschema", "ollama"} <= wanted, wanted
    pins = _pins("requirements.txt")
    missing = sorted(wanted - set(pins))
    assert not missing, f"CI installs these for the suite but requirements.txt does not name them: {missing}"
    assert all(pins[p] for p in wanted), {p: pins[p] for p in wanted if not pins[p]}


def test_the_two_requirement_files_do_not_pin_one_package_twice_differently():
    core, ml = _pins("requirements.txt"), _pins("requirements-ml.txt")
    clash = {p: (core[p], ml[p]) for p in set(core) & set(ml) if core[p] != ml[p]}
    assert not clash, clash
