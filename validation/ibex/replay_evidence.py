#!/usr/bin/env python3
"""Replay the recorded Ibex/Spike evidence offline: no Spike, no Verilator, no Ibex build.

This is the one-command demo of what the comparators do on a real core.  It
reads the round-1 recordings in `fixtures/` exactly as they were written,
checks every file against the sha256 values in PROVENANCE.md, converts them
with the same converters the live flow uses, and runs the base pair and every
row of the mutation table through both comparators via `run_mutations.run_pair`.
It writes:

  evidence.json   the record (sorted keys, no timestamps, no absolute paths,
                  so two replays of the same tree are byte-identical)
  evidence.html   one static page of the same record (no JavaScript, no CDN)

What it is not: it does not run either simulator, so it shows what the
comparators conclude from these recordings, not that the recordings are
current.  `spike_sha256` is null and `simulators_run` is false in the JSON,
and the page says so.  To re-record, use the commands in PROVENANCE.md.

Exit, as run_mutations.py: 0 if no row is missed; 1 if any row is missed;
3 if the evidence cannot be trusted or read (a fixture that is missing or
whose sha256 differs from PROVENANCE.md, a pair that cannot be read, or a
comparator that gives no verdict).  3 outranks 1.  When the provenance check
fails nothing is replayed: an unverified log has no verdict to show.

Usage: replay_evidence.py [-o OUT_DIR] [--fixtures DIR] [--provenance FILE]
"""
import argparse
import contextlib
import hashlib
import html
import importlib.util
import inspect
import io
import json
import logging
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

PROGRAMS = ("arith_branch", "csr", "loadstore", "muldiv")
COMPARATORS = ("orchestrator", "agent_d")
FIXTURE_KINDS = ("elf", "ibex.log", "spike.log")


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def provenance_hashes(provenance: Path) -> Dict[str, str]:
    """file name -> sha256, from PROVENANCE.md's table (the test's own pattern)."""
    text = provenance.read_text(encoding="utf-8")
    return dict(re.findall(r"^\| `([\w.]+\.(?:elf|log))` \| `([0-9a-f]{64})` \|", text, re.M))


def check_fixtures(fixtures: Path, provenance: Path) -> Tuple[Dict[str, Any], List[str]]:
    """Every program's three files must exist and match PROVENANCE.md."""
    try:
        recorded = provenance_hashes(provenance)
    except (OSError, UnicodeDecodeError) as exc:
        return {}, [f"PROVENANCE.md unreadable: {type(exc).__name__}"]
    files: Dict[str, Any] = {}
    problems: List[str] = []
    for prog in PROGRAMS:
        for kind in FIXTURE_KINDS:
            name = f"{prog}.{kind}"
            want = recorded.get(name)
            path = fixtures / name
            try:
                got: Optional[str] = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                got = None
            ok = want is not None and got == want
            files[name] = {"recorded": want, "on_disk": got, "match": ok}
            if want is None:
                problems.append(f"{name}: not listed in PROVENANCE.md")
            elif got is None:
                problems.append(f"{name}: missing")
            elif not ok:
                problems.append(f"{name}: sha256 differs from PROVENANCE.md")
    return files, problems


def convert_pairs(fixtures: Path, out: Path) -> None:
    """Write <prog>.ibex.jsonl / <prog>.spike.jsonl as the converters' CLIs do."""
    trace = _load("replay_trace_to_commitlog", HERE / "trace_to_commitlog.py")
    spike = _load("replay_spike_to_commitlog", HERE / "spike_to_commitlog.py")
    for prog in PROGRAMS:
        pairs = (
            ("ibex.jsonl", trace.declared_log(trace.convert_file(str(fixtures / f"{prog}.ibex.log")))),
            ("spike.jsonl", spike.declared_log(spike.convert(
                (fixtures / f"{prog}.spike.log").read_text(encoding="utf-8"),
                fixtures / f"{prog}.elf"))),
        )
        for suffix, recs in pairs:
            text = "".join(json.dumps(r) + "\n" for r in recs)
            (out / f"{prog}.{suffix}").write_text(text, encoding="utf-8", newline="\n")


def _run_pair(rm, pair_dir: Path, prog: str, rows: List[str]) -> Dict[str, Any]:
    # main's run_pair takes (dir, prog, rows); the RVFI harness adds a channel.
    if "channel" in inspect.signature(rm.run_pair).parameters:
        return rm.run_pair(pair_dir, prog, rows, "text")
    return rm.run_pair(pair_dir, prog, rows)


def summarise(pairs: Dict[str, Any]) -> Dict[str, Any]:
    counts = {c: {"detected": 0, "missed": 0, "inexpressible": 0, "error": 0,
                  "not_applicable": 0} for c in COMPARATORS}
    missed: List[str] = []
    errors: List[str] = []
    for prog, res in pairs.items():
        if "error" in res:
            errors.append(prog)
            continue
        for c in COMPARATORS:
            if res["base"][c].get("class") == "error":
                errors.append(f"{prog}/base/{c}")
        for row, per in res["rows"].items():
            for c, got in per.items():
                cls = got["class"]
                counts[c][cls] = counts[c].get(cls, 0) + 1
                if cls == "missed":
                    missed.append(f"{prog}/{row}/{c}")
                elif cls == "error":
                    errors.append(f"{prog}/{row}/{c}")
    return {"counts": counts, "missed": sorted(missed), "errors": sorted(errors)}


def replay(fixtures: Path, provenance: Path, rows: Optional[List[str]] = None) -> Dict[str, Any]:
    files, problems = check_fixtures(fixtures, provenance)
    doc: Dict[str, Any] = {
        "kind": "ava-ibex-evidence-replay",
        "simulators_run": False,
        "spike_sha256": None,
        "programs": list(PROGRAMS),
        "fixtures": files,
        "provenance_ok": not problems,
        "provenance_problems": problems,
    }
    if problems:
        doc.update(pairs={}, summary=None, exit=3)
        return doc
    rm = _load("replay_run_mutations", HERE / "run_mutations.py")
    rows = rm.all_rows() if rows is None else list(rows)
    doc["rtl_ended"] = rm.cmp_.IBEX_RTL_ENDED
    doc["inexpressible"] = dict(sorted(rm.INEXPRESSIBLE.items()))
    with tempfile.TemporaryDirectory() as td:
        pair_dir = Path(td)
        convert_pairs(fixtures, pair_dir)
        pairs = {prog: _run_pair(rm, pair_dir, prog, rows) for prog in PROGRAMS}
    summary = summarise(pairs)
    doc.update(pairs=pairs, summary=summary,
               exit=3 if summary["errors"] else (1 if summary["missed"] else 0))
    return doc


# ── the page ─────────────────────────────────────────────────────────────────

_CSS = """
body{font:14px/1.45 system-ui,sans-serif;max-width:1100px;margin:2em auto;padding:0 1em;color:#1d1d1f}
h1{font-size:22px;margin-bottom:.2em} h2{font-size:17px;margin-top:1.8em}
table{border-collapse:collapse;margin:.6em 0;font-size:13px} th,td{border:1px solid #ccc;padding:3px 7px;text-align:left}
th{background:#f3f3f3} .detected{background:#dff3e3} .missed{background:#fde2e1}
.inexpressible,.not_applicable{background:#eee;color:#555} .error{background:#ffe9b3}
.pass{color:#1a7f37;font-weight:600} .fail{color:#b42318;font-weight:600} .inc{color:#8a6100;font-weight:600}
.note{background:#f6f8fa;border-left:3px solid #999;padding:.5em .8em} code{font-size:12px}
"""

_VERDICT_CLASS = {0: "pass", 1: "fail", 3: "inc"}
_VERDICT_WORD = {0: "completed (exit 0)", 1: "failed (exit 1)", 3: "incomplete (exit 3)"}


def _e(x: Any) -> str:
    return html.escape(str(x), quote=True)


def _base_cell(got: Dict[str, Any]) -> str:
    code = got.get("exit")
    word = _VERDICT_WORD.get(code, f"no verdict ({got.get('error', 'unknown')})")
    detail = got.get("incomplete_reasons") or got.get("unobserved") or []
    extra = f"<br><small>{_e(', '.join(map(str, detail)))}</small>" if detail else ""
    return f'<td class="{_VERDICT_CLASS.get(code, "error")}">{_e(word)}{extra}</td>'


def render_html(doc: Dict[str, Any]) -> str:
    out = ["<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
           "<title>AVA: Ibex evidence replay</title>", f"<style>{_CSS}</style></head><body>",
           "<h1>AVA: Ibex vs Spike evidence replay</h1>",
           '<p class="note">This page replays logs recorded from lowRISC Ibex and Spike '
           "(see <code>validation/ibex/PROVENANCE.md</code>). Neither simulator was run to make it. "
           "It shows what AVA's two comparators conclude from those recordings.</p>"]
    if not doc["provenance_ok"]:
        out.append('<h2>Provenance check failed: nothing was replayed</h2><ul>')
        out += [f"<li>{_e(p)}</li>" for p in doc["provenance_problems"]]
        out.append("</ul><p>An unverified log has no verdict to show. Exit 3.</p></body></html>")
        return "\n".join(out) + "\n"
    s = doc["summary"]
    out.append(f"<p>Replay exit code: <b>{_e(doc['exit'])}</b> "
               f"({_e(len(s['missed']))} missed rows, {_e(len(s['errors']))} errors). "
               "Exit 1 means at least one injected error was not detected by a comparator.</p>")
    out.append("<h2>Correct core: verdict on the unmutated logs</h2><table><tr><th>program</th>"
               + "".join(f"<th>{_e(c)}</th>" for c in COMPARATORS) + "</tr>")
    for prog in doc["programs"]:
        res = doc["pairs"][prog]
        if "error" in res:
            out.append(f'<tr><td>{_e(prog)}</td><td colspan="2" class="error">{_e(res["error"])}</td></tr>')
            continue
        out.append(f"<tr><td>{_e(prog)}</td>" + "".join(_base_cell(res["base"][c]) for c in COMPARATORS)
                   + "</tr>")
    out.append("</table>")
    out.append("<h2>Injected errors: detection per comparator</h2><table><tr><th>comparator</th>"
               "<th>detected</th><th>missed</th><th>cannot be expressed</th><th>error</th></tr>")
    for c in COMPARATORS:
        k = s["counts"][c]
        out.append(f"<tr><td>{_e(c)}</td><td>{k['detected']}</td><td>{k['missed']}</td>"
                   f"<td>{k['inexpressible']}</td><td>{k['error']}</td></tr>")
    out.append("</table>")
    rows = sorted({r for res in doc["pairs"].values() if "rows" in res for r in res["rows"]})
    out.append("<table><tr><th>row</th>" + "".join(
        f"<th>{_e(p)}<br>{_e(c)}</th>" for p in doc["programs"] for c in COMPARATORS) + "</tr>")
    for row in rows:
        cells = []
        for p in doc["programs"]:
            for c in COMPARATORS:
                got = doc["pairs"][p].get("rows", {}).get(row, {}).get(c, {"class": "error"})
                cls = got.get("class", "error")
                cells.append(f'<td class="{_e(cls)}">{_e(cls)}</td>')
        out.append(f"<tr><td><code>{_e(row)}</code></td>{''.join(cells)}</tr>")
    out.append("</table>")
    out.append("<h2>Not checked on this channel</h2><p>Ibex's text trace does not carry these "
               "fields, so the rows that change them cannot be expressed and never count as "
               "detected:</p><ul>")
    for row, field in doc["inexpressible"].items():
        out.append(f"<li><code>{_e(row)}</code>: field <code>{_e(field)}</code></li>")
    out.append("</ul>")
    out.append("<h2>Provenance</h2><table><tr><th>file</th><th>sha256 (matches PROVENANCE.md)</th></tr>")
    for name, f in sorted(doc["fixtures"].items()):
        out.append(f"<tr><td><code>{_e(name)}</code></td><td><code>{_e(f['on_disk'])}</code></td></tr>")
    out.append("</table></body></html>")
    return "\n".join(out) + "\n"


def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-o", "--output-dir", type=Path, default=Path("work/evidence"),
                    help="where evidence.json and evidence.html go (default work/evidence)")
    ap.add_argument("--fixtures", type=Path, default=HERE / "fixtures")
    ap.add_argument("--provenance", type=Path, default=HERE / "PROVENANCE.md")
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="keep the orchestrator's own console output (one block per mutant)")
    return ap.parse_args(argv)


def main(argv=None, rows: Optional[List[str]] = None) -> int:
    """`rows` narrows the table for this script's own tests; the command line
    always replays every row."""
    args = parse_args(argv)
    if args.verbose:
        doc = replay(args.fixtures, args.provenance, rows)
    else:
        # The orchestrator logs a few INFO lines per mutant and prints its tool
        # probes on import; none of it is part of the record, which is the JSON.
        logging.disable(logging.INFO)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                doc = replay(args.fixtures, args.provenance, rows)
        finally:
            logging.disable(logging.NOTSET)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "evidence.json").write_text(
        json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    (args.output_dir / "evidence.html").write_text(render_html(doc), encoding="utf-8", newline="\n")
    if doc["provenance_ok"]:
        s = doc["summary"]
        print(f"replay_evidence: exit {doc['exit']}: {len(s['missed'])} missed, "
              f"{len(s['errors'])} errors -> {args.output_dir}")
    else:
        print(f"replay_evidence: exit 3: provenance check failed ({len(doc['provenance_problems'])} "
              f"problems), nothing replayed -> {args.output_dir}")
    return doc["exit"]


if __name__ == "__main__":
    sys.exit(main())
