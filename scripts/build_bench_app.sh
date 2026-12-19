#!/usr/bin/env bash
# Build the bench program for Linux in WSL Ubuntu (or on a Linux PC): dist/rf-power-bench-linux.
#   wsl -d Ubuntu -- bash scripts/build_bench_app.sh
# Needs python3-venv, python3-tk and g++ (sudo apt install python3-venv python3-tk g++).
# The result runs on Linux with glibc as new as this system's or newer (Ubuntu 24.04: glibc 2.39).
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -c "import tkinter" 2>/dev/null || { echo "python3-tk is missing: sudo apt install python3-tk"; exit 1; }
VENV="$HOME/.cache/rf-power-bench-build"
if [ ! -x "$VENV/bin/python" ]; then
    python3 -m venv "$VENV" || { echo "python3-venv is missing: sudo apt install python3-venv"; exit 1; }
fi
"$VENV/bin/pip" install -q -r tools/requirements-bench.txt -r tools/requirements-bench-build.txt
# Build files of their own: the Windows build's .pio/bench_app must not be mixed in
export RF_BENCH_BUILD_DIR="$HOME/.cache/rf-power-bench-build/work"
"$VENV/bin/python" scripts/build_bench_app.py --no-self-test "$@"
echo "Self-test (picotool may be missing in WSL: install it with sudo apt install picotool):"
./dist/rf-power-bench-linux --self-test || true
