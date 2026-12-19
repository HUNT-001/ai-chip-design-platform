#!/usr/bin/env bash
# Release validation for the supported (pure-Python) suites.  Writes raw output and a summary.
#   bash scripts/release_check.sh [out_dir]      default out_dir: release-check/<UTC time>
# Needs: python3 with pytest; git.  Runs nothing that needs Verilator, Spike, Vivado or hardware.
# tests/test_agents.py needs pytest-asyncio and tests/test_llm_handler_narrow.py needs httpx;
# both run when those packages are installed and are reported as not run otherwise.
set -u
PY="${PYTHON:-python3}"
OUT="${1:-release-check/$(date -u +%Y%m%dT%H%M%SZ)}"
mkdir -p "$OUT"
{
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_head=$(git rev-parse HEAD 2>/dev/null)"
  echo "git_dirty=$([ -n "$(git status --porcelain 2>/dev/null)" ] && echo yes || echo no)"
  echo "python=$($PY -c 'import sys;print(sys.version.split()[0])')"
  echo "pytest=$($PY -m pytest --version 2>&1 | head -1)"
  echo "platform=$($PY -c 'import platform;print(platform.platform())')"
  echo "cpus=$($PY -c 'import os;print(os.cpu_count())')"
} > "$OUT/environment.txt"

IGNORE=()
missing=()
$PY -c "import pytest_asyncio" 2>/dev/null || { IGNORE+=(--ignore=tests/test_agents.py); missing+=("tests/test_agents.py (pytest-asyncio not installed)"); }
$PY -c "import httpx" 2>/dev/null || { IGNORE+=(--ignore=tests/test_llm_handler_narrow.py); missing+=("tests/test_llm_handler_narrow.py (httpx not installed)"); }
printf '%s\n' "${missing[@]:-none}" > "$OUT/not_run.txt"

CMD=("$PY" -m pytest tests/ AGENT_C AGENT_D AGENT_E "${IGNORE[@]}" -q -p no:cacheprovider -rfEsx)
echo "${CMD[*]}" > "$OUT/command.txt"
"${CMD[@]}" > "$OUT/pytest.txt" 2>&1
code=$?
echo "exit=$code" >> "$OUT/pytest.txt"
tail -n 1 "$OUT/pytest.txt" | head -1 >/dev/null
summary=$(grep -E "^=+ .*(passed|failed|error).* =+$" "$OUT/pytest.txt" | tail -1)
{
  echo "summary: ${summary:-no summary line (see pytest.txt)}"
  echo "exit: $code"
  echo "not run: $(paste -sd ';' "$OUT/not_run.txt")"
  echo "hardware-dependent (never run here): Verilator/Spike tandem runs, run_rtl_bugs.sh, Vivado, FPGA"
} | tee "$OUT/SUMMARY.txt"
exit $code
