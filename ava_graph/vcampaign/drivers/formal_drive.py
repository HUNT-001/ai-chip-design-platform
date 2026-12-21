"""Check SystemVerilog assertions with yosys + yosys-smtbmc and map the result to an exit status.

    formal_drive.py <mode> <depth> <solver> <top> <params.json> <source>...

mode ``bmc``:   bounded model check to ``depth`` steps.  PASS means no
                assertion fails within ``depth`` steps, nothing beyond.
mode ``prove``: the base case (BMC to ``depth``) and then temporal induction
                (``yosys-smtbmc -i``).  PROVEN needs both; a passing base case
                with a failing induction step is UNPROVEN, not a counterexample.

Writes ``formal_result.json`` (status, mode, depth, solver), ``yosys.log``,
``bmc.log``, ``induction.log`` (prove only) and ``cex.vcd`` on a counterexample.
Exit 0 PASS/PROVEN, 1 counterexample, 3 UNPROVEN or no verdict, 4 tool error.
"""
import json
import subprocess
import sys
from pathlib import Path


def run(cmd, log):
    p = subprocess.run(cmd, capture_output=True, text=True, check=False)
    Path(log).write_text((p.stdout or "") + (p.stderr or ""), encoding="utf-8")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main(argv):
    mode, depth, solver, top, params_json, sources = argv[0], int(argv[1]), argv[2], argv[3], argv[4], argv[5:]
    params = json.loads(Path(params_json).read_text(encoding="utf-8"))
    script = "".join(f"read -formal -sv {s}; " for s in sources)
    script += "".join(f"chparam -set {k} {int(v)} {top}; " for k, v in sorted(params.items()))
    script += f"prep -top {top}; async2sync; dffunmap; write_smt2 -wires model.smt2"
    res = {"mode": mode, "depth": depth, "solver": solver, "top": top, "params": params}
    rc, _ = run(["yosys", "-q", "-p", script], "yosys.log")
    if rc != 0 or not Path("model.smt2").is_file():
        res["status"] = "ERROR"
        res["why"] = f"yosys exited {rc}"
        Path("formal_result.json").write_text(json.dumps(res, sort_keys=True), encoding="utf-8")
        return 4
    rc, text = run(["yosys-smtbmc", "-s", solver, "--presat", "-t", str(depth), "--dump-vcd", "cex.vcd",
                    "model.smt2"], "bmc.log")
    res["bmc_exit"] = rc
    if "Status: FAILED" in text:
        res["status"] = "FAIL"
    elif "Status: PASSED" not in text:
        res["status"] = "ERROR"
        res["why"] = f"yosys-smtbmc exited {rc} without a status line"
    elif mode == "bmc":
        res["status"] = "PASS"
    else:
        rc2, text2 = run(["yosys-smtbmc", "-s", solver, "-i", "-t", str(depth), "model.smt2"], "induction.log")
        res["induction_exit"] = rc2
        res["status"] = "PROVEN" if "Status: PASSED" in text2 else (
            "UNPROVEN" if "Status: FAILED" in text2 else "ERROR")
    Path("formal_result.json").write_text(json.dumps(res, sort_keys=True), encoding="utf-8")
    return {"PASS": 0, "PROVEN": 0, "FAIL": 1, "UNPROVEN": 3}.get(res["status"], 4)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
