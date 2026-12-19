"""Shared helpers for the Day 11 evaluation: statistics, environment capture, output.

Nothing here touches the platform's modules.  Every experiment writes its raw
results as JSON first; summaries are computed from those files.
"""
from __future__ import annotations

import hashlib
import json
import math
import platform
import random
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]


def wilson(k: int, n: int, z: float = 1.96) -> Tuple[Optional[float], Optional[float]]:
    """95% Wilson score interval for k successes in n trials."""
    if n == 0:
        return None, None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)


def rate(k: int, n: int) -> Dict[str, Any]:
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "rate": None if n == 0 else round(k / n, 4), "ci95": [lo, hi]}


def bootstrap_mean(xs: Sequence[float], reps: int = 5000, seed: int = 11) -> Dict[str, Any]:
    """Mean with a 95% percentile bootstrap interval (resampling units, e.g. seeds)."""
    xs = list(xs)
    if not xs:
        return {"n": 0, "mean": None, "ci95": [None, None]}
    rnd = random.Random(seed)
    means = sorted(sum(rnd.choice(xs) for _ in xs) / len(xs) for _ in range(reps))
    return {"n": len(xs), "mean": round(sum(xs) / len(xs), 4),
            "ci95": [round(means[int(0.025 * reps)], 4), round(means[int(0.975 * reps) - 1], 4)]}


def sign_test(diffs: Sequence[float]) -> Dict[str, Any]:
    """Two-sided exact sign test on paired differences (ties dropped)."""
    pos = sum(1 for d in diffs if d > 0)
    neg = sum(1 for d in diffs if d < 0)
    n = pos + neg
    if n == 0:
        return {"pos": 0, "neg": 0, "ties": len(diffs), "p_two_sided": None}
    k = min(pos, neg)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return {"pos": pos, "neg": neg, "ties": len(diffs) - n, "p_two_sided": round(min(1.0, 2 * p), 4)}


def git_rev(root: Path = ROOT) -> Dict[str, Any]:
    def run(*a):
        try:
            return subprocess.run(["git", *a], cwd=root, capture_output=True, text=True,
                                  timeout=30).stdout.strip()
        except Exception:  # noqa: BLE001
            return None
    return {"commit": run("rev-parse", "HEAD"), "branch": run("rev-parse", "--abbrev-ref", "HEAD"),
            "dirty_paths": (run("status", "--porcelain") or "").splitlines()[:50]}


def environment() -> Dict[str, Any]:
    return {"python": sys.version.split()[0], "implementation": platform.python_implementation(),
            "os": platform.system(), "release": platform.release(), "machine": platform.machine(),
            "cpu_count": __import__("os").cpu_count()}


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, obj: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
    return path
