"""Regenerate docs/day15/samples: plans, risk, decisions and a cache identity for fixture changes (no tools).

    python scripts/day15_samples.py [--out docs/day15/samples]

Each sample is a change to the phase15 fixture held in memory (no commit), planned
with the catalog at the target.  Costs are the catalog hints, so every estimate in
these files is labelled an estimate.
"""
import argparse
import glob
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ava_graph.planning import cache as CA, explain as X, impact as I, knowledge as K  # noqa: E402
from ava_graph.planning import revdiff as D, risk as RK, select as S  # noqa: E402

CHANGES = {
    "ctrl_fsm": {"phase15/rtl/mc_ctrl.sv": ("      ERR:  state_d = ERR;", "      ERR:  state_d = IDLE;")},
    "fifo_protocol": {"phase15/rtl/mc_fifo.sv": ("assign out_valid_o = (count != '0);",
                                                 "assign out_valid_o = (count > 3'd1);")},
    "top_param_override": {"phase15/rtl/mc_top.sv": (".DEPTH(4)", ".DEPTH(2)")},
    "doc_only": {"phase15/rtl/mc_regfile.sv": ("// Day 15", "//  Day 15 ")},
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "docs/day15/samples"))
    out = Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    base = {Path(p).relative_to(ROOT).as_posix(): Path(p).read_text(encoding="utf-8")
            for p in glob.glob(str(ROOT / "phase15/**/*"), recursive=True)
            if os.path.isfile(p) and "__pycache__" not in Path(p).parts}
    cat = json.loads(base["phase15/catalog.json"])
    for name, edits in CHANGES.items():
        t = dict(base)
        for f, (a, b) in edits.items():
            t[f] = t[f].replace(a, b, 1)
        d = D.diff(D.MemTree(base, "fixture@base"), D.MemTree(t, f"fixture+{name}"), ["phase15/"])
        model = K.build(cat, {p: x for p, x in t.items() if p.startswith("phase15/rtl/")})
        imp = I.analyze(d, model)
        rk = RK.assess(imp, model)
        plan = S.select(model, imp, rk, {})
        (out / f"{name}_risk.json").write_text(json.dumps(rk, indent=1, sort_keys=True), encoding="utf-8")
        (out / f"{name}_plan.json").write_text(json.dumps(plan, indent=1, sort_keys=True), encoding="utf-8")
        (out / f"{name}_explain.md").write_text(X.report(plan, imp, rk), encoding="utf-8")
    t_alu = next(x for x in cat["tests"] if x["id"] == "t_alu_sim")
    probe = lambda n: {"name": n, "version": {"verilator": "Verilator 5.020 2024-01-01 rev (Debian 5.020-1)"}.get(n)}  # noqa: E731
    ident = CA.identity(t_alu, ROOT, cat["design"], probe)
    (out / "cache_identity_t_alu_sim.json").write_text(json.dumps(ident, indent=1, sort_keys=True), encoding="utf-8")
    print(f"wrote {len(list(out.iterdir()))} files to {out}")


if __name__ == "__main__":
    main()
