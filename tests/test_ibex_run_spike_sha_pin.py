"""Spike is pinned by sha256.

run_spike.sh refuses, with a clear message and a non-zero exit, to run a
Spike binary whose sha256 does not match the pinned hash recorded in
validation/ibex/PROVENANCE.md -- unless --spike-sha HASH is passed, naming
the exact binary's own hash as an explicit override.  The override, the
actual hash and the pinned hash are all recorded in $OUT/spike.sha256 so a
run can be audited afterwards.

run_mutations.py never executes Spike -- it only hashes the --spike path it
is given, for provenance (tests/test_ibex_mutation_runner.py's
test_the_setup_is_recorded already pins that behaviour), so there is no
second call site that needs a refusal added.

The fake Spike here is a tiny shell stand-in with fixed content, never the
real binary, so this runs with no toolchain installed and the pinned hash
inside run_spike.sh is certain not to match it.
"""
import hashlib
import os
import stat
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "validation" / "ibex" / "run_spike.sh"

FAKE_SPIKE = b"#!/usr/bin/env bash\necho 'stand-in commit log' >&2\nexit 0\n"


@pytest.fixture
def fake_spike(tmp_path):
    p = tmp_path / "spike"
    p.write_bytes(FAKE_SPIKE)
    p.chmod(p.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return p


def _run(spike, out, *extra):
    env = dict(os.environ, OUT=str(out), SPIKE=str(spike))
    return subprocess.run(["bash", str(SCRIPT), *extra], cwd=REPO_ROOT, env=env,
                           capture_output=True, text=True, timeout=60)


def test_a_binary_that_does_not_match_the_pin_is_refused(fake_spike, tmp_path):
    out = tmp_path / "out"
    proc = _run(fake_spike, out)
    assert proc.returncode != 0, proc.stderr
    assert "sha256" in proc.stderr.lower()
    assert hashlib.sha256(fake_spike.read_bytes()).hexdigest() in proc.stderr
    assert not (out / "spike.sha256").exists()
    assert "spike rc=" not in proc.stdout


def test_an_explicit_matching_override_is_accepted_and_recorded(fake_spike, tmp_path):
    out = tmp_path / "out"
    actual = hashlib.sha256(fake_spike.read_bytes()).hexdigest()
    proc = _run(fake_spike, out, "--spike-sha", actual)
    assert proc.returncode == 0, proc.stderr
    recorded = (out / "spike.sha256").read_text(encoding="utf-8")
    assert f"spike_sha256={actual}" in recorded
    assert f"override_sha256={actual}" in recorded
    assert "pinned_sha256=" in recorded
    for name in ("arith_branch", "muldiv", "loadstore", "csr"):
        assert f"{name} spike rc=0" in proc.stdout


def test_an_override_that_does_not_match_the_actual_binary_is_still_refused(fake_spike, tmp_path):
    out = tmp_path / "out"
    wrong = "0" * 64
    proc = _run(fake_spike, out, "--spike-sha", wrong)
    assert proc.returncode != 0, proc.stderr
    assert "sha256" in proc.stderr.lower()
    assert not (out / "spike.sha256").exists()
