"""Tests for the port choice in scripts/wait_for_port.py. No hardware.

wait_for_port.py is a PlatformIO (SCons) script; its pure function is
imported here without SCons.
"""

import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

spec = importlib.util.spec_from_file_location("wait_for_port", os.path.join(ROOT, "scripts", "wait_for_port.py"))
wait_for_port = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wait_for_port)
port_to_wait_for = wait_for_port.port_to_wait_for


class PortToWaitForTest(unittest.TestCase):
    def test_port_command_line_upload_port_wins_over_ini_ports(self):
        # pio test --upload-port COM46 with test_port/upload_port = COM4 in platformio.local.ini
        self.assertEqual("COM46", port_to_wait_for("COM46", "COM4", "COM4"))

    def test_port_ini_test_port_used_without_command_line_port(self):
        self.assertEqual("COM5", port_to_wait_for("COM4", "COM5", "COM4"))

    def test_port_ini_upload_port_used_without_test_port(self):
        self.assertEqual("COM4", port_to_wait_for("COM4", "", "COM4"))

    def test_port_command_line_port_used_without_ini_ports(self):
        self.assertEqual("COM46", port_to_wait_for("COM46", "", ""))

    def test_port_empty_when_no_port_is_known(self):
        self.assertEqual("", port_to_wait_for("", "", ""))
        self.assertEqual("", port_to_wait_for(None, "", ""))

    def test_port_bootsel_drive_is_not_waited_for(self):
        self.assertEqual("", port_to_wait_for("G:", "", ""))
        self.assertEqual("COM4", port_to_wait_for("G:", "COM4", ""))

    def test_port_linux_device_path_is_a_serial_port(self):
        self.assertEqual("/dev/ttyACM0", port_to_wait_for("/dev/ttyACM0", "", ""))

    def test_port_name_comparison_ignores_case(self):
        self.assertEqual("COM4", port_to_wait_for("com4", "", "COM4"))


if __name__ == "__main__":
    unittest.main()
