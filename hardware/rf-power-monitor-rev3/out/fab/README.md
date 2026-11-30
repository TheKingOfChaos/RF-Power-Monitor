# Manufacturing files

These files are generated from the KiCad board by `kicad/tools/fab.sh`. Save the board in KiCad and re-run the script after any change. The pictures in `../img/` come from `kicad/tools/images.sh`.

| File | Use |
|---|---|
| `rf-power-monitor-rev3-gerbers.zip` | Gerbers and Excellon drill files (the same files are in `gerber/`). Upload this to JLCPCB: **4 layers**, stackup JLC04161H-7628, 1.6 mm, 1 oz outer copper, **black** solder mask, white silkscreen, **ENIG** surface finish (as rev 2). |
| `rf-power-monitor-rev3-bom.csv` | BOM in JLCPCB format with LCSC part numbers. |
| `rf-power-monitor-rev3-cpl.csv` | Component placement list for JLCPCB assembly. Check the parts' rotation in JLCPCB's preview, especially J1 (USB-C), J2 (RJ45) and T101. |
| `rf-power-monitor-rev3-schematic.pdf` | Schematic as PDF. |
| `rf-power-monitor-rev3.step` | 3D model of the assembled board. Git keeps only the zipped copy, `../3d/rf-power-monitor-rev3-step.zip`. |

**Consigned part:** T101 (PA1260NLT, Pulse) had no stock at JLCPCB (2026-11-28). Buy about 30 from Mouser or DigiKey and send them to JLCPCB as consigned parts.

The layer stack: In1.Cu is the logic GND plane with the PD's isolated VSS under the PoE section, In2.Cu is +3V3 with the PD's VNEG. Logic copper keeps 2 mm from the PoE side and 6.5 mm from mains on every layer.

The RJ45 (J2) sticks out past the left board edge, so it can pass through the case wall. Its pads and holes are all inside the board.

The 3D model for the web (GLB) is in `../3d/`, and pictures of the board are in `../img/`.
