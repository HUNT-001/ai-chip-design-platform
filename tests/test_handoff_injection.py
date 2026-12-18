import subprocess
from pathlib import Path

import pytest

from ava_graph.intel import patch as P, patch_validation as PV

BAD_NAMES = ["rtl/x;touch${IFS}PWNED;.sv", "rtl/x$(id).sv", "rtl/x`id`.sv", "rtl/x|id.sv", "rtl/x&id.sv"]


def _repo(tmp_path: Path):
    # the bad name is never created on disk: Windows cannot hold | in a file name, and
    # check_diff refuses the path from the diff text before it looks at the tree
    r = tmp_path / "repo"
    (r / "rtl").mkdir(parents=True)
    (r / "rtl" / "ok.sv").write_text("x\n", encoding="utf-8")
    for a in (["init", "-q"], ["config", "user.email", "a@b"], ["config", "user.name", "a"],
              ["add", "-A"], ["commit", "-qm", "c"]):
        subprocess.run(["git", "-C", str(r), *a], check=True, capture_output=True)
    rev = subprocess.run(["git", "-C", str(r), "rev-parse", "HEAD"], capture_output=True, text=True,
                         check=True).stdout.strip()
    return r, rev


@pytest.mark.parametrize("name", BAD_NAMES)
def test_check_diff_refuses_shell_characters_in_a_path(tmp_path, name):
    r, rev = _repo(tmp_path)
    diff = f"diff --git a/{name} b/{name}\n--- a/{name}\n+++ b/{name}\n@@ -1 +1 @@\n-x\n+y\n"
    assert any("unsafe path" in p for p in P.check_diff(diff, r, rev))


def test_handoff_script_quotes_names_and_drops_newlines(tmp_path):
    rec = {"patch_id": "P-000000000000", "source_revision": "a" * 40,
           "modified_files": ["rtl/a b.sv"],
           "tests": {"targeted": ["t1\ntouch PWNED"], "recommended": ["t2"]}}
    text = PV.handoff_script(rec, tmp_path).read_text(encoding="utf-8")
    assert "'rtl/a b.sv'" in text
    assert "\ntouch PWNED" not in text
