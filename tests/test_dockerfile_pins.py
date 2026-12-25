"""Every tool the Dockerfile builds is pinned to a commit, and Spike to the one validation/ibex used.

validation/ibex pins Spike by the sha256 of its binary (`PINNED_SPIKE_SHA256` in run_spike.sh and
run_spike_rvfi.sh), not by a source commit. That binary is `build/spike` of a riscv-isa-sim clone at
commit 20feb9c2bf2a7deab964d8190b0cbd4b4131bec3 (2026-05-02): the build in that tree hashes to
exactly the pinned value. A tag or branch can move, so the Dockerfile names full commits, fetches
each by commit and checks out what it fetched, and the base images name a digest.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")
SPIKE_COMMIT = "20feb9c2bf2a7deab964d8190b0cbd4b4131bec3"
SPIKE_BINARY_SHA256 = "e2c2f472585620acae0915a1925e8daa8f68470edba71c0de544efb43b45c478"
HEX40 = re.compile(r"[0-9a-f]{40}")


def _args():
    return dict(re.findall(r"^ARG\s+(\w+)=(\S+)", DOCKERFILE, re.M))


def _runs():
    """Each RUN instruction with its continuation lines joined."""
    joined = re.sub(r"\\\n", " ", DOCKERFILE)
    return [ln for ln in joined.splitlines() if ln.startswith("RUN ")]


def test_every_base_image_names_a_digest():
    froms = re.findall(r"^FROM\s+(\S+)", DOCKERFILE, re.M)
    assert froms
    for image in froms:
        assert re.search(r"@sha256:[0-9a-f]{64}$", image), image


def test_spike_is_pinned_to_the_commit_validation_ibex_used():
    for script in ("run_spike.sh", "run_spike_rvfi.sh"):
        text = (ROOT / "validation" / "ibex" / script).read_text(encoding="utf-8")
        assert f"PINNED_SPIKE_SHA256={SPIKE_BINARY_SHA256}" in text, (
            f"validation/ibex/{script} now pins another Spike binary; find the commit it was built from "
            "and update SPIKE_COMMIT in the Dockerfile and here")
    assert _args().get("SPIKE_COMMIT") == SPIKE_COMMIT


def test_every_tool_is_pinned_to_a_full_commit_and_fetched_by_it():
    commits = {k: v for k, v in _args().items() if k.endswith("_COMMIT")}
    assert {"SPIKE_COMMIT", "VERILATOR_COMMIT", "RISCV_GNU_TOOLCHAIN_COMMIT"} <= set(commits), commits
    for k, v in commits.items():
        assert HEX40.fullmatch(v), (k, v)
    fetching = [r for r in _runs() if re.search(r"git (clone|fetch)", r)]
    assert len(fetching) >= 3, fetching
    for r in fetching:
        assert "--branch" not in r and "clone" not in r, f"clone takes a branch or a tag, not a commit: {r}"
        used = [k for k in commits if f"${{{k}}}" in r or f"${k}" in r]
        assert used, f"fetches something no *_COMMIT names: {r}"
        assert "rev-parse" in r, f"does not check what it checked out: {r}"
    for k in commits:
        assert any(f"${{{k}}}" in r for r in fetching), f"{k} is declared but nothing fetches it"
