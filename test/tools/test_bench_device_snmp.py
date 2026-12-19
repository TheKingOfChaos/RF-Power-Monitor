"""Tests for tools/bench_device.py's SNMP commands (firmware 3.9.0): option 4, snmpdefault,
the SNMP fingerprint, removing the update default and the BOOTSEL restart. No hardware."""

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_device  # noqa: E402
from bench_device import BenchError  # noqa: E402
from bench_fakes import FakeBoard  # noqa: E402

RFIT = dict(community="rfit", sys_contact="ops@example.com", sys_location="Rack 4", trap="dhcp", trap_version="2c")


class FingerprintTests(unittest.TestCase):
    def test_snmp_fingerprint_matches_firmware_vectors(self):
        fp = bench_device.snmp_fingerprint
        self.assertEqual("42baf062bad85691", fp("public", "", "", "", "2c"))
        self.assertEqual("1687a70717a59a39", fp(**RFIT))
        self.assertEqual("14579425df9c3cc7", fp("rfit", "ops@example.com", "Rack 4", "2001:db8::162", "2c"))
        self.assertEqual("a162cded0d296e62", fp("Rfit", "ops@example.com", "Rack 4", "dhcp", "2c"))

    def test_has_snmp_default_needs_both_keys(self):
        self.assertTrue(bench_device.has_snmp_default({"snmpfp": "x", "snmpdefault": "none"}))
        self.assertFalse(bench_device.has_snmp_default({"snmpfp": "x"}))


class SnmpValueRuleTests(unittest.TestCase):
    """check_snmp_values follows the firmware (lib/netconfig parseTrapTarget, formatTrapAddress;
    option 4's '-' clears a field), so a profile it accepts is stored on the board as written."""

    def check(self, **kw):
        values = dict(community="rfit", sys_contact="", sys_location="", trap="", trap_version="2c")
        values.update(kw)
        bench_device.check_snmp_values(**values)

    def test_check_trap_refuses_ipv6_not_in_the_form_the_board_stores(self):
        # The board stores RFC 5952 text (test_netconfig formatIPv6 vectors): another spelling
        # would never match the profile's fingerprint
        for text, stored in (("2001:0db8:0:0:1:0:0:1", "2001:db8::1:0:0:1"), ("2001:DB8::1", "2001:db8::1"),
                             ("2001:db8:0:0::1", "2001:db8::1")):
            with self.assertRaisesRegex(BenchError, "write it as %s" % stored, msg=text):
                self.check(trap=text)

    def test_check_trap_accepts_ipv6_in_the_stored_form(self):
        for text in ("2001:db8::1:0:0:1", "2001:db8:0:1:1:1:1:1", "fd00::10"):
            self.check(trap=text)

    def test_check_trap_refuses_ipv6_the_board_cannot_use(self):
        for text in ("fe80::1", "::1", "::", "ff02::1", "::ffff:10.0.0.1", "fe80::1%eth0", "2001:db8::1%2"):
            with self.assertRaisesRegex(BenchError, "global or ULA unicast", msg=text):
                self.check(trap=text)

    def test_check_refuses_a_lone_dash_which_the_menu_reads_as_clear(self):
        for field in ("community", "sys_contact", "sys_location"):
            with self.assertRaisesRegex(BenchError, "-", msg=field):
                self.check(**{field: "-"})


class SetSnmpTests(unittest.TestCase):
    def test_set_snmp_sends_answers_in_menu_order(self):
        board = FakeBoard(snmp=True)
        bench_device.set_snmp(board, **RFIT)
        self.assertEqual(["4", "rfit", "", "ops@example.com", "Rack 4", "dhcp", "2c", "y"], board.sent)
        self.assertEqual(RFIT, board.snmp_settings)

    def test_set_snmp_empty_contact_sends_dash(self):
        board = FakeBoard(snmp=True)
        board.snmp_settings.update(sys_contact="old", trap="10.0.0.1")
        bench_device.set_snmp(board, "rfit", "", "Rack 4", "", "1")
        self.assertEqual(["4", "rfit", "", "-", "Rack 4", "-", "1", "y"], board.sent)
        self.assertEqual("", board.snmp_settings["sys_contact"])
        self.assertEqual("", board.snmp_settings["trap"])

    def test_set_snmp_refused_value_cancels_and_raises(self):
        board = FakeBoard(snmp=True, snmp_refuse=4)
        with self.assertRaisesRegex(BenchError, "trap destination"):
            bench_device.set_snmp(board, **RFIT)
        self.assertEqual("n", board.sent[-1])
        self.assertEqual("public", board.snmp_settings["community"])  # nothing saved

    def test_set_snmp_failure_message_has_no_community(self):
        board = FakeBoard(snmp=True, snmp_refuse=0)
        with self.assertRaises(BenchError) as cm:
            bench_device.set_snmp(board, "s3cret-community", "", "", "", "2c")
        self.assertNotIn("s3cret", str(cm.exception))

    def test_set_snmp_refuses_bad_values_before_sending(self):
        for args in (("", "", "", "", "2c"), ("x" * 32, "", "", "", "2c"), ("c", "", "", "", "3"),
                     ("c", "\u00e6", "", "", "2c"), ("c", "", "", "2001:db8::1", "1")):
            board = FakeBoard(snmp=True)
            with self.assertRaises(BenchError):
                bench_device.set_snmp(board, *args)
            self.assertEqual([], board.sent)


class ChunkedSerial:
    """A raw serial port whose answer to each line arrives in separate reads, as on the real board:
    after option 4 is saved the firmware prints its whole menu, which may come after the
    "saved" line has already been read."""

    def __init__(self, answers):
        self.answers = answers  # line sent -> list of chunks
        self.pending = []

    def write(self, data):
        self.pending += [c.encode() for c in self.answers(data.decode().rstrip("\r"))]

    def read(self, n):
        return self.pending.pop(0) if self.pending else b""


class MenuAfterSaveTests(unittest.TestCase):

    def test_set_snmp_reads_the_menu_after_saving_so_benchinfo_is_read_next(self):
        board = FakeBoard(snmp=True)
        menu = "\r\n 9) Show this menu\r\n> "

        def answers(line):
            out = board.command(line, "")
            if "saved and active" in out:
                return [out.replace("> ", ""), menu]  # the menu arrives in a later read
            return [out]
        ser = bench_device.BenchSerial("COM9")
        ser.ser = ChunkedSerial(answers)
        bench_device.set_snmp(ser, "bench-test", "", "", "dhcp", "2c")
        self.assertIn("snmpfp", bench_device.read_info(ser))


class SnmpDefaultTests(unittest.TestCase):
    def test_set_snmp_default_keeps_settings_and_checks_fingerprint(self):
        board = FakeBoard(snmp=True)
        bench_device.set_snmp(board, **RFIT)
        bench_device.set_snmp_default(board, bench_device.snmp_fingerprint(**RFIT))
        self.assertEqual(RFIT, board.snmp_default)

    def test_set_snmp_default_refuses_mismatched_fingerprint(self):
        board = FakeBoard(snmp=True)
        with self.assertRaisesRegex(BenchError, "SNMP"):
            bench_device.set_snmp_default(board, bench_device.snmp_fingerprint(**RFIT))  # board still public

    def test_set_snmp_default_refuses_firmware_before_3_9_0(self):
        with self.assertRaisesRegex(BenchError, "3.9.0"):
            bench_device.set_snmp_default(FakeBoard(), "42baf062bad85691")


class UpdateDefaultRemovalTests(unittest.TestCase):
    def test_apply_profile_without_update_server_removes_default(self):
        board = FakeBoard(snmp=True)
        bench_device.set_update_default(board, "http://10.132.0.45:8074", "d4" * 32)
        bench_device.clear_update_default(board)
        self.assertEqual("none", bench_device.read_info(board)["updatedefault"])
        self.assertEqual("", board.update_key)

    def test_clear_update_default_raises_when_option_10_not_saved(self):
        class Full(FakeBoard):
            def command(self, line, until, timeout=5.0):
                if line == "clear" and self._menu10 == "key":
                    self._menu10 = None
                    return "*****\r\nUpdate settings could not be saved (flash full)\r\n> "
                return super().command(line, until, timeout)
        board = Full(snmp=True)
        with self.assertRaisesRegex(BenchError, "did not save"):
            bench_device.clear_update_default(board)
        self.assertNotIn("updatedefault", board.sent)

    def test_clear_update_default_raises_when_still_set(self):
        class Sticky(FakeBoard):
            def command(self, line, until, timeout=5.0):
                out = super().command(line, until, timeout)
                if line == "updatedefault":
                    self.values["updatedefault"] = "http://x"
                return out
        with self.assertRaisesRegex(BenchError, "update server"):
            bench_device.clear_update_default(Sticky())


class BootselTests(unittest.TestCase):
    def test_reboot_to_bootsel_opens_port_at_1200_baud_without_dtr(self):
        fake = mock.MagicMock()
        with mock.patch("serial.Serial", return_value=fake) as cls:
            bench_device.reboot_to_bootsel("COM9")
        kwargs = cls.call_args.kwargs
        self.assertEqual("COM9", cls.call_args.args[0] if cls.call_args.args else kwargs.get("port"))
        self.assertEqual(1200, kwargs["baudrate"])
        self.assertFalse(fake.dtr)
        fake.close.assert_called()

    def test_reboot_to_bootsel_port_vanishing_is_not_an_error(self):
        # The board restarts as soon as DTR drops at 1200 baud: its port is gone before close
        import serial
        fake = mock.MagicMock()
        fake.close.side_effect = serial.SerialException("A device which does not exist was specified.")
        with mock.patch("serial.Serial", return_value=fake), mock.patch.object(bench_device, "pico_ports",
                                                                                return_value=[]):
            bench_device.reboot_to_bootsel("COM9")

    def test_reboot_to_bootsel_error_while_configuring_after_restart_is_not_an_error(self):
        import serial
        with mock.patch("serial.Serial", side_effect=serial.SerialException("Cannot configure port")), \
                mock.patch.object(bench_device, "pico_ports", return_value=[]):
            bench_device.reboot_to_bootsel("COM9")

    def test_reboot_to_bootsel_port_that_cannot_open_raises(self):
        import serial
        with mock.patch("serial.Serial", side_effect=serial.SerialException("could not open port")), \
                mock.patch.object(bench_device, "pico_ports", return_value=["COM9"]):
            with self.assertRaisesRegex(BenchError, "COM9"):
                bench_device.reboot_to_bootsel("COM9")


if __name__ == "__main__":
    unittest.main()


import bench_provision  # noqa: E402


class ProvisionNotesTests(unittest.TestCase):
    INFO = {"hostname": "Bench-7", "mac": "2C:CF:67:A1:B2:C3", "serial": "E6614103E7A1B2C3", "firmware": "3.9.0",
            "fwkey": bench_device.field_key_id(), "password": "k7mq2xr9tp", "locked": "0", "lost": "1",
            "updatedefault": "none", "updatedefaultkey": "0"}

    def test_check_returns_notes_instead_of_printing(self):
        with mock.patch("builtins.print") as p:
            notes = bench_provision._check(dict(self.INFO), None, False, flashed=False)
        p.assert_not_called()
        self.assertTrue(any("set by hand" in n for n in notes))
        self.assertTrue(any("lost its locked default password" in n for n in notes))

    def test_board_revision_returns_label_and_notes(self):
        board = FakeBoard(firmware="3.5.0")
        label, notes = bench_provision._board_revision(board, bench_device.read_info(board), "3", flashed=False)
        self.assertEqual("rev 3", label)
        self.assertTrue(any("cannot store the board revision" in n for n in notes))
