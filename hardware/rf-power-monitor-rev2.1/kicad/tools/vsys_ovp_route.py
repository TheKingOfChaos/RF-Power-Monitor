#!/usr/bin/env python3
"""One-shot, after vsys_ovp_place.py: labels and routing of the VSYS overvoltage protection and the load resistor.
It does not fill the zones: pcbnew's own filler ignored the isolation rules in the .kicad_dru here (2027-01-01: GND
poured 0.1 mm from mains). Save the result under the project's board name and let kicad-cli fill it with the rules:
  kicad-cli pcb drc --refill-zones --save-board --schematic-parity --severity-all rf-power-monitor-rev2.1.kicad_pcb
usage (from kicad/): python3 tools/vsys_ovp_route.py in.kicad_pcb out.kicad_pcb
"""
import csv, sys, uuid
import pcbnew
SRC, DST = sys.argv[1:3]
b = pcbnew.LoadBoard(SRC)
MM = pcbnew.FromMM
V = lambda x, y: pcbnew.VECTOR2I(MM(x + 100), MM(y + 100))
P = lambda v: (round(pcbnew.ToMM(v.x) - 100, 2), round(pcbnew.ToMM(v.y) - 100, 2))
fp = b.FindFootprintByReference
F, B = pcbnew.F_Cu, pcbnew.B_Cu


def text(t, x, y):
    t.SetLayer(pcbnew.F_SilkS); t.SetVisible(True)
    t.SetTextSize(pcbnew.VECTOR2I(MM(.8), MM(.8))); t.SetTextThickness(MM(.15))
    t.SetTextAngleDegrees(0); t.SetPosition(V(x, y))


text(fp("U9").Reference(), 50.2, 25.9)
text(fp("R45").Reference(), 47.6, 24.6)
text(fp("R44").Reference(), 51.9, 25.0)
fp("R6").Reference().SetVisible(False)      # no free spot beside U9; hidden with the user's OK (2027-01-01)
moved = [d for d in b.GetDrawings() if d.GetClass() == "PCB_TEXT" and d.GetText() == "+3V3" and P(d.GetPosition())[0] < 64]
assert len(moved) == 1, [P(d.GetPosition()) for d in moved]
moved[0].SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT); moved[0].SetPosition(V(64.8, 31.5))  # TP3's label: was beside TP15
t = pcbnew.PCB_TEXT(b); t.SetText("PROT"); b.Add(t); text(t, 60.6, 32.7)

bom = {r["ref"]: r for r in csv.DictReader(open("../design/bom.csv", encoding="utf-8"))}
for r in ("U9", "D107", "C46", "C47", "R44", "R45", "R46"):   # the fields the other parts carry
    for name, val in (("MPN", bom[r]["mpn"]), ("LCSC", bom[r]["lcsc"])):
        fp(r).SetField(name, val); fp(r).GetField(name).SetVisible(False)
# Pin 1 dot of U9, with the ID pin1_dots.py would give it
d = pcbnew.PCB_SHAPE(b); d.SetShape(pcbnew.SHAPE_T_CIRCLE); d.SetLayer(pcbnew.F_SilkS)
d.SetCenter(V(51.45, 28.4)); d.SetEnd(V(51.7, 28.4)); d.SetFilled(True); d.SetWidth(MM(.1))
d.SetUuidDirect(pcbnew.KIID(str(uuid.uuid5(uuid.UUID("2b9c6f1e-7d4a-4c3b-9a51-0e8d2f6c1a77"), "U9")))); b.Add(d)

for k in b.GetTracks():
    if k.GetNetname() != "VSYS" or k.GetClass() != "PCB_TRACK":
        continue
    ends = (P(k.GetStart()), P(k.GetEnd()))
    if set(ends) == {(78.2, 33.8), (62.0, 33.8)}:       # the USB line from D1 now ends at its via
        k.SetStart(V(78.2, 33.8)); k.SetEnd(V(65, 33.8))
    elif all(38.8 <= q[0] <= 42.2 for q in ends):       # module output to C1: 0.4 -> 0.6 mm
        k.SetWidth(MM(.6))
TRACKS = [  # net, layer, width, points
    # module output to D107 and C1
    ("VSYS", F, .6, [(38.84, 29.69), (40.2, 30.7)]),
    ("VSYS", F, .6, [(42.2, 30.8), (42.2, 33.9), (43.2, 34.9), (44.3, 35.8)]),
    # C2 to U9
    ("VSYS", F, .6, [(45.8, 28.95), (47.4, 28.95)]),
    ("VSYS", F, .4, [(47.4, 28.95), (47.7, 28.78), (48.45, 28.78), (48.725, 28.5)]),
    ("VSYS", F, .2, [(47.89, 25.6), (47.89, 26.5), (48.25, 26.86), (48.25, 28.7)]),
    # USB line from D1 to the same side of U9, and R46
    ("VSYS", B, .4, [(65, 33.8), (65, 37)]),
    ("VSYS", F, .4, [(65, 37), (64.7, 37.3), (50.3, 37.3), (49.2, 36.2), (48.7, 36.2)]),
    ("VSYS", B, .4, [(48.7, 36.2), (47, 36.2)]),
    ("VSYS", F, .4, [(47, 36.2), (44.3, 36.2)]),
    ("VSYS", F, .4, [(52.04, 37.3), (52.04, 40.2)]),
    ("/5V_PROT", F, .4, [(50.675, 28.5), (50.8, 28.5), (51.9, 29.6), (52.363, 30.05)]),
    ("/5V_PROT", F, .6, [(59.6, 31.4), (59.8, 31.2), (59.8, 30.6), (60.55, 29.85), (60.55, 29.6)]),
    ("/5V_PROT", F, .4, [(59.6, 31.4), (59.8, 31.6)]),
    ("/OVP_ILIM", F, .2, [(50.675, 27.85), (51.0, 27.85), (51.7, 27.15), (51.7, 27.01)]),
    ("/OVP_EN", F, .2, [(48.91, 25.6), (48.91, 27.0), (48.725, 27.2)]),
    ("GND", F, .4, [(47.1, 26.7), (47.7, 27.3), (47.7, 27.82)]),
    ("GND", F, .4, [(52.6, 28.4), (52.1, 27.9)]),
    ("GND", F, .3, [(48.725, 27.85), (49.7, 27.85)]),
    ("GND", F, .4, [(50.4, 26.4), (49.7, 26.5), (49.7, 27.85)]),
    ("GND", F, .6, [(62.45, 29.6), (63.5, 29.6)]),
    ("GND", F, .8, [(44.3, 39.8), (44.3, 41.6)]),
    ("GND", F, .6, [(43.8, 41.6), (44.8, 41.6)]),
    ("GND", F, .4, [(54.96, 40.2), (56.6, 40.2)]),
]
VIAS = [("VSYS", p) for p in [(65, 33.8), (65, 37), (48.7, 36.2), (47, 36.2)]]
VIAS += [("GND", p) for p in [(49.7, 26.5), (50.4, 26.4), (63.5, 29.6), (43.8, 41.6), (44.8, 41.6), (56.6, 40.2)]]
for net, layer, w, pts in TRACKS:
    for a, e in zip(pts, pts[1:]):
        k = pcbnew.PCB_TRACK(b); k.SetLayer(layer); k.SetWidth(MM(w)); k.SetStart(V(*a)); k.SetEnd(V(*e))
        k.SetNet(b.FindNet(net)); b.Add(k)
for net, p in VIAS:
    k = pcbnew.PCB_VIA(b); k.SetPosition(V(*p)); k.SetWidth(MM(.6)); k.SetDrill(MM(.3)); k.SetNet(b.FindNet(net)); b.Add(k)
b.Save(DST)
print("routed; the zones are NOT refilled yet")
