#!/usr/bin/env bash
# Pictures of RF-Power-Monitor rev2.1 into out/img: 3D renders (top, bottom, isometric left and right)
# and the schematic. Run after fab.sh (it uses the schematic PDF in out/fab).
# usage: bash kicad/tools/images.sh     (from hardware/rf-power-monitor-rev2.1)
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${KICAD10_3DMODEL_DIR:=/mnt/c/Users/kenneth/AppData/Local/Programs/KiCad/10.0/share/kicad/3dmodels}"
export KICAD10_3DMODEL_DIR
B=kicad/rf-power-monitor-rev2.1.kicad_pcb
N=rf-power-monitor-rev2.1
I=out/img
mkdir -p "$I"
# follow_pcb_editor + the stackup colours: black solder mask, white silkscreen, ENIG pads, as built
# (the default preset, follow_plot_settings, renders bare copper without mask or silkscreen)
r() { kicad-cli pcb render -w 1800 -h 1100 --quality high --background opaque \
  --preset follow_pcb_editor --use-board-stackup-colors "$@" "$B" >/dev/null; }
r --side top --zoom 1.0 -o "$I/board-top.png"
r --side bottom --zoom 1.0 -o "$I/board-bottom.png"
r --rotate "-40,0,-25" --zoom 0.8 --perspective -o "$I/board-iso-left.png"
r --rotate "-40,0,25" --zoom 0.8 --perspective -o "$I/board-iso-right.png"
pdftoppm -png -r 110 -singlefile "out/fab/$N-schematic.pdf" "$I/schematic"
echo "OK: $I: $(ls "$I" | wc -l) pictures"
