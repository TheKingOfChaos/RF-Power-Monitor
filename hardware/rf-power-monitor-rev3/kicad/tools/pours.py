"""Pours step for rev 3 (done offline with pcbnew; the live landing through the bridge timed out at routing).

1. The logic planes (GND In1, +3V3 In2) are cut back 2 mm from every cable-side (PoE net class)
   pad, track and via on the outer layers, so logic copper keeps the 2 mm barrier in 3D, not only in-plane.
2. The outer GND pour (spec.pours[0]: F.Cu + B.Cu, thermal 0.3/0.35) is added on the board outline
   inset 0.3 mm, with the same cut-back.
3. Every zone is filled. Net-class rules in the .kicad_dru keep 6.5 mm from mains and 2 mm from PoE.
"""
import pcbnew, sys
f = sys.argv[1] if len(sys.argv) > 1 else 'rf-power-monitor-rev3.kicad_pcb'
b = pcbnew.LoadBoard(f)
mm = lambda v: int(round(v * 1e6))
nc = {str(n): ni.GetNetClassName() for n, ni in b.GetNetsByName().items()}
K = pcbnew.SHAPE_POLY_SET()
for t in b.GetTracks():
    if nc.get(t.GetNetname()) == 'PoE' and (t.Type() == pcbnew.PCB_VIA_T or t.GetLayer() in (pcbnew.F_Cu, pcbnew.B_Cu)):
        t.TransformShapeToPolygon(K, pcbnew.F_Cu if t.Type() == pcbnew.PCB_VIA_T else t.GetLayer(), mm(2.0), 20000, pcbnew.ERROR_OUTSIDE)
for fp in b.GetFootprints():
    for p in fp.Pads():
        if nc.get(p.GetNetname()) == 'PoE':
            p.TransformShapeToPolygon(K, pcbnew.F_Cu if p.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu, mm(2.0), 20000, pcbnew.ERROR_OUTSIDE)
K.Simplify()
gnd_in1 = [z for z in b.Zones() if z.GetNetname() == 'GND' and z.GetLayer() == pcbnew.In1_Cu][0]
board_outline = gnd_in1.Outline().CloneDropTriangulation()   # board outline inset 0.3 mm, before any cut
for z in list(b.Zones()):
    if z.GetNetname() == 'GND' and z.GetLayerSet().Contains(pcbnew.F_Cu):
        b.Remove(z)   # rerun: replace our own outer pour
for z in b.Zones():
    if z.GetNetname() in ('GND', '+3V3') and z.GetLayer() in (pcbnew.In1_Cu, pcbnew.In2_Cu):
        o = z.Outline(); o.RemoveAllContours(); o.Append(board_outline); o.BooleanSubtract(K); o.Simplify()
z = pcbnew.ZONE(b)
ls = pcbnew.LSET(); ls.AddLayer(pcbnew.F_Cu); ls.AddLayer(pcbnew.B_Cu); z.SetLayerSet(ls)
z.SetNet(b.FindNet('GND'))
z.SetZoneName('GND pour, outer layers (cut back 2 mm from the cable side; rules keep 6.5 mm off mains)')
z.SetAssignedPriority(0)
z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
z.SetThermalReliefGap(mm(0.3)); z.SetThermalReliefSpokeWidth(mm(0.35))
z.SetLocalClearance(mm(0.1)); z.SetMinThickness(mm(0.25))
o = z.Outline(); o.Append(board_outline); o.BooleanSubtract(K); o.Simplify()
b.Add(z)
pcbnew.ZONE_FILLER(b).Fill(list(b.Zones()))
b.Save(f)
c = pcbnew.LoadBoard(f); c.BuildConnectivity()
for zz in c.Zones():
    print(zz.GetNetname(), [c.GetLayerName(l) for l in zz.GetLayerSet().Seq()], 'filled mm2',
          {c.GetLayerName(l): round(zz.GetFilledPolysList(l).Area() / 1e12) for l in zz.GetLayerSet().Seq()})
print('unconnected', c.GetConnectivity().GetUnconnectedCount(False))
