"""Hardware-in-the-loop test of the bench program (tools/bench_app) on the real board.

Opt-in: RFPOWER_BENCH_APP_TEST=1. Needs firmware 3.9.0 or later on the board and, when the
board has an update server key, RFPOWER_UPDATE_KEY (the key is never shown by the device):
the test profile keeps the board's own update server, so only the SNMP settings change, and
they are put back afterwards (with the SNMP default and the password lock as they were). It
skips when the run would change what it cannot put back (update server from DHCP, an update
server default other than the update server, an SNMP default other than the settings in use).

    pip install -r tools/requirements-bench.txt
    set RFPOWER_BENCH_APP_TEST=1
    python -m unittest discover -s test/hil -p "test_bench_app.py" -v

(the bench program's Python, with tools/requirements-bench.txt, not PlatformIO's)

test_update_board_applies_profile_and_fingerprints_match runs "Update connected board" with
the profile only (no flash). test_1200_baud_touch_reaches_bootsel restarts the board into
BOOTSEL from software, checks picotool sees it, and starts the firmware again.
"""

import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import bench_device  # noqa: E402
import bench_provision  # noqa: E402
from device import PORT, Device  # noqa: E402

ENABLED = os.environ.get("RFPOWER_BENCH_APP_TEST") == "1"


@unittest.skipUnless(ENABLED, "set RFPOWER_BENCH_APP_TEST=1 to run the bench program on the board")
class BenchAppTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        os.environ["RF_POWER_BENCH_DATA"] = self.tmp.name
        self.addCleanup(os.environ.pop, "RF_POWER_BENCH_DATA", None)

    def device(self):
        dev = Device()
        dev.open()
        dev.wait_for_menu()
        dev.wait_connected()  # after a restart: network log lines would break the menu's prompts
        return dev

    def test_update_board_applies_profile_and_fingerprints_match(self):
        from bench_app.db import Database
        from bench_app.ops import Bench
        from bench_app.profiles import Profile, snmp_fingerprint_of

        dev = self.device()
        info, st = dev.bench_info(), dev.status()
        if "snmpdefault" not in info:
            dev.close()
            self.skipTest("firmware older than 3.9.0")
        url, key_set = dev.update_server_setting()
        key = os.environ.get("RFPOWER_UPDATE_KEY", "")
        if key_set and not key:
            dev.close()
            self.skipTest("the board has an update server key: set RFPOWER_UPDATE_KEY so the test can keep it")
        keep_url = url if url not in ("none", "dhcp") else ""
        # What the run changes and restore() cannot put back exactly: skip rather than leave it changed
        if url == "dhcp":
            dev.close()
            self.skipTest("the update server comes from DHCP option 225: the profile would fix it")
        if info["updatedefault"] != (keep_url or "none"):
            dev.close()
            self.skipTest("the update server default differs from the update server: the run would replace it")
        if info["snmpdefault"] not in ("none", info["snmpfp"]):
            dev.close()
            self.skipTest("the SNMP default differs from the SNMP settings in use: it could not be restored")
        orig = (st["community"], st["sysName"], st["sysContact"], st["sysLocation"],
                "dhcp" if (st.get("trapSource") or "").startswith("DHCP") else st["trapTarget"], st["trapVersion"])
        had_default = info["snmpdefault"] != "none"
        was_locked = info["locked"] == "1"
        dev_signed = info["fwkey"] == bench_device.dev_key_id()  # the test board runs a development build
        dev.close()

        def restore():
            d = self.device()
            d.set_snmp(*orig)
            d.send("snmpdefault" if had_default else "snmpdefault clear", r"SNMP default \w+.*\r?\n")
            if not was_locked:  # the run locks the default password
                d.lock_web_default_password(False)
            d.close()
        self.addCleanup(restore)

        db = Database(os.path.join(self.tmp.name, "bench.sqlite3"))
        self.addCleanup(db.close)
        profile = Profile(name="HIL", community="bench-test", sys_contact="hil test", sys_location=orig[3],
                          trap="dhcp", trap_version="2c", update_url=keep_url, update_key=key if keep_url else "")
        pid = db.add_profile(profile)
        steps = []
        bench = Bench(db, labels_dir=os.path.join(self.tmp.name, "labels"), dev=dev_signed,
                      progress=lambda k, t: steps.append((k, t)))
        self.addCleanup(bench.close)
        r = bench.update_board(firmware=False, profile_id=pid, revision=None,
                               choose_port=lambda ports: PORT, confirm=lambda q: False)
        for kind in ("png", "svg", "pdf"):
            self.assertTrue(os.path.exists(r.labels[kind]), kind)
        ev = db.history(r.mac)[0]
        self.assertEqual(("update", "ok"), (ev["action"], ev["result"]))
        if key:
            with open(os.path.join(self.tmp.name, "logs", "bench.log"), encoding="utf-8") as f:
                self.assertNotIn(key, f.read())

        dev = self.device()
        after = dev.bench_info()
        self.assertEqual(snmp_fingerprint_of(profile), after["snmpfp"])
        self.assertEqual(snmp_fingerprint_of(profile), after["snmpdefault"])
        self.assertEqual("bench-test", dev.status()["community"])
        self.assertEqual(keep_url or "none", after["updatedefault"])
        dev.close()

    def test_1200_baud_touch_reaches_bootsel(self):
        io = bench_provision.RealIO()
        io.check_flash_tool()
        port = PORT
        self.assertIn(port, io.pico_ports())
        io.reboot_to_bootsel(port)
        try:
            io.wait_bootsel(15)
        finally:
            io._picotool_run(["reboot"], bench_provision.PICOTOOL_INFO_TIMEOUT_S)  # back to the firmware
        deadline = time.time() + 30
        while port not in io.pico_ports() and time.time() < deadline:
            time.sleep(0.5)
        self.assertIn(port, io.pico_ports())
        dev = self.device()
        self.assertIn("firmware", dev.bench_info())
        dev.close()


if __name__ == "__main__":
    unittest.main()
