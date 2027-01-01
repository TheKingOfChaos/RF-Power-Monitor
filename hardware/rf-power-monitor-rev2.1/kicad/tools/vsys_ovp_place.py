#!/usr/bin/env python3
"""One-shot: places the VSYS overvoltage protection (U9, D107, C46, C47, R44, R45, TP15) and the load resistor R46 on the routed board
copied from rev 2, moves U1 and C3 to the net 5V_PROT and removes the VSYS copper that U9 replaces. Does not route.
usage (from kicad/): python3 tools/vsys_ovp_place.py in.kicad_pcb out.kicad_pcb
"""
import re, sys
import pcbnew
SRC, DST = sys.argv[1:3]
FP = "/usr/share/kicad/footprints"
b = pcbnew.LoadBoard(SRC)
if b.FindFootprintByReference("U9"):
    raise SystemExit("U9 is already on the board")
sch = open("rf-power-monitor-rev2.1.kicad_sch", encoding="utf-8").read()
V = lambda x, y: pcbnew.VECTOR2I(pcbnew.FromMM(x + 100), pcbnew.FromMM(y + 100))
P = lambda v: (round(pcbnew.ToMM(v.x) - 100, 2), round(pcbnew.ToMM(v.y) - 100, 2))


def net(name):
    n = b.FindNet(name)
    if n is None:
        n = pcbnew.NETINFO_ITEM(b, name)
        b.Add(n)
    return n


def sym_uuid(ref):
    i = sch.index(f'(property "Reference" "{ref}"')
    st = max(sch.rfind("(symbol (lib_id", 0, i), sch.rfind("(symbol\n", 0, i))
    return re.search(r'\(uuid "([^"]+)"\)', sch[st:i]).group(1)


PROT = "/5V_PROT"
PCM = "PCM_rf-power-monitor-rev2"
LOCAL = {"RFPM_Rev2": "lib/RFPM_Rev2.pretty", PCM: "lib/pcm/footprints/rf-power-monitor-rev2.pretty"}
PARTS = [  # ref, library, footprint, value, x, y, angle, nets, reference text (x, y)
    ("U9", "RFPM_Rev2", "DRV0006A_WSON-6-1EP_2x2mm_P0.65mm", "TPS25200DRVR", 49.7, 27.85, 180,
     {"1": PROT, "2": "/OVP_ILIM", "4": "/OVP_EN", "5": "GND", "6": "VSYS", "7": "GND"}, (49.9, 25.9)),
    ("C46", PCM, "C_0402_1005Metric", "100nF", 47.7, 28.3, 90, {"1": "VSYS", "2": "GND"}, None),
    ("R45", "Resistor_SMD", "R_0402_1005Metric", "300k", 48.4, 25.6, 0, {"1": "VSYS", "2": "/OVP_EN"}, None),
    ("R44", "Resistor_SMD", "R_0402_1005Metric", "150k", 51.7, 26.5, 90, {"1": "/OVP_ILIM", "2": "GND"}, None),
    ("C47", PCM, "CL21A226MAQNNNE", "22uF", 61.5, 29.6, 0, {"1": PROT, "2": "GND"}, (61.5, 27.9)),
    ("D107", "Diode_SMD", "D_SMA", "SMAJ6.0A", 44.3, 37.8, 270, {"1": "VSYS", "2": "GND"}, (44.3, 43.2)),
    ("R46", "Resistor_SMD", "R_1206_3216Metric", "150R 1206", 53.5, 40.2, 0, {"1": "VSYS", "2": "GND"}, (53.5, 42.0)),
]
for ref, lib, name, value, x, y, ang, pads, label in PARTS:
    f = pcbnew.FootprintLoad(LOCAL.get(lib, f"{FP}/{lib}.pretty"), name)
    f.SetFPID(pcbnew.LIB_ID(lib, name))
    f.SetReference(ref); f.SetValue(value)
    b.Add(f)
    f.SetPosition(V(x, y)); f.SetOrientationDegrees(ang)
    f.SetPath(pcbnew.KIID_PATH("/" + sym_uuid(ref)))
    for p in f.Pads():
        if p.GetNumber() in pads:
            p.SetNet(net(pads[p.GetNumber()]))
    t = f.Reference()
    t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(.8), pcbnew.FromMM(.8))); t.SetTextThickness(pcbnew.FromMM(.15))
    t.SetVisible(True)
    f.Value().SetVisible(False)
    if label:
        t.SetPosition(V(*label)); t.SetTextAngleDegrees(0)
    else:
        t.SetLayer(pcbnew.F_Fab)
src = b.FindFootprintByReference("TP2")
f = src.Duplicate(False) if src.Duplicate.__doc__ and "addToParentGroup" in src.Duplicate.__doc__ else src.Duplicate()
f = f.Cast() if hasattr(f, "Cast") else f
f.SetReference("TP15"); b.Add(f); f.SetPosition(V(59.8, 31.6)); f.SetPath(pcbnew.KIID_PATH("/" + sym_uuid("TP15")))
for p in f.Pads():
    p.SetNet(net(PROT))
for ref, pins in (("U1", ("1", "4")), ("C3", ("1",))):
    for p in b.FindFootprintByReference(ref).Pads():
        if p.GetNumber() in pins:
            p.SetNet(net(PROT))
# U9 now carries the current from C1/C2 to U1, and the USB line from D1 must join VSYS before U9
CUT = {"VSYS": [((50.6, 29.3), (51.6, 30.3)), ((45.5, 29.3), (50.6, 29.3)), ((62.0, 33.8), (59.6, 31.4))],
       "GND": [((47.1, 26.7), (50.9, 26.7)), ((50.9, 26.7), (52.6, 28.4))]}
gone = []
for t in list(b.GetTracks()):
    a, e, n = P(t.GetStart()), P(t.GetEnd()), t.GetNetname()
    if n in CUT and ((a, e) in CUT[n] or (e, a) in CUT[n]):
        gone.append(t)
    elif n == "VSYS" and t.GetLayer() == pcbnew.F_Cu and all(51.5 <= q[0] <= 59.7 and 29 <= q[1] <= 32.1 for q in (a, e)):
        t.SetNet(net(PROT))
assert len(gone) == 5, len(gone)
for t in gone:
    b.Delete(t)
b.Save(DST)
OLD = "${KICAD10_3RD_PARTY}/3dmodels/inc_adom_wiki_thekingofchaos_rf-power-monitor-rev2/"
text = open(DST, encoding="utf-8").read()     # the library's models are kept in the project
open(DST, "w", encoding="utf-8", newline="\n").write(text.replace(OLD, "${KIPRJMOD}/lib/pcm/3dmodels/"))
print("placed", len(PARTS) + 1, "parts")
