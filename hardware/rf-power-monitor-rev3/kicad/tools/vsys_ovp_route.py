#!/usr/bin/env python3
"""One-shot, after vsys_ovp_place.py: final positions and labels of the VSYS overvoltage protection, its routing
and its vias; then refills every zone.
usage (from kicad/): python3 tools/vsys_ovp_route.py in.kicad_pcb out.kicad_pcb [--nofill]
then: python3 tools/cathode_bars.py out.kicad_pcb
"""
import csv, sys, uuid
import pcbnew
SRC, DST = sys.argv[1:3]
b = pcbnew.LoadBoard(SRC)
MM = pcbnew.FromMM
V = lambda x, y: pcbnew.VECTOR2I(MM(x + 100), MM(y + 100))
P = lambda v: (round(pcbnew.ToMM(v.x) - 100, 2), round(pcbnew.ToMM(v.y) - 100, 2))
fp = b.FindFootprintByReference


def text(t, x, y, size=.8):
    t.SetLayer(pcbnew.F_SilkS); t.SetVisible(True)
    t.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size))); t.SetTextThickness(MM(.15 if size >= .8 else .12))
    t.SetTextAngleDegrees(0); t.SetPosition(V(x, y))


fp("R45").SetPosition(V(48.4, 25.6))
fp("TP29").SetPosition(V(59.8, 31.6))
text(fp("U9").Reference(), 50.2, 25.9)
text(fp("R45").Reference(), 47.6, 24.6)
text(fp("R44").Reference(), 51.9, 25.0)
for r in ("R6", "R111"):            # no free spot beside U9 and C46; hidden with the user's OK
    fp(r).Reference().SetVisible(False)
t = pcbnew.PCB_TEXT(b); t.SetText("PROT"); b.Add(t)
t.SetLayer(pcbnew.F_SilkS); t.SetTextSize(pcbnew.VECTOR2I(MM(.8), MM(.8))); t.SetTextThickness(MM(.15))
t.SetPosition(V(61.2, 32.6))

bom = {r["ref"]: r for r in csv.DictReader(open("../design/bom.csv", encoding="utf-8"))}
for r in ("U9", "D107", "C46", "C47", "R44", "R45"):   # the fields the other parts carry
    for name, val in (("MPN", bom[r]["mpn"]), ("LCSC", bom[r]["lcsc"])):
        fp(r).SetField(name, val); fp(r).GetField(name).SetVisible(False)
# Pin 1 dot of U9, with the ID pin1_dots.py would give it
d = pcbnew.PCB_SHAPE(b); d.SetShape(pcbnew.SHAPE_T_CIRCLE); d.SetLayer(pcbnew.F_SilkS)
d.SetCenter(V(51.45, 28.4)); d.SetEnd(V(51.7, 28.4)); d.SetFilled(True); d.SetWidth(MM(.1))
d.SetUuidDirect(pcbnew.KIID(str(uuid.uuid5(uuid.UUID("2b9c6f1e-7d4a-4c3b-9a51-0e8d2f6c1a77"), "U9")))); b.Add(d)
F, B = pcbnew.F_Cu, pcbnew.B_Cu
for k in b.GetTracks():             # the trunk from D1 now ends at its first via
    if k.GetNetname() == "VSYS" and k.GetLayer() == F and {P(k.GetStart()), P(k.GetEnd())} == {(78.2, 33.8), (62.0, 33.8)}:
        k.SetStart(V(78.2, 33.8)); k.SetEnd(V(64.0, 33.8))
# The link from the PoE output to C1 now carries all of U9's input current: 0.4 -> 0.6 mm
wide = [k for k in b.GetTracks() if k.GetNetname() == "VSYS" and k.GetClass() == "PCB_TRACK" and k.GetWidth() < MM(.6)
        and all(42 <= q[0] <= 46.7 and 30.4 <= q[1] <= 38.8 for q in (P(k.GetStart()), P(k.GetEnd())))
        and (43.49, 36.0) not in (P(k.GetStart()), P(k.GetEnd()))]
assert len(wide) >= 4, len(wide)
for k in wide:
    print("0.6 mm:", b.GetLayerName(k.GetLayer()), P(k.GetStart()), P(k.GetEnd()))
    k.SetWidth(MM(.6))
TRACKS = [  # net, layer, width, points
    ("VSYS", F, .6, [(45.8, 28.95), (47.4, 28.95)]),
    ("VSYS", F, .4, [(47.4, 28.95), (47.7, 28.78), (48.45, 28.78), (48.725, 28.5)]),
    ("VSYS", F, .2, [(47.89, 25.6), (47.89, 26.5), (48.25, 26.86), (48.25, 28.7)]),
    ("VSYS", F, .6, [(64, 36.3), (63.2, 37.1), (59.3, 37.1), (58.8, 37.6), (57, 37.6), (54.2, 40.4), (53, 41)]),
    ("VSYS", F, .6, [(65, 36.3), (64, 36.3)]),
    ("VSYS", B, .6, [(64, 33.8), (64, 36.3)]),
    ("VSYS", B, .6, [(65, 33.8), (65, 36.3)]),
    ("VSYS", F, .6, [(53, 41), (52.5, 40.5), (50.6, 40.5), (50.6, 39.7)]),
    ("VSYS", B, .6, [(50.6, 39.7), (49.9, 38.7), (49.1, 38.7)]),
    ("VSYS", B, .6, [(50.6, 40.5), (49.9, 39.5), (49.1, 39.5)]),
    ("VSYS", F, .6, [(49.1, 39.5), (49.1, 38.7), (46.6, 38.688)]),
    ("/5V_PROT", F, .4, [(50.675, 28.5), (50.8, 28.5), (51.9, 29.6), (52.363, 30.05)]),
    ("/5V_PROT", F, .6, [(59.6, 31.4), (59.8, 31.2), (59.8, 30.6), (60.55, 29.85), (60.55, 29.6)]),
    ("/5V_PROT", F, .4, [(59.6, 31.4), (59.8, 31.6)]),
    ("/OVP_ILIM", F, .2, [(50.675, 27.85), (51.0, 27.85), (51.7, 27.15), (51.7, 27.01)]),
    ("/OVP_EN", F, .2, [(48.91, 25.6), (48.91, 27.0), (48.725, 27.2)]),
    ("GND", F, .4, [(47.1, 26.7), (47.7, 27.3), (47.7, 27.82)]),
    ("GND", F, .4, [(52.6, 28.4), (52.1, 27.9)]),
    ("GND", F, .3, [(48.725, 27.85), (49.7, 27.85)]),
    ("GND", F, .4, [(49.7, 26.5), (49.7, 27.85), (49.7, 29.1), (49.3, 29.4)]),
    ("GND", F, .6, [(62.45, 29.6), (63.5, 29.6)]),
    ("GND", F, .8, [(57, 41), (58.7, 41)]),
    ("GND", F, .6, [(58.7, 40.5), (58.7, 41.5)]),
]
VIAS = [("VSYS", p) for p in [(64, 33.8), (65, 33.8), (64, 36.3), (65, 36.3), (50.6, 39.7), (50.6, 40.5), (49.1, 38.7), (49.1, 39.5)]]
VIAS += [("GND", p) for p in [(49.7, 26.5), (49.2, 29.4), (63.5, 29.6), (58.7, 40.5), (58.7, 41.5)]]
for net, layer, w, pts in TRACKS:
    for a, e in zip(pts, pts[1:]):
        k = pcbnew.PCB_TRACK(b); k.SetLayer(layer); k.SetWidth(MM(w)); k.SetStart(V(*a)); k.SetEnd(V(*e))
        k.SetNet(b.FindNet(net)); b.Add(k)
for net, p in VIAS:
    k = pcbnew.PCB_VIA(b); k.SetPosition(V(*p)); k.SetWidth(MM(.6)); k.SetDrill(MM(.3)); k.SetNet(b.FindNet(net)); b.Add(k)
if "--nofill" not in sys.argv:
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
b.Save(DST)
print("routed")
