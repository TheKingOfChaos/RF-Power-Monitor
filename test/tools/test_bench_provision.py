"""Tests for tools/bench_provision.py (the bench command) with fake hardware steps."""

import contextlib
import datetime
import io
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_device  # noqa: E402
import bench_log  # noqa: E402
import bench_provision  # noqa: E402
from bench_fakes import FakeBoard  # noqa: E402
from test_bench_device import write_release  # noqa: E402

NOW = datetime.datetime(2026, 11, 7, 10, 30, 0)
UPDATE_URL = "http://10.132.0.45:8074"
UPDATE_KEY = "e5" * 32


class FakeIO:
    """Hardware steps: picotool, a board in BOOTSEL, Pico ports that change after the load, one board."""

    def __init__(self, board, ports_before=(), ports_after=("COM9",)):
        self.board = board
        self.loaded = None
        self.ports_before = list(ports_before)
        self.ports_after = list(ports_after)
        self.bootsel_asked = False
        self.opened = None

    def check_flash_tool(self):
        pass

    def wait_bootsel(self, timeout):
        self.bootsel_asked = True

    def load(self, uf2):
        self.loaded = uf2

    def pico_ports(self):
        return self.ports_after if self.loaded else self.ports_before

    def open_serial(self, port):
        self.opened = port
        return self.board

    def now(self):
        return NOW

    def sleep(self, seconds):
        pass


class ProvisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = os.path.join(self.tmp.name, "bench")
        self.log = os.path.join(self.out, "devices.csv")
        self.settings = os.path.join(self.tmp.name, "bench.ini")  # absent unless a test writes it
        # The dummy releases here are not really signed: test_bench_device checks signatures
        self.real_verify_signature = bench_device.verify_signature
        bench_device.verify_signature = lambda fw: None
        self.addCleanup(setattr, bench_device, "verify_signature", self.real_verify_signature)

    def run_main(self, argv, fake):
        err, out = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            code = bench_provision.main(argv + ["--out", self.out, "--settings", self.settings], io=fake)
        return code, out.getvalue(), err.getvalue()

    def write_settings(self, url=UPDATE_URL, key=UPDATE_KEY):
        with open(self.settings, "w", encoding="utf-8") as f:
            f.write("[update]\nurl = %s\nkey = %s\n" % (url, key))

    def release(self, key_id=None, version="3.5.0"):
        return write_release(self.tmp.name, name="rf-power-monitor-%s-usb.uf2" % version, version=version,
                             key_id=key_id or bench_device.field_key_id())

    def test_flash_run_writes_label_and_log_row(self):
        board = FakeBoard()
        fake = FakeIO(board)
        code, out, err = self.run_main(["--uf2", self.release()], fake)
        self.assertEqual(0, code, err)
        self.assertEqual("COM9", fake.opened)
        self.assertIn("pwlock", board.sent)
        self.assertTrue(board.closed)
        self.assertTrue(os.path.exists(os.path.join(self.out, "RF-Power-A1B2C3.png")))
        self.assertTrue(os.path.exists(os.path.join(self.out, "RF-Power-A1B2C3-preview.png")))
        row = bench_log.latest(self.log, "RF-Power-A1B2C3")
        self.assertEqual("k7mq2xr9tp", row["password"])
        self.assertEqual("rev 2", row["revision"])
        self.assertEqual("3.5.0", row["firmware"])
        self.assertEqual("2026-11-07T10:30:00", row["time"])
        self.assertIn("NIIMBOT", out)

    def test_flash_run_stores_the_given_revision_and_labels_it(self):
        board = FakeBoard(firmware="3.8.0", hwrev="2/3", hwrevsource="detected")
        code, out, err = self.run_main(["--uf2", self.release(version="3.8.0"), "--revision", "3"], FakeIO(board))
        self.assertEqual(0, code, err)
        self.assertIn("hwrev 3", board.sent)
        self.assertEqual("stored", board.values["hwrevsource"])
        self.assertEqual("rev 3", bench_log.latest(self.log, "RF-Power-A1B2C3")["revision"])

    def test_flash_run_refuses_rev_2_or_3_board_without_revision(self):
        board = FakeBoard(firmware="3.8.0", hwrev="2/3", hwrevsource="detected")
        code, out, err = self.run_main(["--uf2", self.release(version="3.8.0")], FakeIO(board))
        self.assertEqual(1, code)
        self.assertIn("--no-flash --revision 2 or --revision 3", err)
        self.assertNotIn("pwlock", board.sent)  # refused before the password is locked
        self.assertIsNone(bench_log.latest(self.log, "RF-Power-A1B2C3"))  # no label, no log row

    def test_run_takes_rev_1_1_from_gp29_without_revision(self):
        board = FakeBoard(firmware="3.8.0", hwrev="1.1", hwrevsource="detected")
        code, out, err = self.run_main(["--no-flash"], FakeIO(board, ports_before=("COM9",)))
        self.assertEqual(0, code, err)
        self.assertIn("hwrev 1.1", board.sent)
        self.assertEqual("rev 1.1", bench_log.latest(self.log, "RF-Power-A1B2C3")["revision"])

    def test_run_keeps_stored_revision_without_sending_hwrev(self):
        board = FakeBoard(firmware="3.8.0", hwrev="2", hwrevsource="stored")
        code, out, err = self.run_main(["--no-flash"], FakeIO(board, ports_before=("COM9",)))
        self.assertEqual(0, code, err)
        self.assertFalse(any(line.startswith("hwrev") for line in board.sent))
        self.assertEqual("rev 2", bench_log.latest(self.log, "RF-Power-A1B2C3")["revision"])

    def test_run_replaces_a_different_stored_revision_and_says_so(self):
        board = FakeBoard(firmware="3.8.0", hwrev="2", hwrevsource="stored")
        code, out, err = self.run_main(["--no-flash", "--revision", "rev 3"], FakeIO(board, ports_before=("COM9",)))
        self.assertEqual(0, code, err)
        self.assertIn("hwrev 3", board.sent)
        self.assertIn("said rev 2", out)

    def test_bad_revision_is_refused_before_the_board_is_touched(self):
        board = FakeBoard(firmware="3.8.0", hwrev="2/3", hwrevsource="detected")
        fake = FakeIO(board)
        code, out, err = self.run_main(["--uf2", self.release(version="3.8.0"), "--revision", "4"], fake)
        self.assertEqual(1, code)
        self.assertIn("not one of", err)
        self.assertFalse(fake.bootsel_asked)
        self.assertEqual([], board.sent)

    def test_old_firmware_labels_given_revision_without_storing_it(self):
        board = FakeBoard()  # 3.5.0: no hwrev
        code, out, err = self.run_main(["--uf2", self.release(), "--revision", "3"], FakeIO(board))
        self.assertEqual(0, code, err)
        self.assertFalse(any(line.startswith("hwrev") for line in board.sent))
        self.assertEqual("rev 3", bench_log.latest(self.log, "RF-Power-A1B2C3")["revision"])
        self.assertIn("cannot store the board revision", out)

    def test_flash_run_refuses_dev_signed_uf2_before_asking_for_bootsel(self):
        fake = FakeIO(FakeBoard())
        code, _, err = self.run_main(["--uf2", self.release(key_id=bench_device.dev_key_id())], fake)
        self.assertEqual(1, code)
        self.assertIn("development key", err)
        self.assertFalse(fake.bootsel_asked)

    def test_flash_run_accepts_dev_signed_uf2_with_dev_flag(self):
        board = FakeBoard(fwkey=bench_device.dev_key_id())
        code, _, err = self.run_main(["--uf2", self.release(key_id=bench_device.dev_key_id()), "--dev"],
                                     FakeIO(board))
        self.assertEqual(0, code, err)

    def test_flash_run_refuses_firmware_uf2(self):
        path = write_release(self.tmp.name, name="firmware.uf2", key_id=bench_device.field_key_id())
        fake = FakeIO(FakeBoard())
        code, _, err = self.run_main(["--uf2", path], fake)
        self.assertEqual(1, code)
        self.assertFalse(fake.bootsel_asked)

    def test_flash_run_refuses_version_mismatch(self):
        code, _, err = self.run_main(["--uf2", self.release()], FakeIO(FakeBoard(firmware="3.4.0")))
        self.assertEqual(1, code)
        self.assertIn("3.4.0", err)
        self.assertIsNone(bench_log.latest(self.log, "RF-Power-A1B2C3"))

    def test_flash_run_refuses_device_trusting_dev_key(self):
        code, _, err = self.run_main(["--uf2", self.release()], FakeIO(FakeBoard(fwkey=bench_device.dev_key_id())))
        self.assertEqual(1, code)
        self.assertIn("development key", err)

    def test_flash_run_refuses_hostname_not_matching_mac(self):
        board = FakeBoard(hostname="Rack-4")
        code, _, err = self.run_main(["--uf2", self.release()], FakeIO(board))
        self.assertEqual(1, code)
        self.assertIn("RF-Power-A1B2C3", err)
        self.assertNotIn("pwlock", board.sent)

    def test_flash_run_refuses_invalid_password(self):
        code, _, err = self.run_main(["--uf2", self.release()], FakeIO(FakeBoard(password="")))
        self.assertEqual(1, code)
        self.assertIn("password", err)

    def test_flash_run_fails_when_no_new_port_appears(self):
        fake = FakeIO(FakeBoard(), ports_before=["COM4"], ports_after=["COM4"])
        code, _, err = self.run_main(["--uf2", self.release()], fake)
        self.assertEqual(1, code)
        self.assertIn("serial port", err)

    def test_no_flash_warns_on_custom_hostname_and_continues(self):
        board = FakeBoard(hostname="Rack-4-UPS-Mon")
        fake = FakeIO(board, ports_before=["COM4"])
        code, out, err = self.run_main(["--no-flash"], fake)
        self.assertEqual(0, code, err)
        self.assertIn("Rack-4-UPS-Mon", out + err)
        self.assertIsNone(fake.loaded)
        self.assertEqual("COM4", fake.opened)
        self.assertTrue(os.path.exists(os.path.join(self.out, "Rack-4-UPS-Mon.png")))

    def test_no_flash_refuses_two_ports_without_port_option(self):
        fake = FakeIO(FakeBoard(), ports_before=["COM4", "COM5"])
        code, _, err = self.run_main(["--no-flash"], fake)
        self.assertEqual(1, code)
        self.assertIn("--port", err)
        self.assertIsNone(fake.opened)

    def test_no_flash_uses_port_option(self):
        fake = FakeIO(FakeBoard(), ports_before=["COM4", "COM5"])
        code, _, err = self.run_main(["--no-flash", "--port", "COM5"], fake)
        self.assertEqual(0, code, err)
        self.assertEqual("COM5", fake.opened)

    def test_no_flash_refuses_when_no_board_connected(self):
        code, _, err = self.run_main(["--no-flash"], FakeIO(FakeBoard(), ports_before=[]))
        self.assertEqual(1, code)

    def test_no_flash_new_row_wins_for_reprint(self):
        self.run_main(["--no-flash"], FakeIO(FakeBoard(password="abcdefghij"), ports_before=["COM4"]))
        self.run_main(["--no-flash"], FakeIO(FakeBoard(password="k7mq2xr9tp"), ports_before=["COM4"]))
        self.assertEqual("k7mq2xr9tp", bench_log.latest(self.log, "2CCF67A1B2C3")["password"])

    def test_reprint_uses_newest_row_without_device(self):
        self.run_main(["--no-flash"], FakeIO(FakeBoard(), ports_before=["COM4"]))
        os.remove(os.path.join(self.out, "RF-Power-A1B2C3.png"))
        fake = FakeIO(FakeBoard())
        code, _, err = self.run_main(["--reprint", "rf-power-a1b2c3"], fake)
        self.assertEqual(0, code, err)
        self.assertIsNone(fake.opened)
        self.assertTrue(os.path.exists(os.path.join(self.out, "RF-Power-A1B2C3.png")))

    def test_reprint_unknown_device_exits_1(self):
        code, _, err = self.run_main(["--reprint", "RF-Power-FFFFFF"], FakeIO(FakeBoard()))
        self.assertEqual(1, code)
        self.assertIn("RF-Power-FFFFFF", err)

    def test_lost_password_is_reported_and_labelled(self):
        board = FakeBoard(lost="1", locked="1")
        code, out, err = self.run_main(["--no-flash"], FakeIO(board, ports_before=["COM4"]))
        self.assertEqual(0, code, err)
        self.assertIn("lost", (out + err).lower())
        self.assertTrue(os.path.exists(os.path.join(self.out, "RF-Power-A1B2C3.png")))

    def test_flash_run_loads_the_release_file(self):
        fake = FakeIO(FakeBoard())
        path = self.release()
        code, _, err = self.run_main(["--uf2", path], fake)
        self.assertEqual(0, code, err)
        self.assertEqual(path, fake.loaded)

    def test_failed_load_stops_before_the_board_is_read(self):
        class BadFlash(FakeIO):
            def load(self, uf2):
                raise bench_device.BenchError("picotool could not write the firmware: ERROR: did not match")
        board = FakeBoard()
        fake = BadFlash(board)
        code, _, err = self.run_main(["--uf2", self.release()], fake)
        self.assertEqual(1, code)
        self.assertIn("did not match", err)
        self.assertIsNone(fake.opened)
        self.assertIsNone(bench_log.latest(self.log, "RF-Power-A1B2C3"))

    def test_missing_picotool_refused_before_asking_for_bootsel(self):
        class NoPicotool(FakeIO):
            def check_flash_tool(self):
                bench_provision.RealIO(picotool_finder=lambda: None).check_flash_tool()
        fake = NoPicotool(FakeBoard())
        code, _, err = self.run_main(["--uf2", self.release()], fake)
        self.assertEqual(1, code)
        self.assertIn("picotool not found", err)
        self.assertFalse(fake.bootsel_asked)

    def test_no_flash_does_not_need_picotool(self):
        class NoPicotool(FakeIO):
            def check_flash_tool(self):
                raise AssertionError("picotool checked on a --no-flash run")
        code, _, err = self.run_main(["--no-flash"], NoPicotool(FakeBoard(), ports_before=["COM4"]))
        self.assertEqual(0, code, err)

    def test_unexpected_os_error_is_a_refusal_not_a_traceback(self):
        class Unrunnable(FakeIO):
            def load(self, uf2):
                raise OSError(13, "Access is denied")
        code, _, err = self.run_main(["--uf2", self.release()], Unrunnable(FakeBoard()))
        self.assertEqual(1, code)
        self.assertIn("Access is denied", err)

    def test_no_flash_on_firmware_before_3_5_says_so(self):
        class OldBoard(FakeBoard):
            def command(self, line, until, timeout=5.0):
                import re
                menu = "\r\n=== RF-Power-Monitor Menu ===\r\n1. Show status\r\n?. Show this menu\r\n> "
                if not re.search(until, menu):
                    raise bench_device.BenchError("no answer from the device")
                return menu
        code, _, err = self.run_main(["--no-flash"], FakeIO(OldBoard(), ports_before=["COM4"]))
        self.assertEqual(1, code)
        self.assertIn("3.5.0", err)

    def test_settings_file_sets_update_server_default(self):
        self.write_settings()
        board = FakeBoard()
        code, out, err = self.run_main(["--uf2", self.release()], FakeIO(board))
        self.assertEqual(0, code, err)
        self.assertEqual((UPDATE_URL, UPDATE_KEY), (board.update_url, board.update_key))
        self.assertEqual(UPDATE_URL, board.values["updatedefault"])
        self.assertEqual(UPDATE_URL, bench_log.latest(self.log, "RF-Power-A1B2C3")["update"])
        self.assertIn(UPDATE_URL, out)
        self.assertNotIn(UPDATE_KEY, out + err)
        with open(self.log, encoding="utf-8") as f:
            self.assertNotIn(UPDATE_KEY, f.read())

    def test_missing_settings_file_is_noted_and_the_run_continues(self):
        board = FakeBoard()
        code, out, err = self.run_main(["--uf2", self.release()], FakeIO(board))
        self.assertEqual(0, code, err)
        self.assertIn("bench.ini", out)
        self.assertNotIn("10", board.sent)

    def test_settings_file_with_bad_key_refused_before_bootsel(self):
        self.write_settings(key="0011")
        fake = FakeIO(FakeBoard())
        code, _, err = self.run_main(["--uf2", self.release()], fake)
        self.assertEqual(1, code)
        self.assertIn("key", err)
        self.assertFalse(fake.bootsel_asked)

    def test_settings_file_without_update_section_refused(self):
        with open(self.settings, "w", encoding="utf-8") as f:
            f.write("[other]\nx = 1\n")
        code, _, err = self.run_main(["--uf2", self.release()], FakeIO(FakeBoard()))
        self.assertEqual(1, code)
        self.assertIn("[update]", err)

    def test_unwritable_log_refused_before_bootsel(self):
        os.makedirs(self.log)  # a folder where devices.csv should be: cannot be opened for writing
        fake = FakeIO(FakeBoard())
        code, _, err = self.run_main(["--uf2", self.release()], fake)
        self.assertEqual(1, code)
        self.assertIn("devices.csv", err)
        self.assertFalse(fake.bootsel_asked)

    def test_two_new_ports_after_the_flash_refused(self):
        fake = FakeIO(FakeBoard(), ports_after=["COM9", "COM10"])
        code, _, err = self.run_main(["--uf2", self.release()], fake)
        self.assertEqual(1, code)
        self.assertIn("COM10", err)
        self.assertIsNone(fake.opened)

    def test_hostname_unsafe_as_file_name_refused(self):
        board = FakeBoard(hostname="..\\..\\evil")
        code, _, err = self.run_main(["--no-flash"], FakeIO(board, ports_before=["COM4"]))
        self.assertEqual(1, code)
        self.assertIn("hostname", err)
        self.assertNotIn("pwlock", board.sent)

    def test_bad_signature_refused_before_bootsel(self):
        bench_device.verify_signature = self.real_verify_signature
        fake = FakeIO(FakeBoard())
        code, _, err = self.run_main(["--uf2", self.release()], fake)  # field key id, dummy signature
        self.assertEqual(1, code)
        self.assertIn("signature", err)
        self.assertFalse(fake.bootsel_asked)

    def test_default_uf2_is_highest_version(self):
        for v in ("3.9.0", "3.10.0", "3.2.1"):
            write_release(self.tmp.name, name="rf-power-monitor-%s-usb.uf2" % v, version=v)
        self.assertTrue(bench_provision.newest_release(self.tmp.name).endswith("rf-power-monitor-3.10.0-usb.uf2"))

    def test_default_uf2_none_when_folder_empty(self):
        self.assertIsNone(bench_provision.newest_release(self.tmp.name))


class FakePicotool:
    """subprocess.run for picotool: answers per subcommand from a list of (returncode, output)."""

    def __init__(self, **answers):
        self.answers = {k: list(v) for k, v in answers.items()}
        self.calls = []

    def __call__(self, cmd, capture_output, text, timeout):
        self.calls.append(cmd[1:])
        returncode, output = self.answers[cmd[1]].pop(0)
        return subprocess.CompletedProcess(cmd, returncode, stdout=output, stderr="")


VERIFY_MISMATCH = ("Loading into Flash: [==============================]  100%\r\n"
                   "Verifying Flash: [                              ]  1%\r\n"
                   "  First mismatch at 0x10010000\r\n"
                   "ERROR: The device contents did not match the file\r\n")


class RealIOPicotoolTests(unittest.TestCase):
    """RealIO's flash steps with picotool replaced by FakePicotool."""

    def make_io(self, run, now=None):
        clock = now or (lambda: 0.0)
        return bench_provision.RealIO(run=run, clock=clock, sleep=lambda s: None,
                                      picotool_finder=lambda: "C:\\pt\\picotool.exe")

    def test_load_writes_with_verify_then_reboots(self):
        run = FakePicotool(load=[(0, "  OK\n")], reboot=[(0, "The device was rebooted into application mode.\n")])
        self.make_io(run).load("fw-usb.uf2")
        self.assertEqual([["load", "-v", "fw-usb.uf2"], ["reboot"]], run.calls)

    def test_load_verify_mismatch_refused_without_reboot(self):
        run = FakePicotool(load=[(251, VERIFY_MISMATCH)], reboot=[(0, "")])
        with self.assertRaises(bench_device.BenchError) as cm:
            self.make_io(run).load("fw-usb.uf2")
        self.assertIn("did not match", str(cm.exception))
        self.assertNotIn("Verifying Flash", str(cm.exception))  # progress bars left out
        self.assertEqual([["load", "-v", "fw-usb.uf2"]], run.calls)

    def test_load_error_text_with_exit_0_still_refused(self):
        run = FakePicotool(load=[(0, VERIFY_MISMATCH)], reboot=[(0, "")])
        with self.assertRaises(bench_device.BenchError):
            self.make_io(run).load("fw-usb.uf2")
        self.assertNotIn(["reboot"], run.calls)

    def test_reboot_failure_says_the_firmware_is_written(self):
        run = FakePicotool(load=[(0, "  OK\n")], reboot=[(249, "No accessible RP2040 devices\n")])
        with self.assertRaises(bench_device.BenchError) as cm:
            self.make_io(run).load("fw-usb.uf2")
        self.assertIn("written and verified", str(cm.exception))
        self.assertIn("--no-flash", str(cm.exception))

    def test_wait_bootsel_returns_once_picotool_sees_the_board(self):
        none = (249, "No accessible RP2040/RP2350 devices in BOOTSEL mode were found.\n")
        run = FakePicotool(info=[none, none, (0, "Device Information\n type: RP2040\n")])
        self.make_io(run).wait_bootsel(120)
        self.assertEqual(3, len(run.calls))

    def test_wait_bootsel_times_out_with_driver_hint(self):
        ticks = iter(range(0, 1000, 50))
        none = (249, "No accessible RP2040/RP2350 devices in BOOTSEL mode were found.\n")
        run = FakePicotool(info=[none] * 10)
        with self.assertRaises(bench_device.BenchError) as cm:
            self.make_io(run, now=lambda: next(ticks)).wait_bootsel(120)
        self.assertIn("WinUSB", str(cm.exception))
        self.assertIn("No accessible", str(cm.exception))

    def test_find_picotool_prefers_the_platformio_package(self):
        with tempfile.TemporaryDirectory() as d:
            exe = os.path.join(d, "picotool.exe")
            open(exe, "w").close()
            self.assertEqual(exe, bench_provision.find_picotool(d, which=lambda name: "C:\\path\\picotool.exe"))

    def test_find_picotool_falls_back_to_path_then_none(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual("C:\\path\\picotool.exe",
                             bench_provision.find_picotool(d, which=lambda name: "C:\\path\\picotool.exe"))
            self.assertIsNone(bench_provision.find_picotool(d, which=lambda name: None))


if __name__ == "__main__":
    unittest.main(verbosity=2)
