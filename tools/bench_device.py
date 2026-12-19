"""Device side of the bench tool (tools/bench_provision.py) and the bench program
(tools/bench_app): the release UF2 check, the serial connection, menu option 4
(SNMP settings) and the hidden menu commands benchinfo, pwlock, updatedefault,
hwrev and snmpdefault.

The device prints its data between BENCHINFO BEGIN and BENCHINFO END, one
key=value per line (lib/bench_info). The UF2 check reads the slot A header
(lib/fw_image/include/fw_image.h) to learn the version and the key id the
firmware was signed with; the boot program verifies the signature itself.
"""

import hashlib
import ipaddress
import os
import re
import struct
import sys
import tempfile
import time
from dataclasses import dataclass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import fwtool  # noqa: E402
import uf2  # noqa: E402

DEV_HEADER = os.path.join(ROOT, "include", "fw_dev_public_key.h")
FLASH_START = 0x10000000
SLOT_A = FLASH_START + 0x10000  # FW_SLOT_OFFSET[0], lib/fw_image/include/fw_layout.h
SLOT_MAGIC = 0x57464652          # "RFFW"
BENCH_KEYS = ("hostname", "mac", "serial", "firmware", "fwkey", "password", "locked", "lost",
              "updatedefault", "updatedefaultkey")
# Optional keys, from firmware 3.8.0: the board revision code and where it comes from
BENCH_KEYS_HWREV = ("hwrev", "hwrevsource")
HW_REVISIONS = ("1.1", "2", "3")  # what hwrev stores (lib/hw_revision HW_REVISIONS)
HW_REVISION_RE = re.compile(r"^(?:rev\s*)?(\S+)$", re.IGNORECASE)
# Optional keys, from firmware 3.9.0: fingerprints of the SNMP settings in use and of the SNMP default
BENCH_KEYS_SNMP = ("snmpfp", "snmpdefault")
COMMUNITY_MAX = 31     # lib/settings_codec COMMUNITY_MAX_LENGTH
SYS_TEXT_MAX = 63      # lib/settings_codec SYS_TEXT_MAX_LENGTH
TRAP_VERSIONS = ("1", "2c")
UPDATE_URL_MAX = 127  # lib/update_client update_settings.h
UPDATE_URL_RE = re.compile(r"^http://\S+$")
UPDATE_KEY_RE = re.compile(r"^[0-9a-fA-F]{64}$")
BAUD = 115200
PROMPT = "> "
PICO_VID = 0x2E8A


class BenchError(Exception):
    """A refusal or failure, with a message for the person at the bench."""


@dataclass
class UF2Firmware:
    """A release UF2 file: its path, firmware version, signing key id (16 hex) and slot A blob."""
    path: str
    version: str
    key_id: str
    blob: bytes = b""  # signed header + image, as the boot program checks it


def parse_bench_info(text: str) -> dict:
    """The last complete benchinfo block in text as a dict; BenchError if there is none or a key is missing."""
    blocks = re.findall(r"BENCHINFO BEGIN\r?\n((?:(?!BENCHINFO BEGIN)[\s\S])*?)BENCHINFO END", text)
    if not blocks:
        raise BenchError("no complete device data block (benchinfo) received")
    info = {}
    for line in blocks[-1].splitlines():
        key, sep, value = line.strip("\r").partition("=")
        if sep:
            info[key] = value
    missing = [k for k in BENCH_KEYS if k not in info]
    if missing:
        raise BenchError("device data block lacks %s" % ", ".join(missing))
    return info


def _uf2_pages(data: bytes) -> dict:
    """flash address -> 256 byte payload of every UF2 block; BenchError if data is not UF2."""
    if not data or len(data) % 512:
        raise BenchError("not a UF2 file")
    pages = {}
    for off in range(0, len(data), 512):
        m0, m1, _flags, addr, size = struct.unpack_from("<5I", data, off)
        end = struct.unpack_from("<I", data, off + 508)[0]
        if m0 != uf2.UF2_MAGIC_START0 or m1 != uf2.UF2_MAGIC_START1 or end != uf2.UF2_MAGIC_END or size > 476:
            raise BenchError("not a UF2 file (bad block at byte %d)" % off)
        pages[addr] = data[off + 32:off + 32 + size]
    return pages


def read_release_uf2(path: str) -> UF2Firmware:
    """Check a release UF2 (boot program + signed slot A) and read its version and key id.

    Refuses firmware.uf2 and any name not ending in -usb.uf2, a file without
    the boot program at the start of flash, and a slot A without a valid header.
    """
    name = os.path.basename(path)
    if not name.endswith("-usb.uf2"):
        raise BenchError("%s is not a release -usb.uf2 (never use firmware.uf2: it has no boot program and "
                         "the device will not start); build one with tools/fw_release.py --field" % name)
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        raise BenchError("cannot read %s: %s" % (path, e))
    pages = _uf2_pages(data)
    if FLASH_START not in pages:
        raise BenchError("%s has no boot program at the start of flash" % name)
    header = pages.get(SLOT_A, b"")
    if len(header) < 104:
        raise BenchError("%s has no firmware in slot A" % name)
    magic = struct.unpack_from("<I", header, 64)[0]
    if magic != SLOT_MAGIC:
        raise BenchError("%s: slot A has no valid firmware header" % name)
    raw = header[80:96].split(b"\0", 1)[0]
    try:
        version = raw.decode("ascii")
    except UnicodeDecodeError:
        raise BenchError("%s: slot A version is not text" % name)
    image_len = struct.unpack_from("<I", header, 76)[0]
    total = 256 + image_len
    if image_len > 0xD7000:
        raise BenchError("%s: slot A image length does not fit the slot" % name)
    parts = []
    for addr in range(SLOT_A, SLOT_A + total, 256):
        page = pages.get(addr)
        if page is None or len(page) != 256:
            raise BenchError("%s: slot A is incomplete (no data at 0x%08x)" % (name, addr))
        parts.append(page)
    return UF2Firmware(path=path, version=version, key_id=header[96:104].hex(), blob=b"".join(parts)[:total])


def field_key_id() -> str:
    """Key id of the field key (public header include/fw_public_key.h)."""
    return fwtool.key_fingerprint(fwtool.header_public_key(fwtool.field_header()))


def dev_key_id() -> str:
    """Key id of the development key (include/fw_dev_public_key.h)."""
    return fwtool.key_fingerprint(fwtool.header_public_key(fwtool.dev_header()))


def check_key(key_id: str, dev: bool, what: str) -> None:
    """BenchError unless key_id is the field key, or the development key when dev."""
    if key_id == field_key_id():
        return
    if key_id == dev_key_id():
        if dev:
            return
        raise BenchError("%s uses the development key: devices built this way refuse field-signed updates. "
                         "Use tools/fw_release.py --field (or --dev to test the bench tool)" % what)
    raise BenchError("%s uses an unknown key (id %s)" % (what, key_id))


def verify_signature(fw: UF2Firmware) -> None:
    """BenchError unless slot A's signature verifies with the key its header names (fwsign verify,
    the boot program's own check), so a damaged or forged file is refused before flashing."""
    header = fwtool.dev_header() if fw.key_id == dev_key_id() else fwtool.field_header()
    pub = fwtool.header_public_key(header)
    fd, blob_path = tempfile.mkstemp(suffix=".blob")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(fw.blob)
        fwtool._run([fwtool.fwsign_path(), "verify", pub.hex(), "0", blob_path])
    except RuntimeError:
        raise BenchError("%s: slot A signature does not verify (damaged or not signed with key %s)"
                         % (os.path.basename(fw.path), fw.key_id))
    finally:
        os.remove(blob_path)


def check_signed_for(fw: UF2Firmware, dev: bool) -> None:
    """BenchError unless the UF2 is signed with the field key (or the development key when dev)
    and its signature verifies."""
    check_key(fw.key_id, dev, os.path.basename(fw.path))
    verify_signature(fw)


class BenchSerial:
    """The device's USB serial menu (DTR set after opening, as test/hil/device.py)."""

    def __init__(self, port: str):
        self.port = port
        self.ser = None

    def open(self, timeout: float = 10.0) -> None:
        """Open the port, retrying while Windows still holds it after the device appeared."""
        import serial
        deadline = time.time() + timeout
        while True:
            try:
                ser = serial.Serial(None, BAUD, timeout=0.1, dsrdtr=False)
                ser.port = self.port
                ser.dtr = False
                ser.open()
                ser.dtr = True  # the firmware prints only once DTR is set
                self.ser = ser
                return
            except serial.SerialException as e:
                if time.time() > deadline:
                    raise BenchError("cannot open %s (is PuTTY using it?): %s" % (self.port, e))
                time.sleep(0.5)

    def close(self) -> None:
        """Close the port (safe to call twice)."""
        if self.ser is not None:
            self.ser.close()
            self.ser = None

    def _read_until(self, pattern: str, timeout: float) -> str:
        regex = re.compile(pattern)
        buf = ""
        deadline = time.time() + timeout
        while time.time() < deadline:
            chunk = self.ser.read(256)
            if chunk:
                buf += chunk.decode("utf-8", errors="replace")
                if regex.search(buf):
                    return buf
        raise BenchError("no answer from the device on %s (waited %.0f s)" % (self.port, timeout))

    def command(self, line: str, until: str, timeout: float = 5.0) -> str:
        """Send one menu line and return what came back up to the regex until."""
        self.ser.write((line + "\r").encode())
        return self._read_until(until, timeout)

    def wait_for_menu(self, timeout: float = 40.0) -> None:
        """Wait for the menu prompt, nudging with '?' while the device boots."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.ser.reset_input_buffer()
            try:
                self.command("?", re.escape(PROMPT) + r"$", timeout=3.0)
                return
            except BenchError:
                continue
        raise BenchError("the device menu did not appear on %s within %.0f s" % (self.port, timeout))


def read_info(ser) -> dict:
    """Send benchinfo and return the parsed block.

    Firmware before 3.5.0 does not know the command and prints its menu instead.
    """
    text = ser.command("benchinfo", r"BENCHINFO END\r?\n|Show this menu[\s\S]*> ")
    if "BENCHINFO BEGIN" not in text:
        raise BenchError("the device firmware is older than 3.5.0 (no benchinfo command): update it first "
                         "(web page Firmware, or tools/fw_update.py), then run again")
    return parse_bench_info(text)


def lock(ser) -> None:
    """Lock the default password (pwlock) and check that the device reports it locked."""
    ser.command("pwlock", r"(Default web password locked|Failed to lock).*\r?\n")
    if read_info(ser)["locked"] != "1":
        raise BenchError("the device did not lock its default web password")


def set_update_default(ser, url: str, key: str) -> None:
    """Set menu option 10 to url and key, keep it as the bench default (updatedefault) and check it.

    BenchError for a value the device would refuse (checked before anything is
    sent) or when the device does not report it kept; messages never hold the key.
    """
    if len(url) > UPDATE_URL_MAX or not UPDATE_URL_RE.match(url):
        raise BenchError("update server URL %r is not http://host[:port][/path] of at most %d characters"
                         % (url, UPDATE_URL_MAX))
    if not UPDATE_KEY_RE.match(key):
        raise BenchError("update server key is not 64 hex characters")
    ser.command("10", r"Update server URL [^\n]*\]: ")
    ser.command(url, r"Shared key [^\n]*\]: ")
    out = ser.command(key, r"(saved|failed|must)[\s\S]*> ")
    if "Update server settings saved" not in out:
        raise BenchError("the device did not take the update server settings")
    ser.command("updatedefault", r"(Update server default (saved|removed)|Failed).*\r?\n")
    info = read_info(ser)
    if info["updatedefault"] != url or info["updatedefaultkey"] != "1":
        raise BenchError("the device did not keep the update server as its default")


def revision_code(text: str) -> str:
    """The hwrev code for a board revision typed as "3" or "rev 3"; BenchError for an unknown one."""
    m = HW_REVISION_RE.match(text.strip())
    if not m or m.group(1) not in HW_REVISIONS:
        raise BenchError("board revision %r is not one of %s (or \"rev 3\" and so on)"
                         % (text, ", ".join(HW_REVISIONS)))
    return m.group(1)


def has_hw_revision(info: dict) -> bool:
    """True if the device firmware stores the board revision (3.8.0 and later: hwrev in benchinfo)."""
    return all(k in info for k in BENCH_KEYS_HWREV)


def set_hw_revision(ser, code: str) -> None:
    """Store the board revision (hidden command hwrev) and check that the device reports it stored.

    BenchError for an unknown code (checked before anything is sent), for firmware
    without the command, or when the device does not keep it.
    """
    if code not in HW_REVISIONS:
        raise BenchError("board revision %r is not one of %s" % (code, ", ".join(HW_REVISIONS)))
    ser.command("hwrev " + code, r"hwrev: .*\r?\n|Show this menu[\s\S]*> ")
    info = read_info(ser)
    if not has_hw_revision(info):
        raise BenchError("the device firmware is older than 3.8.0 and cannot store the board revision")
    if info["hwrev"] != code or info["hwrevsource"] != "stored":
        raise BenchError("the device did not store board revision %s (it reports %s, %s)"
                         % (code, info["hwrev"], info["hwrevsource"]))


def pico_ports() -> list:
    """Serial ports of connected RP2040 boards (USB VID 0x2E8A)."""
    from serial.tools import list_ports
    return sorted(p.device for p in list_ports.comports() if p.vid == PICO_VID)


def has_snmp_default(info: dict) -> bool:
    """True if the device firmware keeps an SNMP default (3.9.0 and later: snmpfp in benchinfo)."""
    return all(k in info for k in BENCH_KEYS_SNMP)


def snmp_fingerprint(community: str, sys_contact: str, sys_location: str, trap: str, trap_version: str) -> str:
    """The firmware's snmpFingerprint (lib/bench_info): 8-byte BLAKE2b in hex over the five values
    joined by newlines; trap is "", "dhcp" or an address, trap_version "1" or "2c"."""
    text = "\n".join((community, sys_contact, sys_location, trap, trap_version))
    return hashlib.blake2b(text.encode("ascii"), digest_size=8).hexdigest()


def _printable(text: str, low: int, high: int) -> bool:
    return low <= len(text) <= high and all(0x20 <= ord(c) <= 0x7E for c in text)


def check_snmp_values(community: str, sys_contact: str, sys_location: str, trap: str, trap_version: str) -> None:
    """BenchError for a value the device would refuse (the firmware's rules); never shows the community."""
    if not _printable(community, 1, COMMUNITY_MAX):
        raise BenchError("the SNMP community must be 1-%d printable characters" % COMMUNITY_MAX)
    if not _printable(sys_contact, 0, SYS_TEXT_MAX):
        raise BenchError("sysContact must be 0-%d printable characters" % SYS_TEXT_MAX)
    if not _printable(sys_location, 0, SYS_TEXT_MAX):
        raise BenchError("sysLocation must be 0-%d printable characters" % SYS_TEXT_MAX)
    # Option 4 reads a lone "-" as "clear this field" (and refuses an empty community)
    for name, value in (("the SNMP community", community), ("sysContact", sys_contact),
                        ("sysLocation", sys_location)):
        if value == "-":
            raise BenchError("%s cannot be a lone - (the device menu reads it as \"clear\")" % name)
    if trap_version not in TRAP_VERSIONS:
        raise BenchError("trap version must be 1 or 2c")
    if trap not in ("", "dhcp"):
        try:
            addr = ipaddress.ip_address(trap)
        except ValueError:
            raise BenchError("trap destination %r is not an IPv4 or IPv6 address, dhcp or empty" % trap)
        if addr.version == 6:
            # lib/netconfig parseTrapTarget: not ::/8, multicast or link-local (no zone either)
            if "%" in trap or addr.packed[0] in (0x00, 0xFF) or addr.is_link_local:
                raise BenchError("an IPv6 trap destination must be a global or ULA unicast address")
            if trap_version != "2c":
                raise BenchError("an IPv6 trap destination needs trap version 2c")
        if str(addr) != trap:
            # The board stores the address as formatTrapAddress writes it (RFC 5952)
            raise BenchError("trap destination: write it as %s (the form the device stores)" % addr)


# What option 4 asks after each answer, so a refused answer is noticed (src/cli.cpp promptSnmp)
_SNMP_NEXT = ("Hostname (sysName) [", "sysContact [", "sysLocation [", "Trap destination IP or dhcp [",
              "Trap version (1/2c) [", "Save? (y/n): ")
_SNMP_FIELDS = ("community", "sysName", "sysContact", "sysLocation", "trap destination", "trap version")


def set_snmp(ser, community: str, sys_contact: str, sys_location: str, trap: str, trap_version: str) -> None:
    """Set the SNMP settings with menu option 4 (sysName is kept) and check the device saved them.

    BenchError for a value the device would refuse (checked before anything is sent), or when
    the device refuses an answer (option 4 is then cancelled) or does not save; messages never
    hold the community.
    """
    check_snmp_values(community, sys_contact, sys_location, trap, trap_version)
    answers = (community, "", sys_contact or "-", sys_location or "-", trap or "-", trap_version)
    ser.command("4", r"Community \[[^\n]*\]: ")
    for i, answer in enumerate(answers):
        out = ser.command(answer, r"\]: |\(y/n\): ")
        if _SNMP_NEXT[i] not in out:
            # Keep every value from here on, then say no: nothing is saved
            for _ in range(len(answers)):
                if "(y/n): " in out:
                    break
                out = ser.command("", r"\]: |\(y/n\): ")
            ser.command("n", r"Cancelled[\s\S]*" + re.escape(PROMPT) + r"$")
            raise BenchError("the device refused the %s; nothing was saved" % _SNMP_FIELDS[i])
    # The firmware prints its whole menu after option 4: read it up to the prompt, or a later
    # command would take this menu for its own answer
    out = ser.command("y", r"(saved and active|Failed)[\s\S]*" + re.escape(PROMPT) + r"$")
    if "SNMP settings saved and active" not in out:
        raise BenchError("the device did not save the SNMP settings")


def set_snmp_default(ser, expected_fp: str) -> None:
    """Keep the SNMP settings as the SNMP default (snmpdefault) and check that the settings in use
    and the default both have the fingerprint expected_fp; BenchError otherwise."""
    info = read_info(ser)
    if not has_snmp_default(info):
        raise BenchError("the device firmware %s cannot keep an SNMP default (3.9.0 and later can): "
                         "update its firmware first" % info["firmware"])
    if info["snmpfp"] != expected_fp:
        raise BenchError("the device's SNMP settings are not the profile's (fingerprint differs)")
    ser.command("snmpdefault", r"(SNMP default saved|Failed).*\r?\n")
    info = read_info(ser)
    if info["snmpdefault"] != expected_fp:
        raise BenchError("the device did not keep the SNMP settings as its SNMP default")


def clear_update_default(ser) -> None:
    """Turn the update server off (option 10: none, key cleared) and remove the bench default
    (updatedefault); BenchError unless benchinfo then says updatedefault=none."""
    ser.command("10", r"Update server URL [^\n]*\]: ")
    ser.command("none", r"Shared key [^\n]*\]: ")
    out = ser.command("clear", r"(saved|failed|must|could not)[\s\S]*" + re.escape(PROMPT) + r"$")
    if "Update server settings saved" not in out:
        raise BenchError("the device did not save the update server settings (option 10)")
    ser.command("updatedefault", r"(Update server default (saved|removed)|Failed).*\r?\n")
    if read_info(ser)["updatedefault"] != "none":
        raise BenchError("the device still has an update server default")


def reboot_to_bootsel(port: str) -> None:
    """Restart the board into BOOTSEL: the Arduino core's "1200 baud touch" (open at 1200 baud,
    DTR off, close). The caller waits for picotool to see the board.

    The board restarts while the port is still being set up or closed, so a serial error is
    expected once the port has gone; BenchError if it fails while the port is still there
    (e.g. PuTTY holds it).
    """
    import serial
    try:
        s = serial.Serial(port, baudrate=1200)
        try:
            s.dtr = False
        finally:
            s.close()
    except serial.SerialException as e:
        time.sleep(0.5)
        if port in pico_ports():
            raise BenchError("cannot restart the board on %s into BOOTSEL (is PuTTY using the port?): %s"
                             % (port, e))
