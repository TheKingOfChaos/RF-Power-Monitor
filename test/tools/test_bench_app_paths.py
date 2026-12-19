"""Tests for tools/bench_app/paths.py: the data folder and bundled resources."""

import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from bench_app import paths  # noqa: E402


class PathsTests(unittest.TestCase):
    def test_data_dir_override(self):
        with tempfile.TemporaryDirectory() as d:
            target = os.path.join(d, "bench")
            with mock.patch.dict(os.environ, {"RF_POWER_BENCH_DATA": target}):
                self.assertEqual(target, paths.data_dir())
                self.assertTrue(os.path.isdir(target))
                self.assertEqual(os.path.join(target, "bench.sqlite3"), paths.db_path())
                self.assertTrue(os.path.isdir(paths.labels_dir()))
                self.assertTrue(os.path.isdir(paths.releases_dir()))
                self.assertTrue(os.path.isdir(paths.logs_dir()))

    def test_data_dir_windows_uses_appdata(self):
        with tempfile.TemporaryDirectory() as d:
            env = {"APPDATA": d}
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(os.path.join(d, "RF-Power-Bench"), paths.data_dir(platform="win32"))

    def test_data_dir_linux_uses_xdg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.dict(os.environ, {"XDG_DATA_HOME": d}, clear=True):
                self.assertEqual(os.path.join(d, "rf-power-bench"), paths.data_dir(platform="linux"))

    def test_resource_unfrozen_uses_repo(self):
        self.assertEqual(os.path.join(ROOT, "tools", "fonts", "DejaVuSans.ttf"),
                         os.path.normpath(paths.resource("tools/fonts/DejaVuSans.ttf")))

    def test_resource_frozen_uses_meipass(self):
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "_MEIPASS", "/bundle", create=True):
            self.assertEqual(os.path.normpath("/bundle/tools/fonts/x.ttf"),
                             os.path.normpath(paths.resource("tools/fonts/x.ttf")))


if __name__ == "__main__":
    unittest.main()
