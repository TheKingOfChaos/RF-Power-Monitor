"""Set up a new board at the bench: flash the first firmware, read the device,
lock its default web password, make its 40 x 40 mm label and log it.

    python tools/bench_provision.py [--uf2 FILE] [--dev] [--revision 3] [--out bench]
    python tools/bench_provision.py --no-flash [--port COMx] [--dev] [--revision ...] [--out bench]
    python tools/bench_provision.py --reprint <hostname|MAC|serial> [--out bench]

Flash (default): the newest release/rf-power-monitor-<version>-usb.uf2 (or
--uf2), which must be signed with the field key (--dev allows the development
key, for testing this tool). Hold BOOTSEL while plugging in the board; the
script writes the file with picotool (PlatformIO's, or one on PATH; it needs
the WinUSB driver, docs/TESTING.md), reads it back, starts the board and waits
for its serial port. Not the RPI-RP2 drive: a copy there can end early without
an error. --no-flash does the same on a board that already runs the firmware.
--reprint makes the label again from bench/devices.csv without a device.

The board revision (--revision 1.1, 2 or 3; "rev 3" works too) is stored on the
board (hidden command hwrev, firmware 3.8.0 and later), which reports it over
SNMP, and goes on the label. Without --revision a revision already stored on the
board is kept, and a board whose GP29 shows the Pico's VSYS divider is rev 1.1;
a board that can only be rev 2 or rev 3 is refused until --revision says which.

With secret/bench.ini (or --settings) the board also gets the update site:

    [update]
    url = http://10.132.0.45:8074
    key = <the site's 64 hex character shared key>

set in menu option 10 and kept as its bench default (hidden command
updatedefault), which a factory reset restores. The key is never printed.

Output in --out (default bench/, gitignored): <hostname>.png to print from
the NIIMBOT app (40 x 40 mm label, white ribbon), <hostname>-preview.png, and
devices.csv, which holds the default web passwords.
"""

import argparse
import configparser
import datetime
import glob
import os
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_device  # noqa: E402
import bench_label  # noqa: E402
import bench_log  # noqa: E402
from bench_device import BenchError  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RELEASE_DIR = os.path.join(ROOT, "release")
DEFAULT_OUT = os.path.join(ROOT, "bench")
DEFAULT_SETTINGS = os.path.join(ROOT, "secret", "bench.ini")
LEGACY_REVISION = "rev 2"  # label text for firmware before 3.8.0 and log rows without a revision
PICOTOOL_PACKAGE = os.path.join(os.path.expanduser("~"), ".platformio", "packages",
                                "tool-picotool-rp2040-earlephilhower")
PICOTOOL_INFO_TIMEOUT_S = 20
PICOTOOL_LOAD_TIMEOUT_S = 300
BOOTSEL_TIMEOUT_S = 120
PORT_TIMEOUT_S = 60
POLL_S = 0.5
PASSWORD_RE = re.compile(r"^[a-km-np-z2-9]{10}$")  # lib/web_ui default_password.h alphabet
HOSTNAME_RE = re.compile(r"^[A-Za-z0-9-]{1,32}$")   # what the firmware makes (netconfig); also the file name


def find_picotool(package_dir=PICOTOOL_PACKAGE, which=shutil.which):
    """picotool from PlatformIO's package (what `pio run -t upload` uses), the bench program's bundle,
    else from PATH; None if none."""
    dirs = [package_dir]
    if getattr(sys, "frozen", False) and getattr(sys, "_MEIPASS", None):
        dirs.append(os.path.join(sys._MEIPASS, "picotool"))
    for d in dirs:
        for name in ("picotool.exe", "picotool"):
            path = os.path.join(d, name)
            if os.path.isfile(path):
                return path
    return which("picotool")


def _picotool_message(output):
    """picotool's last lines without its progress bars, for an error message."""
    lines = [ln.strip() for ln in re.split(r"[\r\n]+", output or "")]
    lines = [ln for ln in lines if ln and not re.match(r"^(Loading into Flash|Verifying Flash|Erasing):", ln)]
    return " / ".join(lines[-4:]) or "no output"


class RealIO:
    """The hardware steps on this PC (tests replace them, or run and clock for RealIO's own tests)."""

    def __init__(self, run=subprocess.run, clock=time.monotonic, sleep=time.sleep, picotool_finder=find_picotool):
        self._run = run
        self._clock = clock
        self._sleep = sleep
        self._finder = picotool_finder
        self._picotool = None

    def check_flash_tool(self):
        """BenchError unless picotool is there (asked before the board is plugged in)."""
        self._picotool = self._finder()
        if self._picotool is None:
            raise BenchError("picotool not found: build the firmware once (pio run -e pico installs PlatformIO's "
                             "tool-picotool-rp2040-earlephilhower) or put picotool on PATH")

    def _picotool_run(self, args, timeout):
        if self._picotool is None:
            self.check_flash_tool()
        return self._run([self._picotool] + args, capture_output=True, text=True, timeout=timeout)

    def wait_bootsel(self, timeout):
        """Return once picotool sees a board in BOOTSEL, within timeout seconds."""
        deadline = self._clock() + timeout
        last = None
        while True:
            last = self._picotool_run(["info"], PICOTOOL_INFO_TIMEOUT_S)
            if last.returncode == 0:
                return
            if self._clock() >= deadline:
                break
            self._sleep(POLL_S)
        raise BenchError("no board in BOOTSEL within %d s: hold BOOTSEL while plugging in the board. picotool "
                         "needs the WinUSB driver on the boot interface (docs/TESTING.md). picotool: %s"
                         % (timeout, _picotool_message(last.stdout + last.stderr)))

    def load(self, uf2):
        """Write the UF2 with picotool, read it back (-v), then start the board.

        Not the RPI-RP2 drive: a copy there can end early without an error
        (Windows caches the writes), leaving a board with the boot program and no
        firmware (3 short, 1 long blinks). picotool reports every failed write.
        """
        r = self._picotool_run(["load", "-v", uf2], PICOTOOL_LOAD_TIMEOUT_S)
        out = r.stdout + r.stderr
        if r.returncode != 0 or "ERROR" in out:
            raise BenchError("picotool could not write the firmware (try again; if it fails again, check the "
                             "board's flash and 3.3 V): %s" % _picotool_message(out))
        r = self._picotool_run(["reboot"], PICOTOOL_INFO_TIMEOUT_S)
        if r.returncode != 0:
            raise BenchError("the firmware is written and verified, but picotool could not start the board: "
                             "unplug it and plug it in again, then run with --no-flash. picotool: %s"
                             % _picotool_message(r.stdout + r.stderr))

    def reboot_to_bootsel(self, port):
        """Restart a running board into BOOTSEL (the 1200 baud touch)."""
        bench_device.reboot_to_bootsel(port)

    def pico_ports(self):
        """Serial ports of connected RP2040 boards."""
        return bench_device.pico_ports()

    def open_serial(self, port):
        """The board's menu on port, opened."""
        ser = bench_device.BenchSerial(port)
        ser.open()
        return ser

    def now(self):
        """Local time."""
        return datetime.datetime.now()

    def sleep(self, seconds):
        """Wait."""
        time.sleep(seconds)


def _version_key(path):
    m = re.search(r"rf-power-monitor-(\d+)\.(\d+)\.(\d+)-usb\.uf2$", os.path.basename(path))
    return tuple(int(x) for x in m.groups()) if m else None


def newest_release(folder):
    """The release -usb.uf2 in folder with the highest version number, or None."""
    files = [p for p in glob.glob(os.path.join(folder, "rf-power-monitor-*-usb.uf2")) if _version_key(p)]
    return max(files, key=_version_key) if files else None


def expected_hostname(mac):
    """The automatic hostname for a MAC: RF-Power-<last 6 hex digits>."""
    return "RF-Power-" + mac.replace(":", "").upper()[-6:]


def load_settings(path):
    """The [update] url and key from the bench settings file, or None when the file does not exist.

    BenchError for a file without [update], or values the device would refuse;
    messages never hold the key.
    """
    if not os.path.exists(path):
        return None
    parser = configparser.ConfigParser()
    try:
        parser.read(path, encoding="utf-8")
    except configparser.Error:
        raise BenchError("%s is not a settings file ([update] with url and key)" % path)
    if not parser.has_section("update"):
        raise BenchError("%s has no [update] section with url and key" % path)
    url = parser.get("update", "url", fallback="").strip()
    key = parser.get("update", "key", fallback="").strip()
    if len(url) > bench_device.UPDATE_URL_MAX or not bench_device.UPDATE_URL_RE.match(url):
        raise BenchError("%s: [update] url is not http://host[:port][/path]" % path)
    if not bench_device.UPDATE_KEY_RE.match(key):
        raise BenchError("%s: [update] key is not 64 hex characters" % path)
    return {"url": url, "key": key.lower()}


def _check_log_writable(path):
    """BenchError unless the log can be appended to (e.g. not open in Excel), before the board is touched."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8"):
            pass
    except OSError as e:
        raise BenchError("cannot write %s (open in another program?): %s" % (path, e))


def _wait_new_port(io, before):
    """The Pico port that appears after the flash; BenchError if none or several appear."""
    for _ in range(int(PORT_TIMEOUT_S / POLL_S)):
        new = sorted(set(io.pico_ports()) - set(before))
        if len(new) > 1:
            raise BenchError("several boards appeared after the flash (%s): connect one board at a time"
                             % ", ".join(new))
        if new:
            return new[0]
        io.sleep(POLL_S)
    raise BenchError("the board's serial port did not appear within %d s after the flash; if its LED blinks "
                     "3 short, 1 long, its boot program found no firmware" % PORT_TIMEOUT_S)


def _single_port(io, port):
    """--port, or the one connected board's port."""
    if port:
        return port
    ports = io.pico_ports()
    if not ports:
        raise BenchError("no board found on USB: connect it, or give --port")
    if len(ports) > 1:
        raise BenchError("several boards connected (%s): use --port" % ", ".join(ports))
    return ports[0]


def _check(info, fw, dev, flashed):
    """Refuse device data that must not go on a label; return notes about the rest (for the person at the bench)."""
    notes = []
    bench_device.check_key(info["fwkey"], dev, "the device firmware")
    if not HOSTNAME_RE.match(info["hostname"]):
        raise BenchError("hostname %r cannot be used (1-32 letters, digits and '-'; it is also the label's file "
                         "name)" % info["hostname"])
    if fw is not None and info["firmware"] != fw.version:
        raise BenchError("the device runs %s, but %s was flashed" % (info["firmware"], fw.version))
    if not PASSWORD_RE.match(info["password"]):
        raise BenchError("the device reports no valid default web password")
    expected = expected_hostname(info["mac"])
    if info["hostname"] != expected:
        if flashed:
            raise BenchError("hostname %s does not match the MAC (expected %s)" % (info["hostname"], expected))
        notes.append("Note: hostname %s was set by hand (automatic name: %s); it goes on the label" %
                     (info["hostname"], expected))
    if info["lost"] == "1":
        notes.append("Warning: the device lost its locked default password and made a new one; "
                     "the new label has the new password, replace the old label")
    return notes


def _board_revision(ser, info, wanted, flashed):
    """Store the board revision on the device; return the label text ("rev 3") and notes.

    wanted: the --revision code, or None. Firmware before 3.8.0 cannot store it:
    the label then says wanted, or LEGACY_REVISION.
    """
    if not bench_device.has_hw_revision(info):
        note = "Note: firmware %s cannot store the board revision (3.8.0 and later can)" % info["firmware"]
        return ("rev " + wanted if wanted else LEGACY_REVISION), [note]
    stored = info["hwrevsource"] == "stored"
    code = wanted
    if code is None:
        if stored:
            code = info["hwrev"]
        elif info["hwrev"] == "1.1":
            code = "1.1"  # GP29 shows the Pico's VSYS divider
        else:
            raise BenchError("this board is rev 2 or rev 3 (GP29 cannot tell them apart): run again with %s"
                             "--revision 2 or --revision 3" % ("--no-flash " if flashed else ""))
    if stored and info["hwrev"] == code:
        return "rev " + code, []
    notes = []
    if stored:
        notes.append("Note: the board said rev %s; it is now rev %s" % (info["hwrev"], code))
    bench_device.set_hw_revision(ser, code)
    return "rev " + code, notes


def _label_and_log(info, revision, update_url, out, io):
    """Save the label and append the log row (update_url: the update server set, or ""); return the label paths."""
    now = io.now()
    data = bench_label.LabelData(hostname=info["hostname"], mac=info["mac"].upper(), serial=info["serial"],
                                 firmware=info["firmware"], password=info["password"], revision=revision,
                                 date=now.date().isoformat())
    ink, preview = bench_label.save_label(data, out)
    bench_log.append(os.path.join(out, "devices.csv"),
                     dict(time=now.isoformat(timespec="seconds"), hostname=data.hostname, mac=data.mac,
                          serial=data.serial, firmware=data.firmware, revision=revision, update=update_url,
                          password=data.password, label=ink))
    return ink, preview


def _device_run(args, io):
    """Flash (unless --no-flash), read, check, lock, set the update server, label, log."""
    settings = load_settings(args.settings)  # refused here, before the board is touched
    wanted = bench_device.revision_code(args.revision) if args.revision else None  # so is a bad --revision
    _check_log_writable(os.path.join(args.out, "devices.csv"))
    fw = None
    if not args.no_flash:
        path = args.uf2 or newest_release(RELEASE_DIR)
        if path is None:
            raise BenchError("no release -usb.uf2 in release/: run tools/fw_release.py --field")
        fw = bench_device.read_release_uf2(path)
        bench_device.check_signed_for(fw, args.dev)
        print("Firmware %s (%s)" % (fw.version, os.path.basename(fw.path)))
        io.check_flash_tool()
        print("Hold BOOTSEL and plug in the board...")
        io.wait_bootsel(BOOTSEL_TIMEOUT_S)
        before = io.pico_ports()
        print("Writing and verifying with picotool")
        io.load(fw.path)
        port = _wait_new_port(io, before)
    else:
        port = _single_port(io, args.port)
    print("Reading the device on %s" % port)
    ser = io.open_serial(port)
    try:
        ser.wait_for_menu()
        info = bench_device.read_info(ser)
        for note in _check(info, fw, args.dev, flashed=fw is not None):
            print(note)
        revision, notes = _board_revision(ser, info, wanted, flashed=fw is not None)
        for note in notes:
            print(note)
        bench_device.lock(ser)
        if settings:
            bench_device.set_update_default(ser, settings["url"], settings["key"])
    finally:
        ser.close()
    update_url = settings["url"] if settings else ""
    ink, preview = _label_and_log(info, revision, update_url, args.out, io)
    print("%s  MAC %s  firmware %s  %s  password locked" % (info["hostname"], info["mac"], info["firmware"],
                                                              revision))
    if settings:
        print("Update server: %s with the site's key (a factory reset keeps it)" % update_url)
    else:
        print("Update server not set: no %s" % args.settings)
    print("Label:   %s" % ink)
    print("Preview: %s" % preview)
    print("Print the label from the NIIMBOT app (40 x 40 mm, white ribbon on black labels)")


def _reprint(args):
    """Make the label again from the newest log row for the device."""
    row = bench_log.latest(os.path.join(args.out, "devices.csv"), args.reprint)
    if row is None:
        raise BenchError("%s is not in %s" % (args.reprint, os.path.join(args.out, "devices.csv")))
    data = bench_label.LabelData(hostname=row["hostname"], mac=row["mac"], serial=row["serial"],
                                 firmware=row["firmware"], password=row["password"],
                                 revision=row["revision"] or LEGACY_REVISION, date=row["time"][:10])
    ink, preview = bench_label.save_label(data, args.out)
    print("Label:   %s" % ink)
    print("Preview: %s" % preview)


def main(argv=None, *, io=None) -> int:
    """Command line entry; returns the exit code (0 done, 1 refused or failed)."""
    p = argparse.ArgumentParser(description="Set up a new board at the bench and make its label.")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--no-flash", action="store_true", help="board already runs the firmware")
    mode.add_argument("--reprint", metavar="DEVICE", help="label again from the log (hostname, MAC or serial)")
    p.add_argument("--uf2", help="release -usb.uf2 to flash (default: newest in release/)")
    p.add_argument("--dev", action="store_true", help="accept the development key (testing this tool)")
    p.add_argument("--port", help="serial port with --no-flash, when several boards are connected")
    p.add_argument("--revision", help="board revision 1.1, 2 or 3, stored on the board and on the label "
                                      "(default: the board's stored revision; rev 1.1 from GP29)")
    p.add_argument("--out", default=DEFAULT_OUT, help="folder for labels and devices.csv (default bench/)")
    p.add_argument("--settings", default=DEFAULT_SETTINGS,
                   help="update site URL and key for the board (default secret/bench.ini; skipped if absent)")
    args = p.parse_args(argv)
    try:
        if args.reprint:
            _reprint(args)
        else:
            _device_run(args, io or RealIO())
    except BenchError as e:
        print("Refused: %s" % e, file=sys.stderr)
        return 1
    except (OSError, subprocess.TimeoutExpired) as e:  # picotool, port or file problem: a message, not a traceback
        print("Failed: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
