"""The bench program's runs, without a GUI: a new board (BOOTSEL, flash, read, lock, revision,
profile, label, database) and a connected board (firmware and/or profile over USB). Progress
goes to a callback as (kind, text), kind "step", "done" or "note", so the GUI only shows it.

Every run after the database check ends in an event row: "ok", or "failed" with the error.
Errors, the event rows and bench.log never hold the update key or the community.
"""

import datetime
import logging
import logging.handlers
import os
import re
import sys
import threading
from dataclasses import dataclass, field
from typing import Callable, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bench_device  # noqa: E402
import bench_label  # noqa: E402
import bench_provision  # noqa: E402
from bench_device import BenchError  # noqa: E402
from bench_app import paths, releases  # noqa: E402
from bench_app.profiles import snmp_fingerprint_of  # noqa: E402

# The SNMP settings of a board fresh from the factory (community public, no traps, 2c): a profile
# replaces them without asking
FACTORY_SNMP_FP = bench_device.snmp_fingerprint("public", "", "", "", "2c")

Progress = Callable[[str, str], None]
NEW_BOARD_STEPS = ("Checking database and firmware", "Waiting for a board in BOOTSEL",
                   "Writing and verifying firmware", "Reading the board", "Locking web password",
                   "Applying profile", "Making label")
UPDATE_STEPS = ("Reading the board", "Updating firmware", "Applying profile", "Making label")
TOUCH_BOOTSEL_S = 15
UNPLUGGED = "The board was unplugged or its port closed: plug it in and use Update connected board."
FILE_ERROR = "A file could not be written or read (%s): tell the owner."
SCRUB_ANYWHERE_MIN = 4  # shorter secrets are masked as whole words only


class Stopped(BenchError):
    """The worker said no."""


@dataclass
class BoardResult:
    """What a run did to a board, for the result line and the label."""
    mac: str
    hostname: str
    serial: str
    firmware: str
    revision: str
    password: str
    profile_id: Optional[int]
    labels: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)


def _logger(path):
    log = logging.getLogger("rf_power_bench." + path)
    if not log.handlers:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        h = logging.handlers.RotatingFileHandler(path, maxBytes=1_000_000, backupCount=5, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(h)
        log.setLevel(logging.INFO)
        log.propagate = False
    return log


class Bench:
    """Runs one operation at a time on db with the hardware steps of io (bench_provision.RealIO)."""

    def __init__(self, db, io=None, labels_dir=None, progress: Progress = lambda k, t: None, dev=False,
                 log_path=None):
        self.db = db
        self.io = io or bench_provision.RealIO()
        self._labels_dir = labels_dir
        self.progress = progress
        self.dev = dev
        self.log = _logger(log_path or os.path.join(paths.logs_dir(), "bench.log"))
        self._lock = threading.Lock()
        self._secrets = ()
        self._run = None  # (action, state, profile_id) of the run going on, for interrupted()

    @property
    def labels_dir(self) -> str:
        """Where labels go: the folder given to Bench, else the admin's setting, else the default."""
        return self._labels_dir or self.db.get_meta("labels_dir") or paths.labels_dir()

    def close(self) -> None:
        """Close bench.log (the program's end, or a test's)."""
        for h in list(self.log.handlers):
            h.close()
            self.log.removeHandler(h)

    # ---- helpers ----
    def _scrub(self, text: str) -> str:
        """text without the run's secrets. A short one (a community may be 1 character) is masked
        only as a whole word, or every such letter in the text would turn into ***."""
        for s in self._secrets:
            if len(s) >= SCRUB_ANYWHERE_MIN:
                text = text.replace(s, "***")
            elif s:
                text = re.sub(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(s), "***", text)
        return text

    def interrupted(self) -> None:
        """The window is closing during a run: record it as failed for the board in progress (the
        run's thread ends with the program). Nothing when no run is going on."""
        run = self._run
        if run is None:
            return
        action, state, profile_id = run
        self.log.error("%s interrupted: the window was closed", action)
        self.db.record(self._event(action, state.get("mac", ""), "failed", state.get("fw_before", ""),
                                   profile_id=profile_id, error="the window was closed during the run"), None)

    def _say(self, kind, text):
        text = self._scrub(text)
        self.log.info("%s: %s", kind, text)
        self.progress(kind, text)

    def _step(self, text):
        self._say("step", text)

    def _done(self, text):
        self._say("done", text)

    def _now(self):
        return self.io.now().isoformat(timespec="seconds")

    def _event(self, action, mac, result, fw_before="", fw_after="", profile_id=None, error="", labels=None):
        return dict(time=self._now(), mac=mac, action=action, firmware_before=fw_before, firmware_after=fw_after,
                    profile_id=profile_id, result=result, error=self._scrub(error), labels=labels or {})

    def _fail(self, action, state, e, profile_id):
        """Record a failed event and turn e into a BenchError with a sentence for the worker."""
        import serial
        detail = self._scrub("%s" % e)
        if isinstance(e, OSError) and not isinstance(e, serial.SerialException) and e.filename:
            message = FILE_ERROR % detail  # a label, database or release file, not the board
        elif isinstance(e, serial.SerialException) or (isinstance(e, OSError) and not isinstance(e, BenchError)):
            message = UNPLUGGED
        else:
            message = detail
        self.log.error("%s failed: %s", action, detail)
        self.db.record(self._event(action, state.get("mac", ""), "failed", state.get("fw_before", ""),
                                   profile_id=profile_id, error=detail), None)
        err = Stopped(message) if isinstance(e, Stopped) else BenchError(message)
        err.detail = detail
        return err

    def _labels(self, info, revision):
        data = bench_label.LabelData(hostname=info["hostname"], mac=info["mac"].upper(), serial=info["serial"],
                                     firmware=info["firmware"], password=info["password"], revision=revision,
                                     date=self.io.now().date().isoformat())
        return bench_label.save_label_files(data, self.labels_dir)

    def _open(self, port):
        ser = self.io.open_serial(port)
        ser.wait_for_menu()
        return ser

    def apply_profile(self, ser, profile) -> dict:
        """Option 4, snmpdefault, option 10 and updatedefault from the profile; checks every value took."""
        bench_device.set_snmp(ser, profile.community, profile.sys_contact, profile.sys_location, profile.trap,
                              profile.trap_version)
        fp = snmp_fingerprint_of(profile)
        bench_device.set_snmp_default(ser, fp)
        if profile.update_url:
            bench_device.set_update_default(ser, profile.update_url, profile.update_key)
        else:
            bench_device.clear_update_default(ser)
        info = bench_device.read_info(ser)
        if info["locked"] != "1":
            raise BenchError("the board's default web password is not locked")
        if info.get("snmpfp") != fp or info.get("snmpdefault") != fp:
            raise BenchError("the board's SNMP settings are not the profile's")
        if info["updatedefault"] != (profile.update_url or "none"):
            raise BenchError("the board's update server is not the profile's")
        return info

    def _flash_from_bootsel(self, fw, timeout):
        self.io.wait_bootsel(timeout)
        before = self.io.pico_ports()
        self.io.load(fw.path)
        return bench_provision._wait_new_port(self.io, before)

    def _begin(self):
        if not self._lock.acquire(blocking=False):
            raise BenchError("a run is already going on: wait for it to finish")

    def _remember(self, profile_id, revision):
        if profile_id is not None:
            self.db.set_meta("last_profile_id", str(profile_id))
        if revision:
            self.db.set_meta("last_revision", revision)

    # ---- runs ----
    def new_board(self, profile_id: int, revision: Optional[str], confirm: Callable[[str], bool]) -> BoardResult:
        """Set up a new board held in BOOTSEL: firmware, password lock, revision, profile, label, database."""
        self._begin()
        try:
            return self._new_board(profile_id, revision, confirm)
        finally:
            self._run = None
            self._lock.release()

    def _new_board(self, profile_id, revision, confirm):
        self._step(NEW_BOARD_STEPS[0])
        self.db.check_writable()  # before the board is touched; nothing to record if this fails
        profile = self.db.profile(profile_id)
        self._secrets = (profile.update_key, profile.community)
        state = {}
        self._run = ("new", state, profile_id)
        ser = None
        try:
            fw = releases.choose_release(self.db, profile.release, self.dev)
            self.io.check_flash_tool()
            self._done(NEW_BOARD_STEPS[0])
            self._step(NEW_BOARD_STEPS[1])
            self.io.wait_bootsel(bench_provision.BOOTSEL_TIMEOUT_S)
            before = self.io.pico_ports()
            self._done(NEW_BOARD_STEPS[1])
            self._step(NEW_BOARD_STEPS[2])
            self.io.load(fw.path)
            port = bench_provision._wait_new_port(self.io, before)
            self._done(NEW_BOARD_STEPS[2])
            self._step(NEW_BOARD_STEPS[3])
            ser = self._open(port)
            info = bench_device.read_info(ser)
            state.update(mac=info["mac"].upper())
            notes = bench_provision._check(info, fw, self.dev, flashed=True)
            known = self.db.board(state["mac"])
            if known and not confirm("This board (%s) was set up before on %s. Set it up again?"
                                     % (known["hostname"], (known["first_seen"] or "")[:10])):
                raise Stopped("Stopped: the board was set up before")
            self._done(NEW_BOARD_STEPS[3])
            self._step(NEW_BOARD_STEPS[4])
            label_rev, more = bench_provision._board_revision(ser, info, revision or profile.revision, flashed=True)
            notes += more
            bench_device.lock(ser)
            self._done(NEW_BOARD_STEPS[4])
            self._step(NEW_BOARD_STEPS[5])
            info = self.apply_profile(ser, profile)
            self._done(NEW_BOARD_STEPS[5])
            ser.close()
            ser = None
            self._step(NEW_BOARD_STEPS[6])
            labels = self._labels(info, label_rev)
            for n in notes:
                self._say("note", n)
            self.db.record(self._event("new", state["mac"], "ok", fw_after=info["firmware"], profile_id=profile_id,
                                       labels=labels),
                           dict(mac=state["mac"], hostname=info["hostname"], serial=info["serial"],
                                revision=label_rev, password=info["password"]))
            self._remember(profile_id, revision)
            self._done(NEW_BOARD_STEPS[6])
            return BoardResult(state["mac"], info["hostname"], info["serial"], info["firmware"], label_rev,
                               info["password"], profile_id, labels, notes)
        except Exception as e:
            raise self._fail("new", state, e, profile_id) from e
        finally:
            if ser is not None:
                ser.close()

    def update_board(self, firmware: bool, profile_id: Optional[int], revision: Optional[str],
                     choose_port: Callable[[list], Optional[str]], confirm: Callable[[str], bool]) -> BoardResult:
        """A board already flashed, on USB: firmware to the chosen release and/or a profile."""
        self._begin()
        try:
            return self._update_board(firmware, profile_id, revision, choose_port, confirm)
        finally:
            self._run = None
            self._lock.release()

    def _update_board(self, firmware, profile_id, revision, choose_port, confirm):
        self.db.check_writable()
        profile = self.db.profile(profile_id) if profile_id is not None else None
        self._secrets = (profile.update_key, profile.community) if profile else ()
        ports = self.io.pico_ports()
        if not ports:
            raise BenchError("No board found on USB: connect it and try again")
        port = ports[0] if len(ports) == 1 else choose_port(list(ports))
        if not port:
            raise Stopped("Stopped: no board chosen")
        state = {}
        self._run = ("update", state, profile_id)
        ser = None
        try:
            self._step(UPDATE_STEPS[0])
            ser = self._open(port)
            try:
                info = bench_device.read_info(ser)
            except BenchError:
                info = None  # firmware older than 3.5.0: no benchinfo
            if info is None and not firmware:
                raise BenchError("the board's firmware is older than 3.5.0: tick Firmware")
            if info is not None:
                state.update(mac=info["mac"].upper(), fw_before=info["firmware"])
            if profile is not None and info is not None and "snmpfp" in info and \
                    info["snmpfp"] not in (snmp_fingerprint_of(profile), FACTORY_SNMP_FP) and \
                    not confirm("The board has other SNMP settings than profile \"%s\" (another batch?). "
                                "Replace them with this profile's?" % profile.name):
                raise Stopped("Stopped: the board keeps its SNMP settings")
            wanted = revision or (profile.revision if profile else None)
            stored_rev = info["hwrev"] if info is not None and bench_device.has_hw_revision(info) and \
                info["hwrevsource"] == "stored" else None
            if stored_rev is not None and wanted != stored_rev:
                # The board knows what it is: change it only when the worker says so
                if wanted is None or not confirm("The board says it is rev %s; the chosen revision is rev %s. "
                                                 "Change the board to rev %s?" % (stored_rev, wanted, wanted)):
                    wanted = stored_rev
            if profile is not None and (info is None or not bench_device.has_snmp_default(info)):
                if not firmware:
                    self._say("note", "The board needs firmware 3.9.0 or later to keep the profile: "
                                      "updating its firmware first")
                firmware = True
            self._done(UPDATE_STEPS[0])
            self._step(UPDATE_STEPS[1])
            if firmware:
                fw = releases.choose_release(self.db, profile.release if profile else None, self.dev)
                allow = self.db.get_meta("allow_downgrade", "0") == "1"
                action = releases.firmware_action(info["firmware"], fw.version, allow) if info else "update"
                if action == "skip":
                    self._say("note", "The board already runs %s" % fw.version)
                else:
                    ser.close()
                    ser = None
                    self.io.reboot_to_bootsel(port)
                    try:
                        self.io.wait_bootsel(TOUCH_BOOTSEL_S)
                    except BenchError:
                        self._say("note", "Unplug the board, hold BOOTSEL, plug it in again")
                        self.io.wait_bootsel(bench_provision.BOOTSEL_TIMEOUT_S)
                    before = self.io.pico_ports()
                    self.io.load(fw.path)
                    port = bench_provision._wait_new_port(self.io, before)
                    ser = self._open(port)
                    info = bench_device.read_info(ser)
                    state.update(mac=info["mac"].upper())
                    if info["firmware"] != fw.version:
                        raise BenchError("the board runs %s after writing %s" % (info["firmware"], fw.version))
            self._done(UPDATE_STEPS[1])
            self._step(UPDATE_STEPS[2])
            notes = bench_provision._check(info, None, self.dev, flashed=False)
            known = self.db.board(state["mac"])
            if wanted is None and known and known["revision"]:  # the board stores none
                label_rev = known["revision"]
            else:
                label_rev, more = bench_provision._board_revision(ser, info, wanted, flashed=False)
                notes += more
            if info["locked"] != "1":
                bench_device.lock(ser)
            if profile is not None:
                info = self.apply_profile(ser, profile)
            else:
                info = bench_device.read_info(ser)
            self._done(UPDATE_STEPS[2])
            ser.close()
            ser = None
            self._step(UPDATE_STEPS[3])
            labels = self._labels(info, label_rev)
            for n in notes:
                self._say("note", n)
            self.db.record(self._event("update", state["mac"], "ok", state.get("fw_before", ""), info["firmware"],
                                       profile_id, labels=labels),
                           dict(mac=state["mac"], hostname=info["hostname"], serial=info["serial"],
                                revision=label_rev, password=info["password"]))
            self._remember(profile_id, revision)
            self._done(UPDATE_STEPS[3])
            return BoardResult(state["mac"], info["hostname"], info["serial"], info["firmware"], label_rev,
                               info["password"], profile_id, labels, notes)
        except Exception as e:
            raise self._fail("update", state, e, profile_id) from e
        finally:
            if ser is not None:
                ser.close()

    def reprint(self, mac: str) -> dict:
        """The label again from the database, without the board."""
        b = self.db.board(mac)
        if b is None:
            raise BenchError("%s is not in the database" % mac)
        fw = next((e["firmware_after"] for e in self.db.history(mac) if e["result"] == "ok" and e["firmware_after"]),
                  "")
        data = bench_label.LabelData(hostname=b["hostname"], mac=b["mac"], serial=b["serial"], firmware=fw,
                                     password=b["password"], revision=b["revision"] or bench_provision.LEGACY_REVISION,
                                     date=(b["last_seen"] or "")[:10])
        labels = bench_label.save_label_files(data, self.labels_dir)
        self.db.record(self._event("reprint", mac, "ok", fw_after=fw, labels=labels), None)
        return labels
