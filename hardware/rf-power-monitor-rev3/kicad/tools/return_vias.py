"""Ground return vias beside logic-side signal layer changes (AI Flow finish: return-path via missing).

usage: return_vias.py <board> <transitions.txt> [--dry]
transitions.txt: one "net x y" per line (from the finish report). Cable-side nets (PoE/MDI net class) are
skipped on purpose: no GND belongs near them. For each layer change with no GND via within 2.5 mm a
0.6/0.3 mm GND via is placed at the nearest spot that clears every other net's track, via and pad by 0.2 mm
(holes 0.25 mm apart), keeps 2.1 mm from PoE and 6.6 mm from mains copper, stays 0.5 mm inside the edge,
sits inside the filled In1.Cu GND plane and clears visible silkscreen text by 0.1 mm. Zones are refilled afterwards.
"""
import pcbnew, sys, math
brd, tf = sys.argv[1], sys.argv[2]; dry = '--dry' in sys.argv
b = pcbnew.LoadBoard(brd); MM = 1e6
nc = {str(n): ni.GetNetClassName() for n, ni in b.GetNetsByName().items()}
gnd = b.FindNet('GND')
VIA_D, DRILL, CLR, H2H, REACH = 0.6, 0.3, 0.2, 0.25, 2.5
in1 = [z for z in b.Zones() if z.GetNetname() == 'GND' and z.GetLayer() == pcbnew.In1_Cu][0].GetFilledPolysList(pcbnew.In1_Cu)
eb = b.GetBoardEdgesBoundingBox(); edge = (eb.GetX()/MM, eb.GetY()/MM, eb.GetRight()/MM, eb.GetBottom()/MM)
segs, circles, boxes = [], [], []   # (net, ...)
for t in b.GetTracks():
    if t.Type() == pcbnew.PCB_VIA_T:
        p = t.GetPosition(); circles.append((t.GetNetname(), p.x/MM, p.y/MM, t.GetWidth(pcbnew.F_Cu)/2/MM, t.GetDrillValue()/2/MM))
    else:
        s, e = t.GetStart(), t.GetEnd(); segs.append((t.GetNetname(), s.x/MM, s.y/MM, e.x/MM, e.y/MM, t.GetWidth()/2/MM))
for fp in b.GetFootprints():
    for p in fp.Pads():
        bb = p.GetBoundingBox(); hole = p.GetDrillSize().x/2/MM if p.HasHole() else 0
        boxes.append((p.GetNetname(), bb.GetX()/MM, bb.GetY()/MM, bb.GetRight()/MM, bb.GetBottom()/MM, hole, p.GetPosition().x/MM, p.GetPosition().y/MM))
silk = []   # visible silkscreen text boxes: a via under a label makes the silkscreen audit flag it
for fp in b.GetFootprints():
    for t in (fp.Reference(), fp.Value()):
        if t.IsVisible() and t.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
            bb = t.GetBoundingBox(); silk.append((bb.GetX()/MM, bb.GetY()/MM, bb.GetRight()/MM, bb.GetBottom()/MM))
for d in b.GetDrawings():
    if d.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS) and isinstance(d, pcbnew.PCB_TEXT):
        bb = d.GetBoundingBox(); silk.append((bb.GetX()/MM, bb.GetY()/MM, bb.GetRight()/MM, bb.GetBottom()/MM))
def dseg(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1; L = dx*dx + dy*dy
    u = 0 if L == 0 else max(0, min(1, ((px - x1)*dx + (py - y1)*dy) / L))
    return math.hypot(px - x1 - u*dx, py - y1 - u*dy)
def dbox(px, py, x0, y0, x1, y1): return math.hypot(max(x0 - px, 0, px - x1), max(y0 - py, 0, py - y1))
def need(net):
    c = nc.get(net, '')
    if net == 'GND': return None
    if c == 'PoE' or net.startswith('/POE') or net.startswith('/MDI') or net.startswith('/BS') or net == 'CHASSIS': return 2.1
    if c == 'Mains': return 6.6
    return CLR
def ok(x, y):
    r = VIA_D / 2
    if not (edge[0] + 0.5 + r < x < edge[2] - 0.5 - r and edge[1] + 0.5 + r < y < edge[3] - 0.5 - r): return False
    if not in1.Contains(pcbnew.VECTOR2I(int(x*MM), int(y*MM))) or in1.Contains(pcbnew.VECTOR2I(int(x*MM), int(y*MM))) is False: return False
    if any(dbox(x, y, *sb) < r + 0.1 for sb in silk): return False
    for (n, x1, y1, x2, y2, w) in segs:
        c = need(n)
        if c is not None and dseg(x, y, x1, y1, x2, y2) - w - r < c: return False
    for (n, cx, cy, cr, dr) in circles:
        d = math.hypot(x - cx, y - cy)
        if d - dr - DRILL/2 < H2H: return False
        c = need(n)
        if c is not None and d - cr - r < c: return False
    for (n, x0, y0, x1, y1, hole, hx, hy) in boxes:
        if hole and math.hypot(x - hx, y - hy) - hole - DRILL/2 < H2H: return False
        c = need(n)
        if c is not None and dbox(x, y, x0, y0, x1, y1) - r < c: return False
    return True
added, skipped, failed = [], [], []
for line in open(tf):
    parts = line.split()
    if len(parts) < 3: continue
    net, tx, ty = parts[0], float(parts[1]), float(parts[2])
    if need(net) != CLR: skipped.append(net); continue
    if any(n == 'GND' and math.hypot(cx - tx, cy - ty) <= REACH for (n, cx, cy, cr, dr) in circles): continue
    spot = None
    for ring in range(5, int(REACH * 10) - 1):
        rr = ring / 10; n = max(8, int(2 * math.pi * rr / 0.1))
        for k in range(n):
            x, y = tx + rr * math.cos(2 * math.pi * k / n), ty + rr * math.sin(2 * math.pi * k / n)
            if ok(x, y): spot = (round(x, 2), round(y, 2)); break
        if spot: break
    if not spot: failed.append((net, tx, ty)); continue
    v = pcbnew.PCB_VIA(b); v.SetPosition(pcbnew.VECTOR2I(int(spot[0]*MM), int(spot[1]*MM)))
    v.SetWidth(int(VIA_D*MM)); v.SetDrill(int(DRILL*MM)); v.SetNet(gnd); v.SetViaType(pcbnew.VIATYPE_THROUGH)
    b.Add(v); circles.append(('GND', spot[0], spot[1], VIA_D/2, DRILL/2)); added.append((net, tx, ty, spot))
print('skipped cable-side:', len(skipped))
for a in added: print('via for', a[0], 'at', a[3], 'from', (a[1], a[2]))
for f in failed: print('NO SPOT', *f)
if not dry:
    pcbnew.ZONE_FILLER(b).Fill(list(b.Zones())); b.Save(brd); print('saved,', len(added), 'vias')
