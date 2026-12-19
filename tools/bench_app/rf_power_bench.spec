# PyInstaller spec of the bench program; run through scripts/build_bench_app.py, which sets
# RF_BENCH_FWSIGN (static fwsign), RF_BENCH_PICOTOOL_DIR (Windows: PlatformIO's picotool) and
# RF_BENCH_NAME. Shipped: fonts (DejaVuSans.ttf and the rest of tools/fonts), include/fw_public_key.h,
# include/fw_dev_public_key.h, fwsign, picotool.
import os
import sys

from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.getcwd())
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_bench_app  # noqa: E402

datas = build_bench_app.datas(os.environ["RF_BENCH_FWSIGN"], os.environ.get("RF_BENCH_PICOTOOL_DIR") or None)

a = Analysis(
    [os.path.join(ROOT, "tools", "rf_power_bench.py")],
    pathex=[os.path.join(ROOT, "tools"), os.path.join(ROOT, "scripts")],
    datas=datas,
    hiddenimports=collect_submodules("fontTools.ttLib.tables") + ["serial.tools.list_ports", "bench_label_vector",
                                                                  "bench_app.gui_admin"],
    excludes=["matplotlib", "numpy", "PyQt5", "PySide6"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name=os.environ.get("RF_BENCH_NAME", "rf-power-bench"),
          console=False, upx=False)
