Stage drivers. Each is run as its own process by `ava_evidence.manifest.run_and_record`
and exits with AVA's contract: 0 passed, 1 failed, 3 incomplete; anything else is an
error. A driver maps the tool's own report to that exit status, because the tools
used here exit 0 whatever their verdict (Verilator/Icarus testbenches call `$finish`;
cocotb's runner returns normally when a test fails). The tool's raw output is kept
as a file, and `normalize.py` re-reads it rather than trusting the exit status.
