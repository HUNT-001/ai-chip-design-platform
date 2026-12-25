"""Fail unless every test in a pytest JUnit report ran and every named file contributed one.

    python scripts/ci_require_ran.py report.xml tests/test_a.py [tests/test_b.py ...]

Exit 0: at least one test, none skipped or xfailed, and each named file produced a test.
Exit 1: a test skipped or xfailed, the report holds no test, or a named file produced none.
Exit 3: the report is missing or unreadable, so nothing could be checked.

Pytest counts a skip as a pass; this is for a job whose only purpose is to run tests that skip
without tools, where a skip means the job observed nothing.
"""

import sys
import xml.etree.ElementTree as ET
from pathlib import PurePosixPath


def _a(s) -> str:
    """ASCII-escaped, so a skip reason in any language cannot crash a cp1252 console."""
    return str(s).encode("ascii", "backslashreplace").decode("ascii")


def _module(path: str) -> str:
    return ".".join(PurePosixPath(path.replace("\\", "/")).with_suffix("").parts)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 3
    report, files = argv[0], argv[1:]
    try:
        root = ET.parse(report).getroot()
    except (OSError, ET.ParseError) as e:
        print(_a(f"INCOMPLETE: cannot read {report}: {e}"))
        return 3
    cases = list(root.iter("testcase"))
    problems = []
    if not cases:
        problems.append("the report holds no test")
    for c in cases:
        if c.find("skipped") is not None:
            why = c.find("skipped").get("message", "")
            problems.append(f"skipped: {c.get('classname')}::{c.get('name')}: {why}")
    for f in files:
        mod = _module(f)
        if not any(c.get("classname", "") == mod or c.get("classname", "").startswith(mod + ".")
                   or (c.get("file") or "").replace("\\", "/") == f for c in cases):
            problems.append(f"no test ran from {f}")
    for c in cases:
        state = "SKIP" if c.find("skipped") is not None else "ran "
        print(_a(f"  {state} {c.get('classname')}::{c.get('name')}"))
    if problems:
        print(_a("\n".join(["FAIL:"] + [f"  {p}" for p in problems])))
        return 1
    print(f"OK: {len(cases)} tests ran from {len(files)} files, none skipped")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
