"""Tests for the bench program's build (scripts/build_bench_app.py, tools/bench_app/rf_power_bench.spec)."""

import io
import os
import sys
import unittest
from contextlib import redirect_stderr
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import build_bench_app  # noqa: E402

SPEC = os.path.join(ROOT, "tools", "bench_app", "rf_power_bench.spec")


class BuildTests(unittest.TestCase):
    def test_spec_lists_all_resources(self):
        with open(SPEC, encoding="utf-8") as f:
            spec = f.read()
        for needle in ("DejaVuSans.ttf", "fw_public_key.h", "fw_dev_public_key.h", "RF_BENCH_FWSIGN",
                       "RF_BENCH_PICOTOOL_DIR", "fontTools.ttLib.tables", "rf_power_bench.py"):
            self.assertIn(needle, spec)

    def test_datas_put_fonts_where_bench_label_looks(self):
        datas = build_bench_app.datas(fwsign="/x/fwsign.exe", picotool_dir=None)
        self.assertIn((os.path.join(ROOT, "tools", "fonts", "DejaVuSans.ttf"), "fonts"), datas)
        self.assertIn((os.path.join(ROOT, "include", "fw_public_key.h"), "include"), datas)
        self.assertIn(("/x/fwsign.exe", "fwsign"), datas)

    def test_datas_include_picotool_folder_when_given(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            for name in ("picotool.exe", "libwinpthread-1.dll", "README.md"):
                open(os.path.join(d, name), "w").close()
            datas = build_bench_app.datas(fwsign="/x/fwsign", picotool_dir=d)
        shipped = sorted(os.path.basename(src) for src, dest in datas if dest == "picotool")
        self.assertEqual(["libwinpthread-1.dll", "picotool.exe"], shipped)

    def test_build_script_refuses_without_pyinstaller(self):
        err = io.StringIO()
        with mock.patch("importlib.util.find_spec", return_value=None), redirect_stderr(err):
            self.assertEqual(1, build_bench_app.main([]))
        self.assertIn("pip install -r tools/requirements-bench-build.txt", err.getvalue())


if __name__ == "__main__":
    unittest.main()
