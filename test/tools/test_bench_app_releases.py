"""Tests for tools/bench_app/releases.py: importing, choosing and checking release files.
Releases are really signed with the development key (keys/dev), so dev=True is used."""

import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bench_app import releases  # noqa: E402
from bench_app.db import Database  # noqa: E402
from bench_device import BenchError  # noqa: E402
from test_bench_device import dev_signed_blob, write_release  # noqa: E402


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"RF_POWER_BENCH_DATA": os.path.join(self.tmp.name, "data")})
        self.env.start()
        self.db = Database(os.path.join(self.tmp.name, "bench.sqlite3"))
        self.src = os.path.join(self.tmp.name, "src")
        os.makedirs(self.src)

    def tearDown(self):
        self.db.close()
        self.env.stop()
        self.tmp.cleanup()

    def release(self, version="3.9.0", name=None):
        return write_release(self.src, name=name or "rf-power-monitor-%s-usb.uf2" % version,
                             blob=dev_signed_blob(self.src, version))

    def test_import_copies_and_records_hash(self):
        info = releases.import_release(self.db, self.release(), dev=True)
        self.assertEqual("3.9.0", info["version"])
        self.assertTrue(os.path.exists(info["file"]))
        self.assertTrue(info["file"].startswith(os.path.join(self.tmp.name, "data", "releases")))
        self.assertEqual(64, len(self.db.releases()[0]["sha256"]))

    def test_import_refuses_dev_key_unless_dev(self):
        with self.assertRaisesRegex(BenchError, "development"):
            releases.import_release(self.db, self.release(), dev=False)
        self.assertEqual([], self.db.releases())

    def test_import_refuses_below_3_9_0(self):
        with self.assertRaisesRegex(BenchError, "3.9.0"):
            releases.import_release(self.db, self.release("3.8.0"), dev=True)

    def test_import_refuses_firmware_uf2_name(self):
        with self.assertRaisesRegex(BenchError, "firmware.uf2"):
            releases.import_release(self.db, self.release(name="firmware.uf2"), dev=True)

    def test_newest_chosen_without_pin(self):
        for v in ("3.9.0", "3.10.0", "3.9.2"):
            releases.import_release(self.db, self.release(v), dev=True)
        self.assertEqual("3.10.0", releases.choose_release(self.db, None, dev=True).version)

    def test_pinned_chosen(self):
        for v in ("3.9.0", "3.10.0"):
            releases.import_release(self.db, self.release(v), dev=True)
        self.assertEqual("3.9.0", releases.choose_release(self.db, "3.9.0", dev=True).version)

    def test_pinned_not_imported_refused(self):
        releases.import_release(self.db, self.release(), dev=True)
        with self.assertRaisesRegex(BenchError, "3.9.5"):
            releases.choose_release(self.db, "3.9.5", dev=True)

    def test_no_release_refused(self):
        with self.assertRaisesRegex(BenchError, "Import"):
            releases.choose_release(self.db, None, dev=True)

    def test_release_changed_after_import_refused(self):
        info = releases.import_release(self.db, self.release(), dev=True)
        with open(info["file"], "r+b") as f:
            f.seek(600)
            f.write(b"\x00\x01")
        with self.assertRaisesRegex(BenchError, "import the release again"):
            releases.choose_release(self.db, None, dev=True)

    def test_release_missing_refused(self):
        info = releases.import_release(self.db, self.release(), dev=True)
        os.remove(info["file"])
        with self.assertRaisesRegex(BenchError, "import the release again"):
            releases.choose_release(self.db, None, dev=True)

    def test_downgrade_refused_by_default(self):
        with self.assertRaisesRegex(BenchError, "older"):
            releases.firmware_action("3.10.0", "3.9.0", allow_downgrade=False)
        self.assertEqual("update", releases.firmware_action("3.10.0", "3.9.0", allow_downgrade=True))

    def test_same_version_skips(self):
        self.assertEqual("skip", releases.firmware_action("3.9.0", "3.9.0", allow_downgrade=False))

    def test_newer_release_updates(self):
        self.assertEqual("update", releases.firmware_action("3.8.0", "3.9.0", allow_downgrade=False))

    def test_version_tuple_orders_numerically(self):
        self.assertLess(releases.version_tuple("3.9.0"), releases.version_tuple("3.10.0"))
        with self.assertRaises(BenchError):
            releases.version_tuple("3.9")


if __name__ == "__main__":
    unittest.main()
