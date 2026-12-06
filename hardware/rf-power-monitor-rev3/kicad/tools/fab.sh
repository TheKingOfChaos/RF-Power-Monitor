#!/usr/bin/env bash
# Manufacturing and 3D files for RF-Power-Monitor rev3 into out/, from the saved KiCad board.
# Re-run after any change to the board (save it in KiCad first).
# usage: bash kicad/tools/fab.sh        (from hardware/rf-power-monitor-rev3; needs kicad-cli, zip, pdftoppm)
# The 3D models: the board's own are in kicad/lib/pcm/3dmodels (${KIPRJMOD}/lib/pcm); KiCad's library models come from
# KICAD10_3DMODEL_DIR, which WSL's kicad-cli lacks, so point it at the Windows KiCad install.
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${KICAD10_3DMODEL_DIR:=/mnt/c/Users/kenneth/AppData/Local/Programs/KiCad/10.0/share/kicad/3dmodels}"
[ -d "$KICAD10_3DMODEL_DIR" ] || { echo "ERROR: KICAD10_3DMODEL_DIR not found: $KICAD10_3DMODEL_DIR" >&2; exit 1; }
export KICAD10_3DMODEL_DIR
B=kicad/rf-power-monitor-rev3.kicad_pcb
S=kicad/rf-power-monitor-rev3.kicad_sch
N=rf-power-monitor-rev3
O=out/fab
rm -rf "$O/gerber" && mkdir -p "$O/gerber" out/3d out/img

# Gerbers: 4 copper layers (In1 GND / VSS, In2 +3V3 / VNEG)
kicad-cli pcb export gerbers --layers F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts \
  --subtract-soldermask -o "$O/gerber/" "$B" >/dev/null
kicad-cli pcb export drill --excellon-separate-th --excellon-units mm -o "$O/gerber/" "$B" >/dev/null
rm -f "$O/$N-gerbers.zip" && (cd "$O/gerber" && zip -q -j "../$N-gerbers.zip" ./*)

# JLCPCB BOM and CPL: LCSC numbers from design/bom.csv, positions from KiCad
T=$(mktemp -d)
kicad-cli pcb export pos --format csv --units mm --side both -o "$T/cpl.csv" "$B" >/dev/null
python3 kicad/tools/jlcpcb_files.py design/bom.csv "$T/cpl.csv" "$T"
cp "$T/jlcpcb-bom.csv" "$O/$N-bom.csv"
cp "$T/jlcpcb-cpl.csv" "$O/$N-cpl.csv"
rm -rf "$T"

# Schematic PDF
kicad-cli sch export pdf -o "$O/$N-schematic.pdf" "$S" >/dev/null

# 3D: STEP (git keeps it zipped) and GLB (Z-up)
kicad-cli pcb export step --subst-models --force -o "out/3d/$N.step" "$B" >/dev/null
# GLB with the ENIG pads, black solder mask and white silkscreen from the stackup, so it looks like the built board;
# without these flags kicad-cli writes only the bare FR4 body and the parts. Tracks and pours are left out: they are
# hidden under the mask and would take the file from 13 to 36 MB
kicad-cli pcb export glb --subst-models --force --include-pads --include-soldermask --include-silkscreen \
  -o "out/3d/$N.glb" "$B" >/dev/null
# 13 MB is over what the wiki viewer loads by itself: merge KiCad's per-face primitives, 16/8-bit vertices (about 5.5 MB)
python3 kicad/tools/glb_quantize.py "out/3d/$N.glb" >/dev/null
# kicad-cli writes glTF Y-up; the wiki's 3D viewer is Z-up, so turn the board flat
python3 kicad/tools/glb_zup.py "out/3d/$N.glb" >/dev/null
cp "out/3d/$N.step" "$O/"
rm -f "out/3d/$N-step.zip" && (cd out/3d && zip -q -9 "$N-step.zip" "$N.step")

echo "OK: $O: $(ls "$O/gerber" | wc -l) Gerber/drill files, $(($(wc -l < "$O/$N-bom.csv") - 1)) BOM lines, $(($(wc -l < "$O/$N-cpl.csv") - 1)) placements; out/3d: STEP + GLB"
