"""Release files for the bench program: the owner imports a release's -usb.uf2 (field-signed,
3.9.0 or later, so boards can keep an SNMP default) into the data folder; a run takes the
profile's pinned version or the newest, checked again (hash and signature) before flashing."""

import datetime
import hashlib
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bench_device  # noqa: E402
from bench_device import BenchError, UF2Firmware  # noqa: E402
from bench_app import paths  # noqa: E402

SNMP_DEFAULT_MIN_FIRMWARE = (3, 9, 0)
_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def version_tuple(v: str) -> tuple:
    """(major, minor, patch) of "3.9.0"; BenchError for anything else."""
    m = _VERSION_RE.match(v or "")
    if not m:
        raise BenchError("%r is not a firmware version like 3.9.0" % v)
    return tuple(int(x) for x in m.groups())


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def import_release(db, src_path: str, dev: bool = False) -> dict:
    """Check a release -usb.uf2 and copy it into the releases folder; returns its database row.

    Refused: firmware.uf2 and other names, files without the boot program or a valid slot A,
    the development key (unless dev), a bad signature, and versions before 3.9.0.
    """
    fw = bench_device.read_release_uf2(src_path)
    bench_device.check_signed_for(fw, dev)
    if version_tuple(fw.version) < SNMP_DEFAULT_MIN_FIRMWARE:
        raise BenchError("release %s is older than 3.9.0: boards with it cannot keep the profile's SNMP "
                         "settings through a factory reset" % fw.version)
    dest = os.path.join(paths.releases_dir(), "rf-power-monitor-%s-usb.uf2" % fw.version)
    if os.path.abspath(src_path) != os.path.abspath(dest):
        shutil.copyfile(src_path, dest)
    row = dict(version=fw.version, file=dest, sha256=_sha256(dest), key_id=fw.key_id,
               imported=datetime.datetime.now().isoformat(timespec="seconds"))
    db.add_release(**row)
    return row


def choose_release(db, pinned, dev: bool = False) -> UF2Firmware:
    """The pinned version, or the newest imported release, checked again before use."""
    rows = db.releases()
    if not rows:
        raise BenchError("no firmware release imported: Import release in the admin view")
    if pinned:
        rows = [r for r in rows if r["version"] == pinned]
        if not rows:
            raise BenchError("the profile needs firmware %s, which is not imported: Import release in the "
                             "admin view" % pinned)
    row = max(rows, key=lambda r: version_tuple(r["version"]))
    if not os.path.exists(row["file"]) or _sha256(row["file"]) != row["sha256"]:
        raise BenchError("the file of release %s is missing or changed since it was imported: import the "
                         "release again" % row["version"])
    fw = bench_device.read_release_uf2(row["file"])
    bench_device.check_signed_for(fw, dev)
    return fw


def firmware_action(board_version: str, release_version: str, allow_downgrade: bool) -> str:
    """"skip" when the board already runs the release, "update" otherwise; BenchError for an older
    release unless downgrades are allowed (admin view)."""
    board, release = version_tuple(board_version), version_tuple(release_version)
    if board == release:
        return "skip"
    if release < board and not allow_downgrade:
        raise BenchError("release %s is older than the board's %s: downgrades are off (admin view)"
                         % (release_version, board_version))
    return "update"
