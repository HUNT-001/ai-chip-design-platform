"""No make target stages everything or pushes to main (Day 10 security finding F9).

`make push` ran `git add -A`, committed with a typed message and ran
`git push origin main`. Untracked files reached the public repository unreviewed
(secrets included), and the change skipped review. The Day 10 assessment
recommends removing the target; the Day 13 backlog's acceptance check is that
`make help` lists no push target.

These are checks on the Makefile's text, so they need no `make` and run on every
CI leg. They cover every recipe, not just one named `push`, so the same commands
cannot come back under another target name.
"""

import pathlib
import re

MAKEFILE = pathlib.Path(__file__).resolve().parents[1] / "Makefile"


def _recipe_lines():
    return [l.strip() for l in MAKEFILE.read_text(encoding="utf-8").splitlines() if l.startswith("\t")]


def test_no_recipe_stages_everything():
    bad = [l for l in _recipe_lines()
           if re.search(r"\bgit\s+add\s+(-A\b|--all\b|\.(\s|$)|-u\b|--update\b)", l)]
    assert not bad, f"Makefile recipes stage the whole tree: {bad}"


def test_no_recipe_commits_or_pushes():
    bad = [l for l in _recipe_lines() if re.search(r"\bgit\s+(commit|push)\b", l)]
    assert not bad, f"Makefile recipes commit or push: {bad}"


def test_help_and_phony_list_no_push_target():
    text = MAKEFILE.read_text(encoding="utf-8")
    phony = re.search(r"^\.PHONY:(.*)$", text, re.M).group(1).split()
    assert "push" not in phony
    assert not re.search(r"^push\s*:", text, re.M), "the Makefile still defines a push target"
    assert "make push" not in text
