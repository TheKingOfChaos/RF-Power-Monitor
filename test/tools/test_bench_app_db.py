"""Tests for tools/bench_app/db.py: the bench program's SQLite database. No hardware."""

import csv
import os
import sqlite3
import stat
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import bench_log  # noqa: E402
from bench_app.db import Database  # noqa: E402
from bench_app.profiles import Profile  # noqa: E402
from bench_device import BenchError  # noqa: E402

KEY = "ab" * 32
MAC = "2C:CF:67:A1:B2:C3"


def profile(name="Customer X"):
    return Profile(name=name, community="rfit", sys_contact="ops@example.com", sys_location="Rack 4",
                   trap="dhcp", update_url="http://10.132.0.135:8074", update_key=KEY, revision="3")


def board(mac=MAC, hostname="RF-Power-A1B2C3", serial="E6614103E7A1B2C3"):
    return dict(mac=mac, hostname=hostname, serial=serial, revision="rev 3", password="k7mq2xr9tp")


def event(action="new", result="ok", profile_id=None, mac=MAC, time="2026-12-19T10:00:00", fw="3.9.0"):
    return dict(time=time, mac=mac, action=action, firmware_before="", firmware_after=fw,
                profile_id=profile_id, result=result, error="", labels={})


class ThreadTests(unittest.TestCase):
    """The window opens the database on the main thread and runs boards on a worker thread."""

    def test_database_opened_on_one_thread_is_written_from_another(self):
        import threading
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Database(os.path.join(tmp.name, "bench.sqlite3"))
        self.addCleanup(db.close)
        errors = []

        def work():
            try:
                db.check_writable()
                db.record(event(), board())
            except Exception as e:  # noqa: BLE001 - the test reports it
                errors.append(e)
        t = threading.Thread(target=work)
        t.start()
        t.join(10)
        self.assertEqual([], errors)
        self.assertEqual("ok", db.history(MAC)[0]["result"])


class SearchWildcardTests(unittest.TestCase):
    def test_search_treats_percent_and_underscore_as_text(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Database(os.path.join(tmp.name, "bench.sqlite3"))
        self.addCleanup(db.close)
        db.record(event(), board())
        self.assertEqual(1, len(db.search("A1B2")))
        self.assertEqual([], db.search("%"))
        self.assertEqual([], db.search("RF_Power"))


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "bench.sqlite3")
        self.db = Database(self.path)

    def tearDown(self):
        self.db.close()
        os.chmod(self.path, stat.S_IWRITE | stat.S_IREAD)
        self.tmp.cleanup()

    def test_new_database_has_schema_version_1(self):
        self.assertEqual("1", self.db.get_meta("schema_version"))

    def test_newer_schema_refused(self):
        self.db.set_meta("schema_version", "2")
        self.db.close()
        with self.assertRaisesRegex(BenchError, "newer"):
            Database(self.path)
        self.db = Database.__new__(Database)
        self.db.conn = sqlite3.connect(":memory:")
        self.db._lock = __import__("threading").RLock()

    def test_profile_round_trip_keeps_key(self):
        pid = self.db.add_profile(profile())
        p = self.db.profile(pid)
        self.assertEqual(("Customer X", "rfit", KEY, "3", None), (p.name, p.community, p.update_key, p.revision,
                                                                   p.release))
        self.assertEqual(pid, p.id)

    def test_duplicate_active_name_refused(self):
        self.db.add_profile(profile())
        with self.assertRaisesRegex(BenchError, "name"):
            self.db.add_profile(profile())

    def test_unused_profile_can_be_edited(self):
        pid = self.db.add_profile(profile())
        p = self.db.profile(pid)
        p.community = "other"
        self.db.update_profile(p)
        self.assertEqual("other", self.db.profile(pid).community)

    def test_used_profile_cannot_be_edited(self):
        pid = self.db.add_profile(profile())
        self.db.record(event(profile_id=pid), board())
        self.assertTrue(self.db.profile_used(pid))
        p = self.db.profile(pid)
        p.community = "other"
        with self.assertRaisesRegex(BenchError, "copy"):
            self.db.update_profile(p)

    def test_failed_use_does_not_count_as_used(self):
        pid = self.db.add_profile(profile())
        self.db.record(event(profile_id=pid, result="failed"), None)
        self.assertFalse(self.db.profile_used(pid))

    def test_copy_profile_keeps_key_and_new_name(self):
        pid = self.db.add_profile(profile())
        cid = self.db.copy_profile(pid, "Customer X v2")
        c = self.db.profile(cid)
        self.assertEqual(("Customer X v2", KEY), (c.name, c.update_key))
        self.assertNotEqual(pid, cid)

    def test_retired_profile_not_listed(self):
        pid = self.db.add_profile(profile())
        self.db.add_profile(profile("Other"))
        self.db.retire_profile(pid)
        self.assertEqual(["Other"], [p.name for p in self.db.profiles()])
        self.assertEqual(2, len(self.db.profiles(active_only=False)))
        self.db.add_profile(profile())  # a retired name can be used again

    def test_record_upserts_board_and_appends_event(self):
        self.db.record(event(time="2026-12-19T10:00:00"), board())
        self.db.record(event(action="update", time="2026-12-20T10:00:00", fw="3.9.1"),
                       board(hostname="Renamed"))
        b = self.db.board(MAC)
        self.assertEqual(("Renamed", "2026-12-19T10:00:00", "2026-12-20T10:00:00"),
                         (b["hostname"], b["first_seen"], b["last_seen"]))
        self.assertEqual(["update", "new"], [e["action"] for e in self.db.history(MAC)])

    def test_failed_event_without_board(self):
        self.db.record(event(result="failed", mac=""), None)
        self.assertIsNone(self.db.board(MAC))
        self.assertEqual(1, self.db.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])

    def test_search_by_mac_serial_hostname(self):
        pid = self.db.add_profile(profile())
        self.db.record(event(profile_id=pid), board())
        self.db.record(event(mac="2C:CF:67:00:00:01"), board(mac="2C:CF:67:00:00:01", hostname="RF-Power-000001",
                                                            serial="E661000000000001"))
        self.assertEqual([MAC], [r["mac"] for r in self.db.search("a1b2")])
        self.assertEqual(["2C:CF:67:00:00:01"], [r["mac"] for r in self.db.search("E661000000000001")])
        self.assertEqual(2, len(self.db.search("")))
        row = self.db.search("A1B2C3")[0]
        self.assertEqual(("3.9.0", "Customer X"), (row["firmware"], row["profile"]))

    def test_import_devices_csv_skips_known_macs(self):
        self.db.record(event(), board())
        path = os.path.join(self.tmp.name, "devices.csv")
        bench_log.append(path, dict(time="2026-11-07T09:00:00", hostname="RF-Power-A1B2C3", mac=MAC,
                                    serial="E6614103E7A1B2C3", firmware="3.5.0", revision="rev 2", update="",
                                    password="k7mq2xr9tp", label="x.png"))
        bench_log.append(path, dict(time="2026-11-08T09:00:00", hostname="RF-Power-000002",
                                    mac="2C:CF:67:00:00:02", serial="E661000000000002", firmware="3.5.0",
                                    revision="", update="", password="abcdefghjk", label="y.png"))
        self.assertEqual(1, self.db.import_devices_csv(path))
        b = self.db.board("2C:CF:67:00:00:02")
        self.assertEqual(("abcdefghjk", "rev 2"), (b["password"], b["revision"]))
        self.assertEqual("import", self.db.history("2C:CF:67:00:00:02")[0]["action"])

    def test_admin_password_check(self):
        self.assertFalse(self.db.has_admin_password())
        self.db.set_admin_password("correct horse")
        self.assertTrue(self.db.has_admin_password())
        self.assertTrue(self.db.check_admin_password("correct horse"))
        self.assertNotIn("correct horse", self.db.get_meta("admin_hash"))

    def test_wrong_admin_password_refused(self):
        self.db.set_admin_password("correct horse")
        self.assertFalse(self.db.check_admin_password("wrong"))
        self.assertFalse(self.db.check_admin_password(""))

    def test_backup_copy_opens(self):
        self.db.add_profile(profile())
        dest = os.path.join(self.tmp.name, "backup.sqlite3")
        self.db.backup(dest)
        copy = Database(dest)
        self.assertEqual(["Customer X"], [p.name for p in copy.profiles()])
        copy.close()

    def test_check_writable_read_only_file_refused(self):
        self.db.close()
        os.chmod(self.path, stat.S_IREAD)
        self.db = Database(self.path)
        with self.assertRaisesRegex(BenchError, "database"):
            self.db.check_writable()

    def test_releases_recorded(self):
        self.db.add_release("3.9.0", "/r/x.uf2", "aa" * 32, "0123456789abcdef", "2026-12-19T10:00:00")
        self.assertEqual(["3.9.0"], [r["version"] for r in self.db.releases()])


if __name__ == "__main__":
    unittest.main()
