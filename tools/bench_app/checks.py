"""First-start checks of the bench PC: what the program needs to flash and talk to a board,
each with a fix in plain words when it is missing.

Windows: picotool (bundled), the WinUSB driver on the BOOTSEL interface (Zadig, once per PC).
Linux: picotool from the system (sudo apt install picotool), a udev rule for USB ID 2e8a and
the serial port's group (dialout, or uucp on Fedora and Arch).
"""

import glob
import os
import sys
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fwtool  # noqa: E402
from bench_device import BenchError  # noqa: E402
from bench_app import paths  # noqa: E402

UDEV_RULE = 'SUBSYSTEM=="usb", ATTRS{idVendor}=="2e8a", MODE="0666"'
UDEV_FILE = "/etc/udev/rules.d/99-rf-power-bench.rules"


@dataclass
class Check:
    """One check: its name, whether it passed and, when not, how to fix it."""
    name: str
    ok: bool
    fix: str = ""


def _user_groups():
    try:
        import grp  # Linux only
        return [grp.getgrgid(g).gr_name for g in os.getgroups()]
    except (ImportError, AttributeError, KeyError):
        return []


def _serial_group():
    """The group that may open the board's serial port: the group of a serial device that is there,
    else dialout (Debian, Ubuntu) or uucp (Fedora, Arch), whichever this system has."""
    try:
        import grp  # Linux only
    except ImportError:
        return "dialout"
    for dev in glob.glob("/dev/ttyACM*") + glob.glob("/dev/ttyUSB*"):
        try:
            return grp.getgrgid(os.stat(dev).st_gid).gr_name
        except (OSError, KeyError):
            continue
    for name in ("dialout", "uucp"):
        try:
            grp.getgrnam(name)
            return name
        except KeyError:
            continue
    return "dialout"


def _udev_has_pico():
    for path in glob.glob("/etc/udev/rules.d/*") + glob.glob("/lib/udev/rules.d/*"):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                if "2e8a" in f.read().lower():
                    return True
        except OSError:
            continue
    return False


def _fwsign_ok():
    try:
        return os.path.isfile(fwtool.fwsign_path())
    except Exception:  # building it needs a compiler, which a bench PC has not
        return False


def _data_writable():
    try:
        probe = os.path.join(paths.data_dir(), ".write_check")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


def run_checks(io, platform=None, user_groups=_user_groups, udev_has_pico=_udev_has_pico, fwsign_ok=_fwsign_ok,
               data_writable=_data_writable, serial_group=_serial_group) -> list:
    """The checks for this PC, in the order the program shows them."""
    platform = platform or sys.platform
    linux = platform != "win32"
    results = []
    try:
        io.check_flash_tool()
        results.append(Check("picotool", True))
    except BenchError:
        fix = ("Install it: sudo apt install picotool" if linux else
               "picotool comes with the program: download the program again, the file is damaged")
        results.append(Check("picotool", False, fix))
    if linux:
        ok = udev_has_pico()
        results.append(Check("USB access to BOOTSEL", ok, "" if ok else
                             "Let the program reach a board in BOOTSEL: run\n"
                             "  echo '%s' | sudo tee %s\n"
                             "  sudo udevadm control --reload-rules\n"
                             "then unplug and plug in the board." % (UDEV_RULE, UDEV_FILE)))
        group = serial_group()
        ok = group in user_groups()
        results.append(Check("serial port access", ok, "" if ok else
                             "Let the program open the board's serial port: run\n"
                             "  sudo usermod -aG %s $USER\n" % group +
                             "then log out and in again."))
    else:
        results.append(Check("USB access to BOOTSEL", True,
                             "If a board in BOOTSEL is not found: install the WinUSB driver once with Zadig "
                             "(zadig.akeo.ie): hold BOOTSEL, plug in the board, Options > List All Devices, "
                             "pick RP2 Boot (Interface 1), WinUSB, Install Driver, replug."))
    ok = fwsign_ok()
    results.append(Check("signature check", ok, "" if ok else
                         "The signature checker is missing: download the program again"))
    ok = data_writable()
    results.append(Check("data folder", ok, "" if ok else
                         "Cannot write %s: check the folder's permissions" % paths.data_dir()))
    return results
