"""Where the bench program keeps its data, and where it finds the files it ships with.

Data folder: RF_POWER_BENCH_DATA if set (tests, a second bench setup), else
%APPDATA%\\RF-Power-Bench on Windows and $XDG_DATA_HOME/rf-power-bench (default
~/.local/share/rf-power-bench) on Linux. Resources (fonts, key headers, fwsign,
picotool) come from the PyInstaller bundle when frozen, else from the repository.
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def data_dir(platform: str = None) -> str:
    """The data folder (created when missing)."""
    platform = platform or sys.platform
    path = os.environ.get("RF_POWER_BENCH_DATA")
    if not path:
        if platform == "win32":
            path = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "RF-Power-Bench")
        else:
            base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
            path = os.path.join(base, "rf-power-bench")
    os.makedirs(path, exist_ok=True)
    return path


def _sub(name: str) -> str:
    path = os.path.join(data_dir(), name)
    os.makedirs(path, exist_ok=True)
    return path


def db_path() -> str:
    """The SQLite database file."""
    return os.path.join(data_dir(), "bench.sqlite3")


def labels_dir() -> str:
    """Default folder for label files."""
    return _sub("labels")


def releases_dir() -> str:
    """Imported release -usb.uf2 files."""
    return _sub("releases")


def logs_dir() -> str:
    """bench.log."""
    return _sub("logs")


def frozen() -> bool:
    """True when running as the PyInstaller program."""
    return bool(getattr(sys, "frozen", False))


def resource(rel: str) -> str:
    """A shipped file by its repository path (forward slashes), e.g. "tools/fonts/DejaVuSans.ttf"."""
    base = getattr(sys, "_MEIPASS", ROOT) if frozen() else ROOT
    return os.path.join(base, *rel.split("/"))
