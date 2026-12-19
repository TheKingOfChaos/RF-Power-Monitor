"""Build the bench program (RF Power Bench) as one program file with PyInstaller.

    python scripts/build_bench_app.py            # on Windows: dist/rf-power-bench.exe
    bash scripts/build_bench_app.sh               # in WSL Ubuntu: dist/rf-power-bench-linux

The file carries the DejaVu fonts, the public key headers, a statically linked fwsign (the
signature check, built here from tools/fwsign) and, on Windows, PlatformIO's picotool. On
Linux picotool comes from the system (sudo apt install picotool). The build ends by running
the program with --self-test.
"""

import argparse
import glob
import importlib.util
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
SPEC = os.path.join(ROOT, "tools", "bench_app", "rf_power_bench.spec")
BUILD = os.environ.get("RF_BENCH_BUILD_DIR") or os.path.join(ROOT, ".pio", "bench_app")
PICOTOOL_DIR = os.path.join(os.path.expanduser("~"), ".platformio", "packages", "tool-picotool-rp2040-earlephilhower")


def datas(fwsign, picotool_dir):
    """(source, folder in the bundle) for every shipped file."""
    out = [(p, "fonts") for p in sorted(glob.glob(os.path.join(ROOT, "tools", "fonts", "*.ttf")))]
    out += [(os.path.join(ROOT, "tools", "fonts", "LICENSE"), "fonts")]
    out += [(os.path.join(ROOT, "include", h), "include") for h in ("fw_public_key.h", "fw_dev_public_key.h")]
    out.append((fwsign, "fwsign"))
    if picotool_dir:
        out += [(p, "picotool") for p in sorted(glob.glob(os.path.join(picotool_dir, "*")))
                if os.path.isfile(p) and (p.endswith((".exe", ".dll")) or os.path.basename(p) == "picotool")]
    return out


def build_fwsign(out_dir):
    """fwsign linked statically, so it runs on a PC without a compiler's runtime libraries."""
    import fwtool
    os.makedirs(out_dir, exist_ok=True)
    exe = os.path.join(out_dir, fwtool.EXE)
    objects = []
    for src in fwtool.SOURCES:
        obj = os.path.join(out_dir, os.path.basename(src) + ".o")
        cmd = ["gcc", "-O2", "-std=c99"] if src.endswith(".c") else ["g++", "-O2", "-std=gnu++17"]
        subprocess.run(cmd + ["-I" + d for d in fwtool.INCLUDE_DIRS] + ["-c", src, "-o", obj], check=True)
        objects.append(obj)
    subprocess.run(["g++", "-O2", "-static"] + objects + ["-o", exe], check=True)
    return exe


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the bench program with PyInstaller.")
    ap.add_argument("--name", default="rf-power-bench" if sys.platform == "win32" else "rf-power-bench-linux")
    ap.add_argument("--no-self-test", action="store_true")
    args = ap.parse_args(argv)
    if importlib.util.find_spec("PyInstaller") is None:
        print("PyInstaller is missing: pip install -r tools/requirements-bench-build.txt", file=sys.stderr)
        return 1
    fwsign = build_fwsign(os.path.join(BUILD, "fwsign"))
    env = dict(os.environ, RF_BENCH_FWSIGN=fwsign, RF_BENCH_NAME=args.name,
               RF_BENCH_PICOTOOL_DIR=PICOTOOL_DIR if sys.platform == "win32" else "")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--distpath", os.path.join(ROOT, "dist"), "--workpath", os.path.join(BUILD, "work"), SPEC],
                   check=True, env=env, cwd=ROOT)
    exe = os.path.join(ROOT, "dist", args.name + (".exe" if sys.platform == "win32" else ""))
    print("Built %s" % exe)
    if not args.no_self_test:
        r = subprocess.run([exe, "--self-test"])
        print("Self-test exit code %d (1 = a check failed: read the lines above)" % r.returncode)
    return 0


if __name__ == "__main__":
    sys.exit(main())
