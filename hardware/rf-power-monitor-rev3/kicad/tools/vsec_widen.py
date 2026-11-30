"""Widen the /VSEC feed T101.9/10 -> D106.2 from 0.8 to 1.2 mm (Fields current-neck: 63 A/mm2 at the corner by D106) and refill."""
import pcbnew, sys
f = sys.argv[1] if len(sys.argv) > 1 else 'rf-power-monitor-rev3.kicad_pcb'
W = float(sys.argv[2]) if len(sys.argv) > 2 else 1.2
b = pcbnew.LoadBoard(f)
n = 0
for t in b.GetTracks():
    if t.GetNetname() == '/VSEC' and t.Type() != pcbnew.PCB_VIA_T and abs(t.GetWidth() / 1e6 - 0.8) < 1e-3:
        t.SetWidth(int(W * 1e6)); n += 1
pcbnew.ZONE_FILLER(b).Fill(list(b.Zones()))
b.Save(f); print('widened', n, 'segments to', W)
