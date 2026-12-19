"""Day 7 root-cause validation: development and holdout histories, scored blind.

    python -m ava_graph.intel.validation --out DIR [--split dev|holdout|both]
                                         [--engine-root PATH] [--label NAME]

How the split works

* ``holdout.build(seed)`` generates a history of real process runs on a small
  synthetic design with faults injected by mutation, and returns the ground
  truth separately.  ``DEV_SEEDS`` are for development; ``HOLDOUT_SEEDS`` are
  meant to be run once, after the engine is frozen.  The engine has no access
  to either seed list's truth.
* For each seed this module writes three things to three directories:
  ``graphs/`` (what the ingester recorded), ``requests/`` (opaque ids to
  analyse) and ``truth/`` (the answers).  ``infer.py`` is then started as a
  separate process with the graph and the requests only.
* ``leakage()`` checks each graph file for scenario class names and truth
  markers, and ``engine_imports()`` checks that no engine module imports the
  generator, the fixture or this module.

What the numbers are

Counts and rates on synthetic histories built by the same author as the engine.
They measure whether the engine behaves as specified on faults of the kinds
the generator injects.  They are not accuracy on real designs or real
regressions, and must not be quoted as such.
"""
from __future__ import annotations

import argparse
import ast
import collections
import hashlib
import json
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from . import holdout as HO

DEV_SEEDS = (1, 2, 3)
HOLDOUT_SEEDS = (101, 102, 103, 104, 105)
DECISIVE = ("confirmed", "strongly_supported")
LEAK_TOKENS = [c for c in HO.CLASSES if c != "regression"] + [
    "never give this to the engines", "ground truth", "uncommitted", "refactored", "mutated"]
NOT_ENGINE = {"holdout", "scenarios", "validation", "evaluate", "demos", "demos7", "selection", "infer"}
ROOT = Path(__file__).resolve().parents[2]
ENGINE_FILES = ["ava_graph/intel/investigate.py", "ava_graph/intel/history.py", "ava_graph/rootcause.py",
                "ava_graph/queries.py"]


def prepare(seed: int, out: Path) -> Dict[str, Path]:
    """Generate one history and split it into graph, requests and truth files."""
    w = HO.build(seed)
    try:
        paths = {k: out / k / f"{seed}.json" for k in ("graphs", "requests", "truth")}
        for p in paths.values():
            p.parent.mkdir(parents=True, exist_ok=True)
        w["graph"].save(paths["graphs"])
        tr = w["truth"]
        pairs = sorted({(r["base"], r["new"]) for r in tr["rows"]})
        req = {"compare": [list(p) for p in pairs], "investigate": [f["execution"] for f in tr["failures"]]}
        paths["requests"].write_text(json.dumps(req, indent=1), encoding="utf-8")
        paths["truth"].write_text(json.dumps(tr, indent=1), encoding="utf-8")
        return paths
    finally:
        HO.cleanup(w)


def leakage(graph_file: Path, truth: Dict[str, Any]) -> List[str]:
    """Return every truth marker found in the graph file (an empty list is a pass)."""
    text = graph_file.read_text(encoding="utf-8")
    found = [t for t in LEAK_TOKENS if t in text]
    for ev in truth["events"]:
        for change in list(ev.get("mutated", {}).values()) + list(ev.get("uncommitted", {}).values()):
            if f'"{change["to"]}"' in text:
                found.append(f"mutant expression {change['to']!r}")
    return found


CAMPAIGN_HARNESS = {"bench", "benchmark", "demos8"}
# Day 10: the workflow drives the synthetic fixture (its runner, its front end, its controlled
# changes) and calls the guarded engines; it is not an engine.  tests/test_day10.py checks that
# it never reads the generator's labels.
ORCHESTRATION = {"workflow", "demo10"}


def engine_imports(root: Path = ROOT) -> List[str]:
    """Engine modules that import the generator, the fixture or the scorer."""
    bad = []
    for py in sorted((root / "ava_graph").rglob("*.py")):
        if py.parent.name == "intel" and py.stem in NOT_ENGINE:
            continue
        if py.parent.name == "campaign" and py.stem in CAMPAIGN_HARNESS:
            continue  # Day 8 fixture, benchmark and demos; campaign.benchmark.engine_imports guards its engines
        if py.parent.name == "ava_graph" and py.stem in ORCHESTRATION:
            continue
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""] + [a.name for a in node.names]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            for n in names:
                if n.split(".")[-1] in NOT_ENGINE - {"infer"}:
                    if py.name == "__main__.py":
                        continue  # the CLI's demo command builds the fixture; it is not an engine
                    bad.append(f"{py.relative_to(root)} imports {n}")
    return bad


def infer(paths: Dict[str, Path], pred: Path, engine_root: Path, timeout: int = 900) -> Dict[str, Any]:
    pred.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(ROOT / "ava_graph" / "intel" / "infer.py"), "--graph", str(paths["graphs"]),
           "--requests", str(paths["requests"]), "--out", str(pred), "--engine-root", str(engine_root)]
    t0 = time.perf_counter()
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=str(paths["graphs"].parent))
    if p.returncode:
        raise RuntimeError(f"inference failed ({p.returncode}): {p.stderr[-2000:]}")
    return {"seconds": round(time.perf_counter() - t0, 2), "command": cmd}


def _rates(tp: int, fp: int, tn: int, fn: int) -> Dict[str, Any]:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f1 = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    rnd = lambda x: None if x is None else round(x, 3)  # noqa: E731
    return {"tp": tp, "fp": fp, "tn": tn, "fn": fn, "precision": rnd(p), "recall": rnd(r), "f1": rnd(f1)}


def score(truth: Dict[str, Any], pred: Dict[str, Any]) -> Dict[str, Any]:
    """Score one history.  Positive class: a regression (rows) / a named cause (failures)."""
    got = {(c["base"], c["new"], t["test"]): t for c in pred["compare"] for t in c["tests"]}
    reg = collections.Counter()
    reg_by_class: Dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    reg_err = []
    for r in truth["rows"]:
        t = got.get((r["base"], r["new"], r["test"]))
        p = bool(t and t["status"] == "new_failure" and t["regression"])
        cell = ("tp" if r["regression"] else "fp") if p else ("fn" if r["regression"] else "tn")
        reg[cell] += 1
        reg_by_class[r["class"].split(":")[0] if not r["class"].startswith("restore") else "restore"][cell] += 1
        if cell in ("fp", "fn"):
            reg_err.append({"class": r["class"], "test": r["test"], "cell": cell,
                            "status": t and t["status"], "cause": t and t["cause"]})

    inv = {x["execution"]: x for x in pred["investigate"]}
    rc = collections.Counter()
    rc_by_class: Dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    tiers = collections.Counter()
    conf = collections.Counter()
    rc_err = []
    for f in truth["failures"]:
        x = inv.get(f["execution"], {})
        tier, kind, commit = x.get("tier"), x.get("kind"), x.get("commit")
        tiers[tier] += 1
        decisive = tier in DECISIVE and kind is not None
        exp = f["expected"]
        right = ((exp == "commit" and kind == "commit" and commit and f["commit"].startswith(commit[:12]))
                 or (exp == "environment" and kind in ("environment", "configuration")))
        if decisive:
            cell = "tp" if right else "fp"
        else:
            cell = "fn" if exp in ("commit", "environment") else "tn"
        rc[cell] += 1
        rc_by_class[f["class"]][cell] += 1
        if tier == "confirmed":
            conf["correct" if right else "wrong"] += 1
        if cell in ("fp", "fn"):
            rc_err.append({"class": f["class"], "test": f["test"], "expected": exp, "cell": cell,
                           "tier": tier, "kind": kind, "gate": x.get("gate"),
                           "hypotheses": [(h["kind"], h["tier"]) for h in x.get("hypotheses", [])]})
    return {"regression_detection": dict(reg), "regression_by_class": {k: dict(v) for k, v in reg_by_class.items()},
            "regression_errors": reg_err,
            "root_cause": dict(rc), "root_cause_by_class": {k: dict(v) for k, v in rc_by_class.items()},
            "root_cause_errors": rc_err, "tiers": dict(tiers), "confirmed": dict(conf)}


def _sum(parts: Iterable[Dict[str, Any]], key: str) -> Dict[str, int]:
    tot = collections.Counter()
    for p in parts:
        tot.update(p[key])
    return dict(tot)


def run(seeds: Iterable[int], out: Path, engine_root: Path, label: str) -> Dict[str, Any]:
    per, sizes = [], collections.Counter()
    classes, expected = collections.Counter(), collections.Counter()
    leaks: Dict[int, List[str]] = {}
    for sd in seeds:
        paths = prepare(sd, out)
        truth = json.loads(paths["truth"].read_text(encoding="utf-8"))
        leaks[sd] = leakage(paths["graphs"], truth)
        meta = infer(paths, out / f"pred-{label}" / f"{sd}.json", engine_root)
        pred = json.loads((out / f"pred-{label}" / f"{sd}.json").read_text(encoding="utf-8"))
        s = score(truth, pred)
        s.update(seed=sd, inference_seconds=meta["seconds"])
        per.append(s)
        sizes.update(rows=len(truth["rows"]), failures=len(truth["failures"]),
                     positives=sum(r["regression"] for r in truth["rows"]), events=len(truth["events"]))
        classes.update(e["class"] for e in truth["events"])
        expected.update(f["expected"] for f in truth["failures"])
    reg, rc = _sum(per, "regression_detection"), _sum(per, "root_cause")
    g = lambda d, k: d.get(k, 0)  # noqa: E731
    conf = _sum(per, "confirmed")
    digests = {f: hashlib.sha256((engine_root / f).read_bytes()).hexdigest()[:16]
               for f in ENGINE_FILES if (engine_root / f).exists()}
    return {
        "engine": label, "engine_root": str(engine_root), "engine_file_sha256_16": digests,
        "seeds": list(seeds),
        "dataset": {"histories": len(per), **dict(sizes), "event_classes": dict(classes),
                    "failure_expectations": dict(expected)},
        "regression_detection": _rates(g(reg, "tp"), g(reg, "fp"), g(reg, "tn"), g(reg, "fn")),
        "root_cause": _rates(g(rc, "tp"), g(rc, "fp"), g(rc, "tn"), g(rc, "fn")),
        "confirmed_precision": (round(g(conf, "correct") / (g(conf, "correct") + g(conf, "wrong")), 3)
                                if conf else None),
        "confirmed": conf, "tiers": _sum(per, "tiers"),
        "leakage": {"graph_markers": leaks, "engine_imports": engine_imports()},
        "per_seed": per,
    }


LIMITS = [
    "synthetic design (9 one-line modules) and a Python reference simulator; no Verilator, Spike or Vivado ran",
    "the generator, its fault classes and the engine were written by the same person, so the holdout is "
    "independent of the development seeds, not of the author's assumptions",
    "faults are single operator mutations; real defects (timing, X-propagation, protocol) are not modelled",
    "one regression per event at most per module; ten classes, each seen once per history",
    "these are behaviour checks against a known construction, not accuracy on real regressions",
]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--split", choices=["dev", "holdout", "both"], default="dev")
    ap.add_argument("--engine-root", default=str(ROOT))
    ap.add_argument("--label", default="day7")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    res: Dict[str, Any] = {"machine": {"python": platform.python_version(), "platform": platform.platform()},
                           "limitations": LIMITS}
    if a.split in ("dev", "both"):
        res["dev"] = run(DEV_SEEDS, out / "dev", Path(a.engine_root), a.label)
    if a.split in ("holdout", "both"):
        res["holdout"] = run(HOLDOUT_SEEDS, out / "holdout", Path(a.engine_root), a.label)
    (out / f"results-{a.label}.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    for k in ("dev", "holdout"):
        if k in res:
            r = res[k]
            print(k, "regression", r["regression_detection"], "\n   root_cause", r["root_cause"],
                  "\n   confirmed", r["confirmed"], "tiers", r["tiers"], "leaks",
                  {s: v for s, v in r["leakage"]["graph_markers"].items() if v}, r["leakage"]["engine_imports"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
