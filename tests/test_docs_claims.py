"""Three claims in the top-level docs, each checked against the thing it describes.

* The README test badge was a hard-coded count ("2237 passing") that nothing updates; the suite
  is past 4,100 on CI. A count that is not measured goes stale, so the badge is CI's own status.
* KNOWN_LIMITATIONS said the comparator "misses most single-field divergences (#159, #160)".
  `tests/test_comparator_mutation_table.py` runs 25 single-field mutants of recorded Spike logs
  through both comparators and lists none as a known gap, so the line has to say what that table
  shows, and stop being true the day a gap is added.
* The Day 18 mutation score (1.0) comes from 30 of 363 generated mutants. The limitations page
  states the sample, and its numbers are the ones in docs/day18/raw/mutation/mutation.json.
"""

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
LIMITS = (ROOT / "KNOWN_LIMITATIONS.md").read_text(encoding="utf-8")
DAY18 = ROOT / "docs" / "day18" / "DAY_18_LIMITATIONS.md"


def _table():
    tree = ast.parse((ROOT / "tests" / "test_comparator_mutation_table.py").read_text(encoding="utf-8"))
    found = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id in ("ROWS", "KNOWN_GAPS"):
                    found[t.id] = len(node.value.keys)
    assert set(found) == {"ROWS", "KNOWN_GAPS"}, found
    return found["ROWS"], found["KNOWN_GAPS"]


def test_the_readme_has_no_hard_coded_test_count():
    assert not re.search(r"badge/tests-\d", README), "a test count in a badge goes stale"
    assert "actions/workflows/ci.yml/badge.svg" in README
    assert "Tests badge" not in README, "the README still points at the removed badge"


def test_the_comparator_limitation_matches_the_mutation_table():
    rows, gaps = _table()
    line = next((ln for ln in LIMITS.splitlines() if "#159" in ln and "#160" in ln), None)
    assert line, "the comparator limitation (#159, #160) is gone"
    assert f"{rows} single-field" in line, line
    if gaps == 0:
        assert "misses" not in line and "most" not in line, line
    else:
        assert f"{gaps} " in line, line


def test_the_day18_limitations_page_states_the_sample():
    m = json.loads((ROOT / "docs" / "day18" / "raw" / "mutation" / "mutation.json").read_text(encoding="utf-8"))
    page = DAY18.read_text(encoding="utf-8")
    assert f"{m['sampled']} of {m['generated']}" in page
    for k in ("killed", "survived", "seed", "per_module"):
        assert str(m[k]) in page, k
    assert m["counts"]["INVALID_MUTANT"] == 3 and "3 invalid" in page
    for needle in ("repair.mutate", "repair.single_edits", "same author"):
        assert needle in page, needle
    assert "docs/day18/DAY_18_LIMITATIONS.md" in LIMITS
