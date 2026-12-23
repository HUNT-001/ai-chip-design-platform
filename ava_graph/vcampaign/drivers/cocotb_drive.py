"""Build or run a cocotb test suite with cocotb's runner, and map the outcome to an exit status.

    cocotb_drive.py build <sim> <toplevel> <params.json> <build_dir> <source>...
    cocotb_drive.py test  <sim> <toplevel> <build_dir> <test_dir> <module> <seed> <results.xml> [+plusarg...]

build: exit 0 when the simulator build finished and left its executable, 1 when
the build failed.  test: cocotb's runner returns normally even when a test
fails, so the verdict is read from the JUnit file it writes: exit 0 when at
least one test ran and none failed or errored, 1 when one failed, 3 when the
file is missing, unreadable or lists no test.
"""
import json
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def build(sim, top, params_json, build_dir, sources):
    from cocotb.runner import get_runner
    params = json.loads(Path(params_json).read_text(encoding="utf-8"))
    r = get_runner(sim)
    try:
        r.build(sources=[os.path.abspath(s) for s in sources], hdl_toplevel=top, build_dir=build_dir,
                parameters=params, build_args=["-Wno-fatal"] if sim == "verilator" else [], always=True)
    except (SystemExit, Exception) as exc:  # noqa: BLE001 - any build failure is a failed build
        print(f"BUILD_FAILED {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    exe = Path(build_dir) / (top if sim == "verilator" else "sim.vvp")  # cocotb 1.9 names the binary after the top
    return 0 if exe.is_file() else 1


def verdict(results_xml):
    try:
        root = ET.parse(results_xml).getroot()
    except (OSError, ET.ParseError) as exc:
        print(f"RESULTS_UNREADABLE {exc}", file=sys.stderr)
        return 3
    cases = list(root.iter("testcase"))
    if not cases:
        return 3
    bad = [c for c in cases if c.find("failure") is not None or c.find("error") is not None]
    canonical(cases, Path(results_xml).with_name("results.canonical.json"))
    return 1 if bad else 0


def canonical(cases, path):
    """The per-test verdicts without wall-clock times or paths, so a re-run can be compared byte for byte."""
    out = []
    for c in cases:
        f = c.find("failure") if c.find("failure") is not None else c.find("error")
        out.append({"name": c.get("name"), "classname": c.get("classname"), "sim_time_ns": c.get("sim_time_ns"),
                    "status": "skipped" if c.find("skipped") is not None else ("fail" if f is not None else "pass"),
                    "message": f.get("message") if f is not None else None})
    Path(path).write_text(json.dumps({"tests": out}, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def test(sim, top, build_dir, test_dir, module, seed, results_xml, plusargs):
    from cocotb.runner import get_runner
    r = get_runner(sim)
    out = os.path.abspath(results_xml)
    try:
        r.test(hdl_toplevel=top, hdl_toplevel_lang="verilog", test_module=module, test_dir=os.path.abspath(test_dir),
               build_dir=os.path.abspath(build_dir), results_xml=out, seed=int(seed), plusargs=plusargs,
               extra_env={"PYTHONDONTWRITEBYTECODE": "1"})  # no __pycache__ in the checkout: it stays clean
    except (SystemExit, Exception) as exc:  # noqa: BLE001 - the verdict still comes from the file
        print(f"RUNNER_RAISED {type(exc).__name__}: {exc}", file=sys.stderr)
    return verdict(out)


def main(argv):
    if argv[0] == "build":
        return build(argv[1], argv[2], argv[3], argv[4], argv[5:])
    if argv[0] == "test":
        return test(argv[1], argv[2], argv[3], argv[4], argv[5], argv[6], argv[7], argv[8:])
    return 4


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
