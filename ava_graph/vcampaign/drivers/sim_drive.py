"""Run a self-checking testbench binary and map its SIM_RESULT line to an exit status.

    sim_drive.py <log> <argv...>

Writes the testbench's stdout and stderr to <log>.  Exit 0 for
``SIM_RESULT PASS``, 1 for ``SIM_RESULT FAIL``, 3 when there is no (or more
than one) SIM_RESULT line, 4 when the binary could not run.
"""
import re
import subprocess
import sys

LINE = re.compile(r"^SIM_RESULT (PASS|FAIL) n=(\d+) fails=(\d+)\s*$", re.M)


def main(argv):
    log, cmd = argv[0], argv[1:]
    try:
        p = subprocess.run(cmd, capture_output=True, check=False)
    except OSError as exc:
        open(log, "w", encoding="utf-8").write(f"could not start: {exc}\n")
        return 4
    text = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
    with open(log, "w", encoding="utf-8") as f:
        f.write(text)
        f.write(f"\n# testbench exit status {p.returncode}\n")
    hits = LINE.findall(text)
    if len(hits) != 1:
        return 3
    return 0 if hits[0][0] == "PASS" and int(hits[0][2]) == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
