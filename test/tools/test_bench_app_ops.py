"""Tests for tools/bench_app/ops.py: the new-board and connected-board runs, with fake hardware."""

import datetime
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

import serial

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_device  # noqa: E402
from bench_app import ops, releases  # noqa: E402
from bench_app.db import Database  # noqa: E402
from bench_app.profiles import Profile  # noqa: E402
from bench_device import BenchError  # noqa: E402
from bench_fakes import FakeBoard  # noqa: E402
from test_bench_device import write_release  # noqa: E402

NOW = datetime.datetime(2026, 12, 19, 10, 30, 0)
KEY = "e5" * 32
URL = "http://10.132.0.135:8074"


class FakeIO:
    """picotool, BOOTSEL, ports and the board. The board answers like firmware 3.9.0 after a load."""

    def __init__(self, board, ports_before=(), ports_after=("COM9",), touch_works=True):
        self.board = board
        self.loaded = None
        self.ports_before = list(ports_before)
        self.ports_after = list(ports_after)
        self.touch_works = touch_works
        self.bootsel_waits = []
        self.touched = None
        self.opened = []

    def check_flash_tool(self):
        pass

    def wait_bootsel(self, timeout):
        self.bootsel_waits.append(timeout)
        if self.touched and not self.touch_works and len(self.bootsel_waits) == 1:
            raise BenchError("no board in BOOTSEL")

    def reboot_to_bootsel(self, port):
        self.touched = port

    def load(self, uf2):
        self.loaded = uf2
        self.board.values["firmware"] = os.path.basename(uf2).split("-")[3]
        self.board.snmp = True
        self.board.values.setdefault("hwrev", "2/3")
        self.board.values.setdefault("hwrevsource", "detected")

    def pico_ports(self):
        if self.loaded:
            return self.ports_after
        if self.touched:
            return []  # in BOOTSEL: no serial port
        return self.ports_before

    def open_serial(self, port):
        self.opened.append(port)
        return self.board

    def now(self):
        return NOW

    def sleep(self, seconds):
        pass


def new_board_fake(**kw):
    board = FakeBoard(firmware="3.8.0", **kw)
    return board, FakeIO(board)


class OpsTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"RF_POWER_BENCH_DATA": os.path.join(self.tmp.name, "data")})
        env.start()
        self.addCleanup(env.stop)
        verify = mock.patch.object(bench_device, "verify_signature", lambda fw: None)  # dummy releases
        verify.start()
        self.addCleanup(verify.stop)
        self.db_path = os.path.join(self.tmp.name, "bench.sqlite3")
        self.db = Database(self.db_path)
        self.addCleanup(self.db.close)
        self.labels = os.path.join(self.tmp.name, "labels")
        src = os.path.join(self.tmp.name, "src")
        os.makedirs(src)
        for v in ("3.9.0",):
            releases.import_release(self.db, write_release(src, name="rf-power-monitor-%s-usb.uf2" % v, version=v,
                                                           key_id=bench_device.field_key_id()))
        self.pid = self.db.add_profile(Profile(name="Customer X", community="rfit", sys_contact="ops@example.com",
                                               sys_location="Rack 4", trap="dhcp", update_url=URL, update_key=KEY))
        self.steps = []

    def bench(self, io):
        b = ops.Bench(self.db, io=io, labels_dir=self.labels,
                         progress=lambda kind, text: self.steps.append((kind, text)),
                         log_path=os.path.join(self.tmp.name, "bench.log"))
        self.addCleanup(b.close)
        return b

    def events(self):
        return [dict(r) for r in self.db.conn.execute("SELECT * FROM events ORDER BY id")]


class NewBoardTests(OpsTestBase):
    def test_new_board_happy_path_records_event_and_labels(self):
        board, fake = new_board_fake()
        r = self.bench(fake).new_board(self.pid, "3", confirm=lambda q: True)
        self.assertEqual(("RF-Power-A1B2C3", "3.9.0", "rev 3"), (r.hostname, r.firmware, r.revision))
        for kind in ("png", "preview", "svg", "pdf"):
            self.assertTrue(os.path.exists(r.labels[kind]), kind)
        ev = self.events()[-1]
        self.assertEqual(("new", "ok", self.pid, "3.9.0"), (ev["action"], ev["result"], ev["profile_id"],
                                                            ev["firmware_after"]))
        self.assertEqual("k7mq2xr9tp", self.db.board(r.mac)["password"])
        self.assertEqual("rfit", board.snmp_default["community"])
        self.assertEqual((URL, KEY), (board.update_url, board.update_key))
        self.assertEqual("1", board.values["locked"])
        self.assertEqual(str(self.pid), self.db.get_meta("last_profile_id"))

    def test_new_board_on_a_worker_thread_with_the_database_opened_on_the_main_thread(self):
        # As the window runs it: Database and Bench made on the main thread, the run on another
        import threading
        _board, fake = new_board_fake()
        bench = self.bench(fake)
        out = []

        def work():
            try:
                out.append(bench.new_board(self.pid, "3", confirm=lambda q: True))
            except Exception as e:  # noqa: BLE001 - the test reports it
                out.append(e)
        t = threading.Thread(target=work)
        t.start()
        t.join(30)
        self.assertIsInstance(out[0], ops.BoardResult)
        self.assertEqual("ok", self.events()[-1]["result"])

    def test_new_board_labels_go_to_the_folder_set_in_admin(self):
        folder = os.path.join(self.tmp.name, "chosen")
        self.db.set_meta("labels_dir", folder)
        _board, fake = new_board_fake()
        b = ops.Bench(self.db, io=fake, log_path=os.path.join(self.tmp.name, "bench.log"))
        self.addCleanup(b.close)
        r = b.new_board(self.pid, "3", confirm=lambda q: True)
        self.assertEqual(folder, os.path.dirname(r.labels["pdf"]))

    def test_interrupted_records_a_failed_event_for_the_board_in_progress(self):
        _board, fake = new_board_fake()
        bench = self.bench(fake)
        bench.progress = lambda kind, text: bench.interrupted() if text == "Applying profile" and kind == "step" \
            else None
        r = bench.new_board(self.pid, "3", confirm=lambda q: True)
        failed = [e for e in self.events() if e["result"] == "failed"]
        self.assertEqual(1, len(failed))
        self.assertEqual((r.mac, "new"), (failed[0]["mac"], failed[0]["action"]))
        self.assertIn("window was closed", failed[0]["error"])

    def test_interrupted_without_a_run_records_nothing(self):
        _board, fake = new_board_fake()
        self.bench(fake).interrupted()
        self.assertEqual([], self.events())

    def test_new_board_file_error_is_not_called_unplugged(self):
        _board, fake = new_board_fake()
        blocker = os.path.join(self.tmp.name, "a file")
        open(blocker, "w").close()
        b = ops.Bench(self.db, io=fake, labels_dir=os.path.join(blocker, "labels"),
                      log_path=os.path.join(self.tmp.name, "bench.log"))
        self.addCleanup(b.close)
        with self.assertRaises(BenchError) as cm:
            b.new_board(self.pid, "3", confirm=lambda q: True)
        self.assertNotIn("unplugged", str(cm.exception))
        self.assertIn("file", str(cm.exception))

    def test_scrub_masks_a_short_community_only_as_a_whole_word(self):
        _board, fake = new_board_fake()
        b = self.bench(fake)
        b._secrets = ("x", KEY)
        self.assertEqual("box xenon ***=*** key ***", b._scrub("box xenon x=x key " + KEY))

    def test_new_board_steps_reported_in_order(self):
        board, fake = new_board_fake()
        self.bench(fake).new_board(self.pid, "3", confirm=lambda q: True)
        started = [t for k, t in self.steps if k == "step"]
        self.assertEqual(list(ops.NEW_BOARD_STEPS), started)
        self.assertEqual(len(ops.NEW_BOARD_STEPS), sum(1 for k, _ in self.steps if k == "done"))

    def test_new_board_known_mac_asks_and_stops_on_no(self):
        board, fake = new_board_fake()
        self.bench(fake).new_board(self.pid, "3", confirm=lambda q: True)
        board2, fake2 = new_board_fake()
        asked = []
        with self.assertRaisesRegex(BenchError, "[Ss]topped"):
            self.bench(fake2).new_board(self.pid, "3", confirm=lambda q: asked.append(q) or False)
        self.assertIn("2026-12-19", asked[0])
        self.assertNotIn("pwlock", board2.sent)

    def test_new_board_refuses_before_bootsel_when_database_read_only(self):
        self.db.close()
        os.chmod(self.db_path, stat.S_IREAD)
        self.addCleanup(os.chmod, self.db_path, stat.S_IREAD | stat.S_IWRITE)
        self.db = Database(self.db_path)
        self.addCleanup(self.db.close)
        board, fake = new_board_fake()
        with self.assertRaisesRegex(BenchError, "database"):
            self.bench(fake).new_board(self.pid, "3", confirm=lambda q: True)
        self.assertEqual([], fake.bootsel_waits)

    def test_new_board_two_new_ports_refused(self):
        board = FakeBoard(firmware="3.8.0")
        fake = FakeIO(board, ports_after=("COM9", "COM10"))
        with self.assertRaisesRegex(BenchError, "several"):
            self.bench(fake).new_board(self.pid, "3", confirm=lambda q: True)

    def test_new_board_unplugged_records_failed_event_and_no_label(self):
        class Unplugged(FakeBoard):
            def command(self, line, until, timeout=5.0):
                if line == "4":
                    raise serial.SerialException("ClearCommError failed")
                return super().command(line, until, timeout)
        board = Unplugged(firmware="3.8.0")
        fake = FakeIO(board)
        with self.assertRaisesRegex(BenchError, "unplugged"):
            self.bench(fake).new_board(self.pid, "3", confirm=lambda q: True)
        ev = self.events()[-1]
        self.assertEqual(("failed", "2C:CF:67:A1:B2:C3"), (ev["result"], ev["mac"]))
        self.assertIn("ClearCommError", ev["error"])
        self.assertFalse(os.path.exists(os.path.join(self.labels, "RF-Power-A1B2C3.png")))

    def test_new_board_profile_without_update_server_clears_default(self):
        pid = self.db.add_profile(Profile(name="No updates", community="rfit"))
        board, fake = new_board_fake(updatedefault=URL, updatedefaultkey="1")
        board.update_url, board.update_key = URL, KEY
        self.bench(fake).new_board(pid, "3", confirm=lambda q: True)
        self.assertEqual("none", board.values["updatedefault"])

    def test_failed_event_never_contains_key_or_community(self):
        class Leaky(FakeBoard):
            def command(self, line, until, timeout=5.0):
                if line == "10":
                    raise OSError("write failed near %s / %s" % (KEY, "rfit"))
                return super().command(line, until, timeout)
        board = Leaky(firmware="3.8.0")
        with self.assertRaises(BenchError) as cm:
            self.bench(FakeIO(board)).new_board(self.pid, "3", confirm=lambda q: True)
        ev = self.events()[-1]
        for text in (ev["error"], str(cm.exception)):
            self.assertNotIn(KEY, text)
            self.assertNotIn("rfit", text)
        with open(os.path.join(self.tmp.name, "bench.log"), encoding="utf-8") as f:
            log = f.read()
        self.assertNotIn(KEY, log)
        self.assertIn("failed", log)

    def test_only_one_run_at_a_time(self):
        board, fake = new_board_fake()
        b = self.bench(fake)
        b._lock.acquire()
        with self.assertRaisesRegex(BenchError, "already"):
            b.new_board(self.pid, "3", confirm=lambda q: True)


class UpdateBoardTests(OpsTestBase):
    def connected(self, firmware="3.9.0", ports=("COM9",), **kw):
        board = FakeBoard(firmware=firmware, snmp=firmware >= "3.9.0", hwrev="3", hwrevsource="stored",
                          locked="1", **kw)
        return board, FakeIO(board, ports_before=ports, ports_after=("COM12",))

    def test_update_board_applies_profile_without_flash(self):
        board, fake = self.connected()
        r = self.bench(fake).update_board(firmware=True, profile_id=self.pid, revision=None,
                                          choose_port=lambda p: p[0], confirm=lambda q: True)
        self.assertIsNone(fake.loaded)  # same version: skipped
        self.assertEqual("rfit", board.snmp_default["community"])
        self.assertTrue(os.path.exists(r.labels["pdf"]))
        ev = self.events()[-1]
        self.assertEqual(("update", "ok", "3.9.0", "3.9.0"), (ev["action"], ev["result"], ev["firmware_before"],
                                                              ev["firmware_after"]))

    def run_update(self, fake, revision=None, answers=None):
        """update_board with the profile; answers: question text part -> yes/no (anything else: yes)."""
        asked = []

        def confirm(q):
            asked.append(q)
            return next((a for part, a in (answers or {}).items() if part in q), True)
        r = self.bench(fake).update_board(firmware=False, profile_id=self.pid, revision=revision,
                                          choose_port=lambda p: p[0], confirm=confirm)
        return r, asked

    def test_update_board_keeps_the_boards_stored_revision_when_the_worker_says_no(self):
        board, fake = self.connected()  # stores rev 3
        r, asked = self.run_update(fake, revision="2", answers={"rev 2": False})
        self.assertTrue(any("rev 3" in q and "rev 2" in q for q in asked), asked)
        self.assertEqual(("3", "rev 3"), (board.values["hwrev"], r.revision))

    def test_update_board_changes_the_stored_revision_after_yes(self):
        board, fake = self.connected()
        r, _asked = self.run_update(fake, revision="2", answers={"rev 2": True})
        self.assertEqual(("2", "rev 2"), (board.values["hwrev"], r.revision))

    def test_update_board_stored_revision_wins_over_the_database(self):
        board, fake = self.connected()
        mac = board.values["mac"].upper()
        self.db.record(dict(time="2026-12-01T10:00:00", mac=mac, action="import", firmware_before="",
                            firmware_after="", profile_id=None, result="ok", error="", labels={}),
                       dict(mac=mac, hostname="h", serial="s", revision="rev 2", password="p"))
        r, asked = self.run_update(fake)
        self.assertEqual(("3", "rev 3"), (board.values["hwrev"], r.revision))
        self.assertEqual([], asked)

    def test_update_board_asks_before_replacing_other_snmp_settings(self):
        board, fake = self.connected()
        board.snmp_settings["community"] = "other-customer"
        with self.assertRaises(ops.Stopped):
            self.run_update(fake, answers={"SNMP settings": False})
        self.assertEqual("other-customer", board.snmp_settings["community"])
        self.assertNotIn("4", board.sent)
        self.assertNotIn("other-customer", self.events()[-1]["error"] or "")

    def test_update_board_does_not_ask_for_factory_or_same_profile_settings(self):
        board, fake = self.connected()  # community public: factory settings
        _r, asked = self.run_update(fake)
        _r, asked2 = self.run_update(fake)  # now the profile's own settings
        self.assertEqual([], asked + asked2)

    def test_update_board_asks_which_port(self):
        board, fake = self.connected(ports=("COM9", "COM10"))
        asked = []
        self.bench(fake).update_board(firmware=False, profile_id=self.pid, revision=None,
                                      choose_port=lambda p: asked.append(list(p)) or "COM10", confirm=lambda q: True)
        self.assertEqual([["COM9", "COM10"]], asked)
        self.assertEqual("COM10", fake.opened[0])

    def test_update_board_no_board_refused(self):
        board, fake = self.connected(ports=())
        with self.assertRaisesRegex(BenchError, "No board"):
            self.bench(fake).update_board(firmware=True, profile_id=None, revision=None,
                                          choose_port=lambda p: p[0], confirm=lambda q: True)

    def test_update_board_profile_forces_firmware_on_3_8_0(self):
        board, fake = self.connected(firmware="3.8.0")
        self.bench(fake).update_board(firmware=False, profile_id=self.pid, revision=None,
                                      choose_port=lambda p: p[0], confirm=lambda q: True)
        self.assertEqual("COM9", fake.touched)
        self.assertTrue(fake.loaded.endswith("rf-power-monitor-3.9.0-usb.uf2"))
        self.assertEqual("rfit", board.snmp_default["community"])
        self.assertTrue(any("3.9.0" in t for k, t in self.steps if k == "note"))

    def test_update_board_same_version_skips_flash(self):
        board, fake = self.connected()
        self.bench(fake).update_board(firmware=True, profile_id=None, revision=None,
                                      choose_port=lambda p: p[0], confirm=lambda q: True)
        self.assertIsNone(fake.touched)

    def test_update_board_downgrade_refused(self):
        board, fake = self.connected(firmware="3.10.0")
        with self.assertRaisesRegex(BenchError, "older"):
            self.bench(fake).update_board(firmware=True, profile_id=None, revision=None,
                                          choose_port=lambda p: p[0], confirm=lambda q: True)
        self.assertIsNone(fake.loaded)

    def test_update_board_bootsel_fallback_note(self):
        board, fake = self.connected(firmware="3.8.0")
        fake.touch_works = False
        self.bench(fake).update_board(firmware=True, profile_id=None, revision=None,
                                      choose_port=lambda p: p[0], confirm=lambda q: True)
        self.assertTrue(any("hold BOOTSEL" in t for k, t in self.steps if k == "note"))
        self.assertEqual(2, len(fake.bootsel_waits))
        self.assertIsNotNone(fake.loaded)

    def test_reprint_uses_board_row(self):
        board, fake = new_board_fake()
        r = self.bench(fake).new_board(self.pid, "3", confirm=lambda q: True)
        for path in r.labels.values():
            os.remove(path)
        files = self.bench(FakeIO(FakeBoard())).reprint(r.mac)
        self.assertTrue(os.path.exists(files["png"]))
        self.assertEqual("reprint", self.events()[-1]["action"])


if __name__ == "__main__":
    unittest.main()
