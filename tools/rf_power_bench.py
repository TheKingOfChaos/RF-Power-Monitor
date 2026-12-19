"""Start the bench program (RF Power Bench): python tools/rf_power_bench.py [--self-test] [--dev].
Also the entry point of the PyInstaller build (tools/bench_app/rf_power_bench.spec)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bench_app.gui import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
