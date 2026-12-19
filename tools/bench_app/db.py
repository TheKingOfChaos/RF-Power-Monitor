"""The bench program's database: one SQLite file with profiles, boards, an append-only event
history and imported releases. It holds the boards' default web passwords and the update
keys as plain text (as devices.csv and secret/bench.ini did): keep the PC safe.

Schema version 1 (meta.schema_version); a database made by a newer program is refused.
"""

import csv
import datetime
import functools
import hashlib
import hmac
import json
import os
import re
import sqlite3
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bench_device import BenchError  # noqa: E402
from bench_app.profiles import Profile  # noqa: E402

SCHEMA_VERSION = 1
PROFILE_FIELDS = ("name", "community", "sys_contact", "sys_location", "trap", "trap_version", "update_url",
                  "update_key", "revision", "release")
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS profiles (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, community TEXT NOT NULL, sys_contact TEXT NOT NULL,
    sys_location TEXT NOT NULL, trap TEXT NOT NULL, trap_version TEXT NOT NULL, update_url TEXT NOT NULL,
    update_key TEXT NOT NULL, revision TEXT, release TEXT, retired INTEGER NOT NULL DEFAULT 0,
    created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS boards (
    mac TEXT PRIMARY KEY, hostname TEXT, serial TEXT, revision TEXT, password TEXT,
    first_seen TEXT, last_seen TEXT);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, time TEXT NOT NULL, mac TEXT, action TEXT NOT NULL, firmware_before TEXT,
    firmware_after TEXT, profile_id INTEGER, result TEXT NOT NULL, error TEXT, labels TEXT);
CREATE TABLE IF NOT EXISTS releases (
    version TEXT PRIMARY KEY, file TEXT NOT NULL, sha256 TEXT NOT NULL, key_id TEXT NOT NULL, imported TEXT);
"""
SCRYPT = dict(n=2 ** 14, r=8, p=1, dklen=32)


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _locked(method):
    """Run method holding the database's lock (the window reads on the main thread while a
    board run writes on a worker thread)."""
    @functools.wraps(method)
    def run(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return run


class Database:
    """The bench database at path (created when new). Safe to use from several threads: one
    connection, every method under one lock."""

    def __init__(self, path: str):
        self.path = path
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        version = None
        try:
            row = self.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            version = int(row[0]) if row else None
        except sqlite3.OperationalError:
            pass  # a new file
        if version is not None and version > SCHEMA_VERSION:
            self.conn.close()
            raise BenchError("%s was made by a newer bench program (schema %d): use that program" % (path, version))
        if version is None:
            with self.conn:
                self.conn.executescript(SCHEMA)
                self.conn.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))

    def close(self) -> None:
        self.conn.close()

    def check_writable(self) -> None:
        """BenchError unless the database can be written (checked before a board is touched)."""
        try:
            with self.conn:
                self.conn.execute("INSERT OR REPLACE INTO meta VALUES ('write_check', ?)", (_now(),))
        except sqlite3.Error as e:
            raise BenchError("cannot write the database %s (%s): check the file and its folder" % (self.path, e))

    # ---- meta ----
    def get_meta(self, key: str, default=None):
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set_meta(self, key: str, value: str) -> None:
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))

    # ---- admin password ----
    def has_admin_password(self) -> bool:
        return bool(self.get_meta("admin_hash"))

    def set_admin_password(self, password: str) -> None:
        salt = os.urandom(16)
        digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, **SCRYPT)
        self.set_meta("admin_hash", salt.hex() + "$" + digest.hex())

    def check_admin_password(self, password: str) -> bool:
        stored = self.get_meta("admin_hash")
        if not stored or "$" not in stored:
            return False
        salt, digest = stored.split("$", 1)
        test = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt), **SCRYPT)
        return hmac.compare_digest(test.hex(), digest)

    # ---- profiles ----
    def _check_name(self, name: str, own_id=None) -> None:
        row = self.conn.execute("SELECT id FROM profiles WHERE name=? AND retired=0 AND id IS NOT ?",
                                (name, own_id)).fetchone()
        if row:
            raise BenchError("a profile named %r exists already: pick another name" % name)

    def add_profile(self, p: Profile) -> int:
        self._check_name(p.name)
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO profiles (%s, retired, created) VALUES (%s, 0, ?)"
                % (", ".join(PROFILE_FIELDS), ", ".join("?" * len(PROFILE_FIELDS))),
                tuple(getattr(p, f) for f in PROFILE_FIELDS) + (_now(),))
        return cur.lastrowid

    def profile_used(self, pid: int) -> bool:
        """True once a board got the profile successfully (it is then copied, not edited)."""
        return self.conn.execute("SELECT 1 FROM events WHERE profile_id=? AND result='ok' LIMIT 1",
                                 (pid,)).fetchone() is not None

    def update_profile(self, p: Profile) -> None:
        if self.profile_used(p.id):
            raise BenchError("profile %r has been used on boards: make a copy and retire this one" % p.name)
        self._check_name(p.name, p.id)
        with self.conn:
            self.conn.execute("UPDATE profiles SET %s WHERE id=?" % ", ".join(f + "=?" for f in PROFILE_FIELDS),
                              tuple(getattr(p, f) for f in PROFILE_FIELDS) + (p.id,))

    def copy_profile(self, pid: int, new_name: str) -> int:
        p = self.profile(pid)
        p.name, p.id, p.retired = new_name, None, False
        return self.add_profile(p)

    def retire_profile(self, pid: int) -> None:
        with self.conn:
            self.conn.execute("UPDATE profiles SET retired=1 WHERE id=?", (pid,))

    @staticmethod
    def _profile(row) -> Profile:
        return Profile(**{f: row[f] for f in PROFILE_FIELDS}, id=row["id"], retired=bool(row["retired"]))

    def profile(self, pid: int) -> Profile:
        row = self.conn.execute("SELECT * FROM profiles WHERE id=?", (pid,)).fetchone()
        if row is None:
            raise BenchError("profile %s not found" % pid)
        return self._profile(row)

    def profiles(self, active_only: bool = True) -> list:
        sql = "SELECT * FROM profiles" + (" WHERE retired=0" if active_only else "") + " ORDER BY name"
        return [self._profile(r) for r in self.conn.execute(sql)]

    # ---- boards and events ----
    def record(self, event: dict, board) -> None:
        """Append event (time, mac, action, firmware_before, firmware_after, profile_id, result, error,
        labels) and, when board is given (mac, hostname, serial, revision, password), add or update it."""
        with self.conn:
            if board is not None:
                self.conn.execute(
                    "INSERT INTO boards VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(mac) DO UPDATE SET "
                    "hostname=excluded.hostname, serial=excluded.serial, revision=excluded.revision, "
                    "password=excluded.password, last_seen=excluded.last_seen",
                    (board["mac"], board["hostname"], board["serial"], board["revision"], board["password"],
                     event["time"], event["time"]))
            self.conn.execute(
                "INSERT INTO events (time, mac, action, firmware_before, firmware_after, profile_id, result, "
                "error, labels) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (event["time"], event.get("mac", ""), event["action"], event.get("firmware_before", ""),
                 event.get("firmware_after", ""), event.get("profile_id"), event["result"], event.get("error", ""),
                 json.dumps(event.get("labels") or {})))

    def board(self, mac: str):
        row = self.conn.execute("SELECT * FROM boards WHERE mac=?", (mac,)).fetchone()
        return dict(row) if row else None

    def history(self, mac: str) -> list:
        """Events of a board, newest first, with the profile's name."""
        rows = self.conn.execute(
            "SELECT e.*, p.name AS profile FROM events e LEFT JOIN profiles p ON p.id=e.profile_id "
            "WHERE e.mac=? ORDER BY e.time DESC, e.id DESC", (mac,))
        return [dict(r) for r in rows]

    def search(self, text: str) -> list:
        """Boards whose hostname, MAC or serial contains text (case ignored), newest first, with the
        firmware and profile of their last successful event."""
        # % and _ are text here, not LIKE wildcards
        like = "%" + re.sub(r"([\\%_])", r"\\\1", text.strip().lower()) + "%"
        rows = self.conn.execute(
            "SELECT b.*, "
            " (SELECT firmware_after FROM events e WHERE e.mac=b.mac AND e.result='ok' "
            "  ORDER BY e.time DESC, e.id DESC LIMIT 1) AS firmware, "
            " (SELECT p.name FROM events e JOIN profiles p ON p.id=e.profile_id WHERE e.mac=b.mac "
            "  AND e.result='ok' ORDER BY e.time DESC, e.id DESC LIMIT 1) AS profile "
            "FROM boards b WHERE lower(b.hostname) LIKE ? ESCAPE '\\' OR lower(b.mac) LIKE ? ESCAPE '\\' "
            " OR lower(replace(b.mac, ':', '')) LIKE ? ESCAPE '\\' OR lower(b.serial) LIKE ? ESCAPE '\\' "
            "ORDER BY b.last_seen DESC", (like, like, like, like))
        return [dict(r) for r in rows]

    def import_devices_csv(self, path: str) -> int:
        """Boards from the command-line tool's devices.csv (newest row per MAC); MACs already known are
        skipped. Returns how many were added."""
        try:
            with open(path, newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
        except OSError as e:
            raise BenchError("cannot read %s: %s" % (path, e))
        newest = {}
        for r in rows:
            if r.get("mac"):
                newest[r["mac"].upper()] = r
        added = 0
        for mac, r in newest.items():
            if self.board(mac) is not None:
                continue
            self.record(dict(time=r.get("time") or _now(), mac=mac, action="import",
                             firmware_after=r.get("firmware", ""), result="ok",
                             labels={"png": r.get("label", "")}),
                        dict(mac=mac, hostname=r.get("hostname", ""), serial=r.get("serial", ""),
                             revision=r.get("revision") or "rev 2", password=r.get("password", "")))
            added += 1
        return added

    # ---- releases ----
    def add_release(self, version: str, file: str, sha256: str, key_id: str, imported: str) -> None:
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO releases VALUES (?, ?, ?, ?, ?)",
                              (version, file, sha256, key_id, imported))

    def releases(self) -> list:
        return [dict(r) for r in self.conn.execute("SELECT * FROM releases")]

    def backup(self, dest: str) -> None:
        """A consistent copy of the database at dest."""
        out = sqlite3.connect(dest)
        try:
            self.conn.backup(out)
        finally:
            out.close()


for _name, _value in list(vars(Database).items()):
    if callable(_value) and not _name.startswith("__") and not isinstance(_value, staticmethod):
        setattr(Database, _name, _locked(_value))
