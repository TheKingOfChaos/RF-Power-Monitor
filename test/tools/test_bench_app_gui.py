"""Tests for tools/bench_app/gui.py (the worker view) with a fake Bench. Skipped without a display."""

import os
import sys
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from bench_app import gui  # noqa: E402
from bench_app.checks import Check  # noqa: E402
from bench_app.db import Database  # noqa: E402
from bench_app.ops import BoardResult  # noqa: E402
from bench_app.profiles import Profile  # noqa: E402
from bench_device import BenchError  # noqa: E402


class FakeBench:
    """Runs report steps; new_board waits for release before it ends (or fails with fail)."""

    def __init__(self):
        self.progress = lambda k, t: None
        self.release = threading.Event()
        self.fail = None
        self.calls = []

    def new_board(self, profile_id, revision, confirm):
        self.calls.append(("new", profile_id, revision))
        self.progress("step", "Reading the board")
        self.progress("done", "Reading the board")
        self.release.wait(5)
        if self.fail:
            raise self.fail
        return BoardResult("2C:CF:67:A1:B2:C3", "RF-Power-A1B2C3", "E661", "3.9.0", "rev 3", "k7mq2xr9tp", profile_id,
                           {"png": "x.png"}, [])

    def update_board(self, firmware, profile_id, revision, choose_port, confirm):
        self.calls.append(("update", firmware, profile_id))
        return BoardResult("2C:CF:67:A1:B2:C3", "RF-Power-A1B2C3", "E661", "3.9.0", "rev 3", "k7mq2xr9tp", profile_id,
                           {"png": "x.png"}, [])

    def reprint(self, mac):
        self.calls.append(("reprint", mac))
        return {"png": "x.png"}

    def interrupted(self):
        self.calls.append(("interrupted",))


class GuiTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("no display")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Database(os.path.join(self.tmp.name, "bench.sqlite3"))
        self.addCleanup(self.db.close)
        self.p1 = self.db.add_profile(Profile(name="Alpha", community="a"))
        self.p2 = self.db.add_profile(Profile(name="Beta", community="b", revision="2"))
        self.bench = FakeBench()

    def view(self):
        v = gui.WorkerView(self.root, self.bench, self.db, open_file=lambda p: None)
        v.pack()
        return v

    def pump(self, cond, timeout=3.0):
        end = time.time() + timeout
        while time.time() < end:
            self.root.update()
            if cond():
                return True
            time.sleep(0.01)
        return False

    def test_buttons_disabled_while_running(self):
        v = self.view()
        v.start_new()
        self.assertTrue(self.pump(lambda: v.new_btn.instate(["disabled"])))
        self.assertTrue(v.update_btn.instate(["disabled"]))
        self.bench.release.set()
        self.assertTrue(self.pump(lambda: not v.new_btn.instate(["disabled"])))

    def test_reprint_disabled_and_no_second_run_while_running(self):
        v = self.view()
        v.start_new()
        self.assertTrue(self.pump(lambda: v.reprint_btn.instate(["disabled"])))
        v.start_update()  # e.g. a key shortcut while the first run goes on
        self.root.update()
        self.assertEqual(["new"], [c[0] for c in self.bench.calls])
        self.bench.release.set()
        self.assertTrue(self.pump(lambda: not v.reprint_btn.instate(["disabled"])))

    def test_close_while_running_asks_and_records_the_interruption(self):
        v = self.view()
        self.assertTrue(v.on_close(ask=lambda q: self.fail("asked while idle")))
        v.start_new()
        self.assertTrue(self.pump(lambda: v.new_btn.instate(["disabled"])))
        self.assertFalse(v.on_close(ask=lambda q: False))
        self.assertNotIn(("interrupted",), self.bench.calls)
        self.assertTrue(v.on_close(ask=lambda q: True))
        self.assertIn(("interrupted",), self.bench.calls)
        self.bench.release.set()

    def test_steps_shown_from_progress_queue(self):
        v = self.view()
        v.start_new()
        self.assertTrue(self.pump(lambda: "\u2713 Reading the board" in v.steps_text()))
        self.bench.release.set()
        self.assertTrue(self.pump(lambda: "RF-Power-A1B2C3" in v.result_var.get()))

    def test_failure_shows_worker_sentence(self):
        err = BenchError("The board was unplugged or its port closed: plug it in and use Update connected board.")
        err.detail = "ClearCommError failed"
        self.bench.fail = err
        self.bench.release.set()
        v = self.view()
        v.start_new()
        self.assertTrue(self.pump(lambda: "unplugged" in v.error_var.get()))
        self.assertIn("ClearCommError", v.details_text())

    def test_profile_choice_remembered(self):
        self.db.set_meta("last_profile_id", str(self.p2))
        v = self.view()
        self.assertEqual("Beta", v.profile_var.get())
        self.assertEqual("2", v.revision_var.get())  # the profile's revision
        self.bench.release.set()
        v.start_new()
        self.assertTrue(self.pump(lambda: self.bench.calls))
        self.assertEqual(("new", self.p2, "2"), self.bench.calls[0])

    def test_no_profile_refuses_start(self):
        for p in self.db.profiles():
            self.db.retire_profile(p.id)
        v = self.view()
        v.start_new()
        self.root.update()
        self.assertIn("profile", v.error_var.get())
        self.assertEqual([], self.bench.calls)

    def test_search_filters_rows(self):
        for mac, host in (("2C:CF:67:00:00:01", "RF-Power-000001"), ("2C:CF:67:00:00:02", "RF-Power-000002")):
            self.db.record(dict(time="2026-12-19T10:00:00", mac=mac, action="new", result="ok", firmware_after="3.9.0"),
                           dict(mac=mac, hostname=host, serial="S" + mac[-2:], revision="rev 3", password="p"))
        v = self.view()
        self.assertEqual(2, len(v.tree.get_children()))
        v.search_var.set("000001")
        self.root.update()
        self.assertEqual(1, len(v.tree.get_children()))

    def test_password_not_in_device_list(self):
        self.db.record(dict(time="2026-12-19T10:00:00", mac="M1", action="new", result="ok"),
                       dict(mac="M1", hostname="H1", serial="S1", revision="rev 3", password="k7mq2xr9tp"))
        v = self.view()
        for iid in v.tree.get_children():
            self.assertNotIn("k7mq2xr9tp", v.tree.item(iid, "values"))


class SelfTestTests(unittest.TestCase):
    def run_main(self, results):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"RF_POWER_BENCH_DATA": d}), \
                mock.patch.object(gui, "run_checks", return_value=results), \
                mock.patch("builtins.print"):
            return gui.main(["--self-test"])

    def test_self_test_writes_report_file(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"RF_POWER_BENCH_DATA": d}), \
                mock.patch.object(gui, "run_checks", return_value=[Check("data folder", False, "fix it")]), \
                mock.patch("builtins.print"):
            gui.main(["--self-test"])
            with open(os.path.join(d, "logs", "self-test.txt"), encoding="utf-8") as f:
                text = f.read()
        self.assertIn("data folder", text)
        self.assertIn("fix it", text)

    def test_self_test_exit_code(self):
        self.assertEqual(0, self.run_main([Check("picotool", True)]))
        self.assertEqual(1, self.run_main([Check("picotool", True), Check("data folder", False, "fix")]))


class ErrorDialogTests(unittest.TestCase):
    """The Windows program has no console: an error must reach the worker as a dialog and a file."""

    def test_start_error_shows_dialog_and_writes_file(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"RF_POWER_BENCH_DATA": d}), \
                mock.patch("bench_app.db.Database", side_effect=BenchError("the database is broken")), \
                mock.patch.object(gui, "show_error") as shown:
            self.assertEqual(1, gui.main([]))
            with open(os.path.join(d, "logs", "error.txt"), encoding="utf-8") as f:
                text = f.read()
        self.assertIn("the database is broken", shown.call_args[0][0])
        self.assertIn("the database is broken", text)

    def test_button_error_shows_dialog(self):
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("no display")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"RF_POWER_BENCH_DATA": d}), \
                mock.patch.object(gui, "show_error") as shown:
            gui.install_error_handler(root)
            root.report_callback_exception(OSError, OSError("disk full"), None)
        self.assertIn("disk full", shown.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
