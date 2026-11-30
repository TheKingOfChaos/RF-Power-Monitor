"""Move colliding silkscreen labels to the nearest free spot (AI Flow silkscreen-audit collisions).

usage: silk_fix.py <board> <audit.json> [--dry]
Obstacles: pads and vias (both sides for drilled ones), other footprints' courtyards on the same side,
other silkscreen text and graphics on the same layer, the board edge. A reference slides (spiral, up to
4 mm, full 0.8 mm size), then tries 90 degrees turned; more than 1.5 mm from its part it gets a 0.12 mm leader
that must clear pads, vias and silk. Free text takes the nearest free spot on its side (85 % size as a fallback); a label that finds no spot is reported and left alone.
"""
import pcbnew, json, sys, math
brd, audit = sys.argv[1], sys.argv[2]
dry = '--dry' in sys.argv
RMAX = int(float(next((x.split('=')[1] for x in sys.argv if x.startswith('--reach=')), '4')) * 10)
b = pcbnew.LoadBoard(brd)
a = json.load(open(audit))
bad = sorted({c['mark'] for c in a['collisions']})
MM = 1e6
def R(bb, m=0.0): return (bb.GetX()/MM - m, bb.GetY()/MM - m, bb.GetRight()/MM + m, bb.GetBottom()/MM + m)
def hit(r, s): return not (r[2] <= s[0] or s[2] <= r[0] or r[3] <= s[1] or s[3] <= r[1])
edge = R(b.GetBoardEdgesBoundingBox())
# find the text objects for the marks
items = {}
for fp in b.GetFootprints():
    items[fp.GetReference() + '-reference'] = (fp.Reference(), fp)
for d in b.GetDrawings():
    if isinstance(d, pcbnew.PCB_TEXT):
        items['text:' + d.GetText()] = (d, None)
def fab_box(fp, side_f):
    lay = pcbnew.F_Fab if side_f else pcbnew.B_Fab
    bb = None
    for g in fp.GraphicalItems():
        if g.GetLayer() == lay and not isinstance(g, pcbnew.PCB_TEXT):
            r = R(g.GetBoundingBox())
            bb = r if bb is None else (min(bb[0], r[0]), min(bb[1], r[1]), max(bb[2], r[2]), max(bb[3], r[3]))
    if bb is None:
        cy = fp.GetCourtyard(pcbnew.F_CrtYd if side_f else pcbnew.B_CrtYd)
        if cy.OutlineCount(): bb = R(cy.BBox())
    return bb
def obstacles(layer, own_fp, own_txt):
    """Obstacles as the audit builds them: pads +0.05 mm, part bodies (F.Fab hull, else courtyard), vias, silk."""
    side_f = layer == pcbnew.F_SilkS
    obs = []
    for fp in b.GetFootprints():
        for p in fp.Pads():
            if p.IsOnLayer(pcbnew.F_Cu if side_f else pcbnew.B_Cu) or p.HasHole():
                obs.append(R(p.GetBoundingBox(), 0.05))
        if fp is not own_fp and (fp.IsFlipped() != side_f):
            fb = fab_box(fp, side_f)
            if fb: obs.append(fb)
        for g in fp.GraphicalItems():
            if g.GetLayer() == layer and not isinstance(g, pcbnew.PCB_TEXT): obs.append(R(g.GetBoundingBox(), 0.05))
        for t in (fp.Reference(), fp.Value()):
            if t is not own_txt and t.IsVisible() and t.GetLayer() == layer: obs.append(R(t.GetBoundingBox(), 0.05))
    for t in b.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T: obs.append(R(t.GetBoundingBox()))
    for d in b.GetDrawings():
        if d is own_txt or d.GetLayer() != layer: continue
        obs.append(R(d.GetBoundingBox(), 0.05))
    return obs
moved, failed = [], []
leaders = []
def seg_clear(p, q, obs, skip):
    n = max(2, int(math.dist(p, q) / 0.05))
    for i in range(n + 1):
        x = p[0] + (q[0] - p[0]) * i / n; y = p[1] + (q[1] - p[1]) * i / n
        for o in obs:
            if o is skip: continue
            if o[0] - 0.06 <= x <= o[2] + 0.06 and o[1] - 0.06 <= y <= o[3] + 0.06: return False
    return True
def nearest_on_box(bx, pt):
    return (min(max(pt[0], bx[0]), bx[2]), min(max(pt[1], bx[1]), bx[3]))
for m in bad:
    if m not in items: failed.append((m, 'not found')); continue
    t, fp = items[m]
    layer = t.GetLayer(); obs = obstacles(layer, fp, t)
    side_f = layer == pcbnew.F_SilkS
    body = fab_box(fp, side_f) if fp else None
    own = [R(p.GetBoundingBox(), 0.05) for p in fp.Pads()] if fp else []
    p0 = pcbnew.VECTOR2I(t.GetPosition()); a0 = pcbnew.EDA_ANGLE(t.GetTextAngle().AsDegrees(), pcbnew.DEGREES_T)   # copies: the getters return live references
    s0 = (t.GetTextWidth(), t.GetTextHeight(), t.GetTextThickness())
    is_ref = fp is not None
    def free():
        r = R(t.GetBoundingBox())
        if r[0] < edge[0] + 0.3 or r[1] < edge[1] + 0.3 or r[2] > edge[2] - 0.3 or r[3] > edge[3] - 0.3: return False
        return not any(hit(r, o) for o in obs)
    def leader_for():
        """a leader from the label to its part's body when the label is more than 1.5 mm away from it"""
        r = R(t.GetBoundingBox())
        c = ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
        q = nearest_on_box(body, c); p = nearest_on_box(r, q)
        gap = math.dist(p, q)
        if gap <= 1.5: return ()
        p = (p[0] + (q[0] - p[0]) * 0.15 / gap, p[1] + (q[1] - p[1]) * 0.15 / gap)   # 0.15 mm off the text
        if not seg_clear(p, q, obs + own, body): return None
        return (p, q)
    best = None
    if is_ref:
        for ang in (a0, a0 + pcbnew.EDA_ANGLE(90, pcbnew.DEGREES_T)):
            if best: break
            t.SetTextAngle(ang)
            for ring in range(0, RMAX + 1):
                rr = ring * 0.1; n = max(1, int(2 * math.pi * rr / 0.1))
                for k in range(n):
                    th = 2 * math.pi * k / n
                    t.SetPosition(pcbnew.VECTOR2I(int(p0.x + rr * math.cos(th) * MM), int(p0.y + rr * math.sin(th) * MM)))
                    if free():
                        ld = leader_for() if body else ()
                        if ld is not None: best = (rr, ang.AsDegrees(), 1.0, ld); break
                if best: break
    else:
        cands = []
        for sc in (1.0, 0.85):
            t.SetTextSize(pcbnew.VECTOR2I(int(s0[0] * sc), int(s0[1] * sc)))
            for gx in range(int(edge[0]), int(edge[2]) + 1):
                for gy in range(int(edge[1] * 2), int(edge[3] * 2) + 1):
                    t.SetPosition(pcbnew.VECTOR2I(int(gx * MM), int(gy / 2 * MM)))
                    if free(): cands.append((math.hypot(gx - p0.x / MM, gy / 2 - p0.y / MM) + (0 if sc == 1.0 else 30), gx, gy / 2, sc))
            if cands: break
        if cands:
            d, gx, gy, sc = min(cands)
            t.SetTextSize(pcbnew.VECTOR2I(int(s0[0] * sc), int(s0[1] * sc))); t.SetPosition(pcbnew.VECTOR2I(int(gx * MM), int(gy * MM)))
            best = (d, a0.AsDegrees(), sc, ())
    if best:
        moved.append((m, round(best[0], 1), best[1], best[2]))
        if best[3]:
            (px, py), (qx, qy) = best[3]
            ln = pcbnew.PCB_SHAPE(b); ln.SetShape(pcbnew.SHAPE_T_SEGMENT); ln.SetLayer(layer); ln.SetWidth(int(0.12 * MM))
            ln.SetStart(pcbnew.VECTOR2I(int(px * MM), int(py * MM))); ln.SetEnd(pcbnew.VECTOR2I(int(qx * MM), int(qy * MM)))
            b.Add(ln); leaders.append(m)
    else:
        t.SetPosition(p0); t.SetTextAngle(a0); t.SetTextSize(pcbnew.VECTOR2I(s0[0], s0[1])); failed.append((m, 'no free spot'))
print('leaders drawn for', leaders)
for x in moved: print('moved', x[0], x[1], 'mm, angle', x[2], 'scale', x[3])
for x in failed: print('LEFT', *x)
if not dry: b.Save(brd); print('saved')
