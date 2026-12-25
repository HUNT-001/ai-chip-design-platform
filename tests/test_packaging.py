"""The project must install the way the README says: `pip install .` builds a wheel.

`pyproject.toml` named `setuptools.backends.legacy:build` as its build backend.
No setuptools release has that module, so every `pip install .` and every
`pip wheel .` stopped before building anything:

    Cannot import build backend 'setuptools.backends.legacy:build'.
    ModuleNotFoundError: No module named 'setuptools.backends'

Nothing in the suite built the project, so nothing noticed.  These tests do,
and they check the three things the wheel has to get right:

* the backend named in `pyproject.toml` builds a wheel in pip's isolated build environment;
* `requires-python` admits exactly the Pythons CI tests, no older one;
* the wheel carries `ava_graph` and `ava_evidence` with their non-Python files
  (the workspace web page, the Verilator coverage driver), and the installed
  CLIs run from a directory that is not this checkout.

The last one installs the wheel into a scratch target dir and runs the CLIs with
that dir as the only addition to `sys.path`.  It asserts that the modules were
imported from there and not from the checkout, otherwise it would pass on the
checkout's copy and prove nothing.

The wheel is built with pip's normal build isolation, so it fetches setuptools the
way a user's `pip install .` does.  That needs the network.
"""

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import zipfile

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
PYPROJECT = REPO_ROOT / "pyproject.toml"
CI = REPO_ROOT / ".github" / "workflows" / "ci.yml"

# Non-Python files the two packages read at run time.  Each must ship in the wheel.
DATA_FILES = (
    "ava_graph/web/index.html",
    "ava_graph/web/app.js",
    "ava_graph/web/app.css",
    "ava_graph/vcampaign/drivers/vl_cov_main.cpp",
)


def _toml():
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10: pip vendors the same parser
        from pip._vendor import tomli as tomllib
    return tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))


def test_the_declared_build_backend_builds_the_wheel(wheel):
    """pip imports the backend inside its own isolated build environment, the one it fills
    from `[build-system] requires`, so that is where to test it. Importing it into the test
    interpreter would test the wrong environment: CI's Python 3.12 has no setuptools at all."""
    names = zipfile.ZipFile(wheel).namelist()
    meta = next(n for n in names if n.endswith(".dist-info/WHEEL"))
    generator = zipfile.ZipFile(wheel).read(meta).decode("utf-8")
    assert "Generator: setuptools" in generator, generator


def test_requires_python_is_the_oldest_python_ci_tests():
    tested = re.findall(r'python-version:\s*\[([^\]]+)\]', CI.read_text(encoding="utf-8"))
    assert tested, "no python-version matrix found in ci.yml"
    versions = sorted(tuple(int(x) for x in v.strip().strip("\"'").split("."))
                      for v in tested[0].split(","))
    oldest = ".".join(map(str, versions[0]))
    assert _toml()["project"]["requires-python"] == f">={oldest}", (
        f"CI tests {versions}; requires-python must start at the oldest of them, {oldest}")


@pytest.fixture(scope="module")
def wheel(tmp_path_factory):
    out = tmp_path_factory.mktemp("wheel")
    # Build from a copy so the checkout gets no build/ or *.egg-info.  The copy holds
    # what the build reads; leaving the rest out also shows the wheel does not need it.
    src = tmp_path_factory.mktemp("src")
    for name in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copy2(REPO_ROOT / name, src / name)
    for pkg in ("ava_graph", "ava_evidence"):
        shutil.copytree(REPO_ROOT / pkg, src / pkg, ignore=shutil.ignore_patterns("__pycache__"))
    proc = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps", "-q", "-w", str(out), str(src)],
        capture_output=True, text=True, timeout=600,
    )
    assert proc.returncode == 0, f"pip wheel failed:\n{proc.stdout}\n{proc.stderr}"
    wheels = list(out.glob("*.whl"))
    assert len(wheels) == 1, wheels
    return wheels[0]


def test_wheel_carries_both_packages_and_their_data_files(wheel):
    names = set(zipfile.ZipFile(wheel).namelist())
    for must in ("ava_graph/__init__.py", "ava_graph/__main__.py", "ava_graph/readiness/policy.py",
                 "ava_evidence/__init__.py", "ava_evidence/__main__.py") + DATA_FILES:
        assert must in names, f"{must} is missing from {wheel.name}"


_PROBE = r"""
import json, pathlib, subprocess, sys
import ava_graph, ava_evidence, ava_graph.workspace as ws
out = {"ava_graph": ava_graph.__file__, "ava_evidence": ava_evidence.__file__,
       "web": [str(ws.WEB / n) for n in ("index.html", "app.js", "app.css") if (ws.WEB / n).is_file()],
       "path": sys.path}
for name, argv in (("graph_schema", ["-m", "ava_graph", "schema"]),
                   ("graph_help", ["-m", "ava_graph", "--help"]),
                   ("evidence_help", ["-m", "ava_evidence", "--help"])):
    p = subprocess.run([sys.executable] + argv, capture_output=True, text=True)
    out[name] = {"rc": p.returncode, "out": p.stdout[:200], "err": p.stderr[-2000:]}
print("PROBE" + json.dumps(out))
"""


def test_installed_clis_run_outside_the_checkout(wheel, tmp_path):
    site = tmp_path / "site"
    proc = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--no-deps", "-q", "--target", str(site), str(wheel)],
        capture_output=True, text=True, timeout=300,
    )
    assert proc.returncode == 0, f"pip install failed:\n{proc.stdout}\n{proc.stderr}"
    work = tmp_path / "elsewhere"
    work.mkdir()
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["PYTHONPATH"] = str(site)
    # -I would also drop PYTHONPATH; -P keeps cwd off sys.path but is 3.11+, so the
    # probe runs from an empty directory instead and checks where it imported from.
    proc = subprocess.run([sys.executable, "-c", _PROBE], cwd=str(work), env=env,
                          capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stderr
    got = json.loads(next(l for l in proc.stdout.splitlines() if l.startswith("PROBE"))[5:])
    assert not any(pathlib.Path(p).resolve() == REPO_ROOT for p in got["path"] if p), got["path"]
    for pkg in ("ava_graph", "ava_evidence"):
        assert pathlib.Path(got[pkg]).resolve().is_relative_to(site.resolve()), (
            f"{pkg} was imported from {got[pkg]}, not from the installed wheel")
    assert len(got["web"]) == 3, f"workspace web files missing from the install: {got['web']}"
    for name in ("graph_schema", "graph_help", "evidence_help"):
        assert got[name]["rc"] == 0, f"{name} failed outside the checkout: {got[name]}"
    assert got["graph_schema"]["out"].strip(), "`ava_graph schema` printed nothing"
