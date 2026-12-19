"""A fake board's serial menu for the bench tool tests (tools/bench_device.py, bench_provision.py).

Answers the commands the bench tool sends like firmware 3.5.0: benchinfo,
pwlock, menu option 10 (URL, then key) and updatedefault. Given hwrev and
hwrevsource values it answers like 3.8.0: those keys in benchinfo, and the
hidden command hwrev. With snmp=True it answers like 3.9.0: menu option 4 (the
SNMP settings), snmpdefault / snmpdefault clear, and snmpfp / snmpdefault in
benchinfo. Not a test module.
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import bench_device  # noqa: E402


class FakeBoard:
    """The device's menu. values holds the benchinfo fields; sent lists every line sent."""

    SNMP_PROMPTS = ("Community", "Hostname (sysName)", "sysContact", "sysLocation",
                    "Trap destination IP or dhcp", "Trap version (1/2c)")

    def __init__(self, lock_works=True, hwrev_works=True, snmp=False, snmp_refuse=None, **values):
        self.values = {"hostname": "RF-Power-A1B2C3", "mac": "2C:CF:67:A1:B2:C3", "serial": "E6614103E7A1B2C3",
                       "firmware": "3.5.0", "fwkey": bench_device.field_key_id(), "password": "k7mq2xr9tp",
                       "locked": "0", "lost": "0", "updatedefault": "none", "updatedefaultkey": "0"}
        self.values.update(values)
        self.lock_works = lock_works
        self.hwrev_works = hwrev_works
        self.sent = []
        self.closed = False
        self.update_url, self.update_key = "none", ""  # option 10 now
        self._menu10 = None  # None, "url" or "key" while option 10 asks
        self._new_url = ""
        self.snmp = snmp
        self.snmp_refuse = snmp_refuse  # a field index whose answer the fake refuses once
        self.snmp_settings = dict(community="public", sys_contact="", sys_location="", trap="", trap_version="2c")
        self.snmp_default = None  # the settings kept by snmpdefault
        self._menu4 = None        # index of the option 4 field being asked, or "confirm"
        self._new_snmp = None

    def wait_for_menu(self, timeout=40.0):
        pass

    def _snmp_prompt(self, i):
        cur = [self.snmp_settings["community"], self.values["hostname"], self.snmp_settings["sys_contact"],
               self.snmp_settings["sys_location"], self.snmp_settings["trap"], self.snmp_settings["trap_version"]][i]
        return "%s [%s]: " % (self.SNMP_PROMPTS[i], cur)

    def _menu4_answer(self, line):
        if self._menu4 == "confirm":
            self._menu4 = None
            if line == "y":
                self.snmp_settings = self._new_snmp
                return "y\r\nSNMP settings saved and active\r\n> "
            return "n\r\nCancelled\r\n> "
        i = self._menu4
        if self.snmp_refuse == i:
            self.snmp_refuse = None
            return line + "\r\nNot accepted\r\n" + self._snmp_prompt(i)
        keys = ("community", None, "sys_contact", "sys_location", "trap", "trap_version")
        if keys[i] and line:
            self._new_snmp[keys[i]] = "" if line == "-" else line
        if i == 5:
            self._menu4 = "confirm"
            return line + "\r\nNew SNMP settings: ...\r\nSave? (y/n): "
        self._menu4 = i + 1
        return line + "\r\n" + self._snmp_prompt(i + 1)

    def command(self, line, until, timeout=5.0):
        self.sent.append(line)
        if self._menu4 is not None:
            return self._menu4_answer(line)
        if self.snmp and line == "4":
            self._menu4 = 0
            self._new_snmp = dict(self.snmp_settings)
            return "4\r\nPress Enter to keep the value in brackets, '-' to clear it.\r\n" + self._snmp_prompt(0)
        if self.snmp and line == "snmpdefault":
            self.snmp_default = dict(self.snmp_settings)
            return "SNMP default saved (a factory reset restores it)\r\n> "
        if self.snmp and line == "snmpdefault clear":
            self.snmp_default = None
            return "SNMP default removed (a factory reset sets community public)\r\n> "
        if self._menu10 == "url":
            self._new_url = line or self.update_url
            self._menu10 = "key"
            return line + "\r\nShared key (64 hex characters from the update site), Enter keeps, clear removes [%s]: " % (
                "set" if self.update_key else "not set")
        if self._menu10 == "key":
            self._menu10 = None
            self.update_url = self._new_url
            if line == "clear":
                self.update_key = ""
            elif line:
                self.update_key = line
            return "*" * len(line) + "\r\nUpdate server settings saved\r\nUpdate server: %s (fixed), key set\r\n> " % (
                self.update_url)
        if line == "10":
            self._menu10 = "url"
            return "10\r\nUpdate server URL (http://host[:port][/path]), dhcp or none [%s]: " % self.update_url
        if line == "pwlock":
            if self.lock_works:
                self.values["locked"] = "1"
            return "Default web password locked (it is on the device label)\r\n"
        if line == "updatedefault":
            self.values["updatedefault"] = self.update_url
            self.values["updatedefaultkey"] = "1" if self.update_key else "0"
            return "Update server default saved (a factory reset restores it)\r\n"
        if line.startswith("hwrev "):
            if "hwrev" not in self.values:  # firmware before 3.8.0 prints its menu
                return "Show this menu\r\n> "
            code = line[6:]
            if code not in ("1.1", "2", "3"):
                return "hwrev: unknown revision, use 1.1 2 3 or auto\r\n"
            if self.hwrev_works:
                self.values.update(hwrev=code, hwrevsource="stored")
            return "hwrev: %s, RF-Power-Monitor rev %s (stored; GP29 3 counts)\r\n" % (code, code)
        if line == "benchinfo":
            keys = bench_device.BENCH_KEYS + tuple(k for k in bench_device.BENCH_KEYS_HWREV if k in self.values)
            lines = "".join("%s=%s\r\n" % (k, self.values[k]) for k in keys)
            if self.snmp:
                fp = lambda d: bench_device.snmp_fingerprint(**d)  # noqa: E731
                lines += "snmpfp=%s\r\nsnmpdefault=%s\r\n" % (
                    fp(self.snmp_settings), fp(self.snmp_default) if self.snmp_default else "none")
            return "BENCHINFO BEGIN\r\n" + lines + "BENCHINFO END\r\n> "
        raise AssertionError("unexpected command " + line)

    def close(self):
        self.closed = True
