"""Profiles: the settings a batch of boards gets (SNMP settings, update server), made by the
owner in the admin view and picked by the worker. The rules are the firmware's own, so a
profile the program accepts is one every board accepts."""

import os
import re
import sys
from dataclasses import dataclass, field
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bench_device  # noqa: E402
from bench_device import BenchError  # noqa: E402

NAME_MAX = 40
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")


@dataclass
class Profile:
    """One batch's settings. update_key is never shown once saved; sysName is per board, not here."""
    name: str
    community: str = field(repr=False)
    sys_contact: str = ""
    sys_location: str = ""
    trap: str = ""                  # "", "dhcp", IPv4 or IPv6 address
    trap_version: str = "2c"        # "1" or "2c"
    update_url: str = ""            # "" = no update server
    update_key: str = field(default="", repr=False)  # 64 hex when update_url is set
    revision: Optional[str] = None  # "1.1", "2", "3" or None (the worker picks)
    release: Optional[str] = None   # pinned firmware version, or None (the newest imported)
    id: Optional[int] = None
    retired: bool = False


def validate_profile(p: Profile) -> list:
    """Messages for the admin view, [] when the profile is valid. Messages never hold the key."""
    msgs = []
    if not (1 <= len(p.name.strip()) <= NAME_MAX):
        msgs.append("Name: 1-%d characters" % NAME_MAX)
    try:
        bench_device.check_snmp_values(p.community, p.sys_contact, p.sys_location, p.trap, p.trap_version)
    except BenchError as e:
        msgs.append(str(e))
    if p.update_url:
        if len(p.update_url) > bench_device.UPDATE_URL_MAX or not bench_device.UPDATE_URL_RE.match(p.update_url):
            msgs.append("Update server URL: http://host[:port][/path], at most %d characters"
                        % bench_device.UPDATE_URL_MAX)
        if not bench_device.UPDATE_KEY_RE.match(p.update_key):
            msgs.append("Update server key: 64 hex characters from the update site")
    elif p.update_key:
        msgs.append("Update server key given without a URL: give the URL or remove the key")
    if p.revision is not None and p.revision not in bench_device.HW_REVISIONS:
        msgs.append("Board revision: one of %s, or none" % ", ".join(bench_device.HW_REVISIONS))
    if p.release is not None and not VERSION_RE.match(p.release):
        msgs.append("Pinned release: a version like 3.9.0, or none")
    return msgs


def snmp_fingerprint_of(p: Profile) -> str:
    """The fingerprint the board reports (benchinfo snmpfp) once it has p's SNMP settings."""
    return bench_device.snmp_fingerprint(p.community, p.sys_contact, p.sys_location, p.trap, p.trap_version)
