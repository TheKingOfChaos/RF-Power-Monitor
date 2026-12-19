"""Tests for tools/bench_app/checks.py and the bundled resources the program uses when frozen."""

import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import bench_provision  # noqa: E402
import fwtool  # noqa: E402
from bench_app import checks  # noqa: E402


class FakeIO:
    def __init__(self, picotool=True):
        self.picotool = picotool

    def check_flash_tool(self):
        if not self.picotool:
            raise checks.BenchError("picotool not found")


def run(io=None, platform="linux", groups=("dialout",), udev=True, fwsign=True, data_ok=True):
    with tempfile.TemporaryDirectory() as d:
        env = {"RF_POWER_BENCH_DATA": os.path.join(d, "data")}
        with mock.patch.dict(os.environ, env):
            return checks.run_checks(io or FakeIO(), platform=platform, user_groups=lambda: list(groups),
                                     udev_has_pico=lambda: udev, fwsign_ok=lambda: fwsign,
                                     data_writable=lambda: data_ok)


def by_name(results):
    return {c.name: c for c in results}


class ChecksTests(unittest.TestCase):
    def test_all_ok_on_good_system(self):
        self.assertTrue(all(c.ok for c in run()), run())

    def test_missing_picotool_gives_install_fix_linux(self):
        c = by_name(run(FakeIO(picotool=False)))["picotool"]
        self.assertFalse(c.ok)
        self.assertIn("sudo apt install picotool", c.fix)

    def test_missing_picotool_windows_fix_mentions_bundled(self):
        c = by_name(run(FakeIO(picotool=False), platform="win32"))["picotool"]
        self.assertFalse(c.ok)
        self.assertIn("comes with the program", c.fix)

    def test_no_dialout_gives_fix(self):
        c = by_name(run(groups=("users",)))["serial port access"]
        self.assertFalse(c.ok)
        self.assertIn("sudo usermod -aG dialout", c.fix)

    def test_no_udev_rule_gives_exact_rule(self):
        c = by_name(run(udev=False))["USB access to BOOTSEL"]
        self.assertFalse(c.ok)
        self.assertIn('ATTRS{idVendor}=="2e8a"', c.fix)

    def test_windows_has_no_linux_checks_and_names_zadig(self):
        names = by_name(run(platform="win32"))
        self.assertNotIn("serial port access", names)
        self.assertIn("Zadig", names["USB access to BOOTSEL"].fix)

    def test_fwsign_missing_reported(self):
        self.assertFalse(by_name(run(fwsign=False))["signature check"].ok)

    def test_data_folder_not_writable_reported(self):
        self.assertFalse(by_name(run(data_ok=False))["data folder"].ok)


class FrozenResourceTests(unittest.TestCase):
    def frozen(self, base):
        return mock.patch.multiple(sys, frozen=True, _MEIPASS=base, create=True)

    def test_fwsign_path_frozen_uses_bundle(self):
        with self.frozen("/bundle"):
            self.assertEqual(os.path.normpath(os.path.join("/bundle", "fwsign", fwtool.EXE)),
                             os.path.normpath(fwtool.fwsign_path()))

    def test_field_header_frozen_uses_bundle(self):
        with self.frozen("/bundle"):
            self.assertEqual(os.path.normpath("/bundle/include/fw_public_key.h"),
                             os.path.normpath(fwtool.field_header()))

    def test_find_picotool_frozen_uses_bundle(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "picotool"))
            exe = os.path.join(d, "picotool", "picotool.exe")
            open(exe, "w").close()
            with self.frozen(d):
                self.assertEqual(exe, bench_provision.find_picotool(package_dir=os.path.join(d, "none"),
                                                                    which=lambda n: None))


if __name__ == "__main__":
    unittest.main()
