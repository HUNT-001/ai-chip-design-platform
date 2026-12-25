"""Is a patched module the same as the reference?  A yosys check for the scorer only (Day 17).

    check(gold, gate, top, extra)  ->  {"verdict": EQUIVALENT | NOT_EQUIVALENT | UNKNOWN, ...}

``gold`` and ``gate`` map a path to its text; ``extra`` holds files both read
first (headers).  Both copies of ``top`` are elaborated (``prep``, memories
mapped to flops, flattened), joined in a miter, and ``sat -tempinduct``
proves the outputs equal for every input sequence or returns the step where
they differ.  Both copies start with every register at zero
(``-set-init-zero``), so a fault that only changes what a register holds
before its first write (a missing reset value) can read as EQUIVALENT here.

This is never shown to the repair engine.  The evaluation scripts use it to
tell a validated patch that is the reference behaviour from one that only
passes the tests ("plausible but wrong").
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict

MAX_STEPS = 30
# Names pasted into a ``yosys -p`` script must be one plain token.  Yosys splits the script on ``;``
# (and on whitespace, ``#`` and quotes), so anything else in a file or module name runs as commands (#259).
PATH_TOKEN = re.compile(r"[\w./\\:+~-]+")
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*")


def yosys_path(p: Any) -> str:
    s = str(p)
    if not PATH_TOKEN.fullmatch(s):
        raise ValueError(f"refusing to pass {s!r} to yosys: not a plain path")
    return s


def yosys_ident(name: Any) -> str:
    s = str(name)
    if not IDENT.fullmatch(s):
        raise ValueError(f"refusing to pass {s!r} to yosys: not a plain module name")
    return s


def _script(files: Dict[str, str], extra: Dict[str, str], top: str, name: str, d: Path) -> str:
    yosys_ident(top)
    items = list(extra.items()) + list(files.items())
    for p, _ in items:
        yosys_path(Path(p).name)
    sub = d / name
    sub.mkdir()
    paths = []
    for p, t in items:
        f = sub / Path(p).name
        f.write_text(t, encoding="utf-8")
        paths.append(yosys_path(f))
    yosys_path(sub)
    return (f"read_verilog -sv -I{sub} {' '.join(paths)}; prep -flatten -top {top}; memory_map; opt -fast; "
            f"rename {top} {name}; design -stash {name}")


def _yosys(script: str, timeout_s: int) -> Dict[str, Any]:
    try:
        p = subprocess.run(["yosys", "-p", script], capture_output=True, text=True, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return {"rc": None, "log": f"yosys did not finish in {timeout_s} s"}
    return {"rc": p.returncode, "log": p.stdout + p.stderr}


def check(gold: Dict[str, str], gate: Dict[str, str], top: str, extra: Dict[str, str],
          timeout_s: int = 300) -> Dict[str, Any]:
    """Proof first (``equiv_make``/``equiv_simple``/``equiv_induct``, registers matched by name), then, if that
    leaves anything unproven, a bounded search for a difference (miter, ``sat -seq``)."""
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        load = "; ".join([_script(gold, extra, top, "gold", d), _script(gate, extra, top, "gate", d),
                          "design -copy-from gold -as gold gold", "design -copy-from gate -as gate gate"])
        proof = _yosys(load + "; equiv_make gold gate equiv; hierarchy -top equiv; async2sync; "
                              "equiv_simple -seq 5; equiv_induct -seq 5; equiv_status -assert", timeout_s)
        if proof["rc"] == 0:
            return {"verdict": "EQUIVALENT", "method": "equiv_make + equiv_simple + equiv_induct (proof)"}
        shutil.rmtree(d / "gold"), shutil.rmtree(d / "gate")
        load = "; ".join([_script(gold, extra, top, "gold", d), _script(gate, extra, top, "gate", d),
                          "design -copy-from gold -as gold gold", "design -copy-from gate -as gate gate"])
        bmc = _yosys(load + "; miter -equiv -flatten -make_assert -ignore_gold_x gold gate miter; "
                            f"hierarchy -top miter; async2sync; sat -verify -prove-asserts -set-init-zero "
                            f"-seq {MAX_STEPS} -show-inputs miter", timeout_s)
        if re.search(r"proof did fail", bmc["log"]):
            return {"verdict": "NOT_EQUIVALENT", "method": f"miter, sat -seq {MAX_STEPS} from all-zero registers "
                                                           "(counterexample)"}
        why = next((ln for ln in (proof["log"] + bmc["log"]).splitlines() if "ERROR" in ln), "")
        return {"verdict": "UNKNOWN", "reason": why[:300] or f"no proof, and no difference within {MAX_STEPS} steps"}
