"""Day 17: can one repair-catalogue edit undo each #217 Ibex bug?  Static check, no simulation.

    python scripts/day17_ibex_reach.py --ibex <checkout at 041098fe> -o docs/day17/ibex/catalogue_reach.json

Applies each patch in validation/ibex/rtl_bugs/ to a copy of its Ibex file and
asks ``repair.mutate.catalogue_reaches`` whether a single ``repair.single_edits``
edit anywhere in the module gives the original text back.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ava_graph.repair import mutate as MU  # noqa: E402

IBEX_COMMIT = "041098fe2380124dea536a0985cb85469fb206c4"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ibex", required=True)
    ap.add_argument("-o", "--out", default=str(ROOT / "docs/day17/ibex/catalogue_reach.json"))
    a = ap.parse_args(argv)
    ibex = Path(a.ibex)
    head = subprocess.run(["git", "-C", str(ibex), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if head != IBEX_COMMIT:
        raise SystemExit(f"{ibex} is at {head}, not {IBEX_COMMIT}")
    rows = []
    for p in sorted((ROOT / "validation/ibex/rtl_bugs").glob("*.patch")):
        target = re.search(r"^diff --git a/(\S+) b/", p.read_text(encoding="utf-8"), re.M).group(1)
        orig = (ibex / target).read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / target
            f.parent.mkdir(parents=True)
            f.write_text(orig, encoding="utf-8")
            subprocess.run(["patch", "-s", "-p1", "-i", str(p)], cwd=d, check=True)
            bug = f.read_text(encoding="utf-8")
        line = next(i for i, (x, y) in enumerate(zip(orig.splitlines(), bug.splitlines()), 1) if x != y)
        mod = re.findall(r"^\s*module\s+(\w+)", orig, re.M)[0]
        reach = MU.catalogue_reaches({"mutant_id": p.stem, "path": target, "module": mod, "text": bug}, orig)
        rows.append({"bug": p.stem, "file": target, "module": mod, "line": line,
                     "before": orig.splitlines()[line - 1].strip(), "after": bug.splitlines()[line - 1].strip(),
                     "catalogue_reaches_fix": reach})
        print(f"{p.stem}: {'reachable' if reach else 'not reachable'}".encode("ascii", "backslashreplace").decode())
    Path(a.out).write_text(json.dumps({"ibex_commit": IBEX_COMMIT, "rows": rows}, indent=1, sort_keys=True) + "\n",
                           encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
