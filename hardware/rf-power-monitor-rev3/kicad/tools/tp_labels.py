"""Label every test point with its net, within 2 mm of its pad (AI Flow silkscreen rule for test points).

usage: tp_labels.py <board> [--dry]
The stranded labels (VSEC beside GND test point TP27, EROUT and ISNS moved too far) are removed; a test
point that already has a label naming its net (AI Flow's rule: anchored within half the pad + 2 mm, a part of
the net name counts) is kept; every other one gets its net name (then the short form without POE_/BUCK_/
SPI_/W_), 0.8 mm (JLCPCB), else 0.6 mm, at the nearest spot clear of pads, vias, bodies and other silk. A test point that finds no spot is reported and left unlabelled.
"""
import pcbnew, sys, math
sys.path.insert(0, __file__.rsplit('/', 1)[0])
brd = sys.argv[1]; dry = '--dry' in sys.argv
b = pcbnew.LoadBoard(brd); MM = 1e6
def R(bb, m=0.0): return (bb.GetX()/MM - m, bb.GetY()/MM - m, bb.GetRight()/MM + m, bb.GetBottom()/MM + m)
def hit(r, s): return not (r[2] <= s[0] or s[2] <= r[0] or r[3] <= s[1] or s[3] <= r[1])
edge = R(b.GetBoardEdgesBoundingBox())
tps = [f for f in b.GetFootprints() if f.GetReference().startswith('TP')]
names = {f.GetReference(): list(f.Pads())[0].GetNetname().lstrip('/') for f in tps}
STRANDED = {'VSEC', 'EROUT', 'ISNS'}   # VSEC sat beside GND test point TP27; EROUT/ISNS were moved too far from TP24/TP28
removed = []
for d in list(b.GetDrawings()):
    if isinstance(d, pcbnew.PCB_TEXT) and d.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS) and d.GetText() in STRANDED:
        removed.append(d.GetText()); b.Delete(d)
norm = lambda s: ''.join(c for c in s if c.isalnum()).upper()
def matches(label, net):
    l, n = norm(label), norm(net)
    return bool(l) and bool(n) and (l == n or (len(l) >= 2 and l in n) or (len(n) >= 2 and n in l))
refs = {f.GetReference() for f in b.GetFootprints()}
def near_texts(fp):
    """AI Flow's rule: visible silk texts on the test point's face anchored within half the pad's long side + 2 mm"""
    pad = list(fp.Pads())[0]; c = pad.GetPosition(); half = max(pad.GetSize().x, pad.GetSize().y) / 2 / MM
    face = pcbnew.B_SilkS if fp.IsFlipped() else pcbnew.F_SilkS
    out = []
    for d in b.GetDrawings():
        if isinstance(d, pcbnew.PCB_TEXT) and d.GetLayer() == face and d.GetText() not in refs:
            q = d.GetPosition()
            if math.hypot(q.x - c.x, q.y - c.y) / MM <= half + 2.0: out.append(d.GetText())
    return out
def short(net):
    for pre in ('POE_', 'BUCK_', 'SPI_', 'W_'):
        if net.startswith(pre): return net[len(pre):]
    return None
def fab_box(fp, side_f):
    lay = pcbnew.F_Fab if side_f else pcbnew.B_Fab; bb = None
    for g in fp.GraphicalItems():
        if g.GetLayer() == lay and not isinstance(g, pcbnew.PCB_TEXT):
            r = R(g.GetBoundingBox()); bb = r if bb is None else (min(bb[0], r[0]), min(bb[1], r[1]), max(bb[2], r[2]), max(bb[3], r[3]))
    return bb
def obstacles(layer):
    side_f = layer == pcbnew.F_SilkS; obs = []
    for fp in b.GetFootprints():
        for p in fp.Pads():
            if p.IsOnLayer(pcbnew.F_Cu if side_f else pcbnew.B_Cu) or p.HasHole(): obs.append(R(p.GetBoundingBox(), 0.05))
        if fp.IsFlipped() != side_f:
            fb = fab_box(fp, side_f)
            if fb and not fp.GetReference().startswith('TP'): obs.append(fb)
        for g in fp.GraphicalItems():
            if g.GetLayer() == layer and not isinstance(g, pcbnew.PCB_TEXT): obs.append(R(g.GetBoundingBox(), 0.05))
        for t in (fp.Reference(), fp.Value()):
            if t.IsVisible() and t.GetLayer() == layer: obs.append(R(t.GetBoundingBox(), 0.05))
    for t in b.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T: obs.append(R(t.GetBoundingBox()))
    for d in b.GetDrawings():
        if d.GetLayer() == layer: obs.append(R(d.GetBoundingBox(), 0.05))
    return obs
done, failed = [], []
skipped = []
for fp in sorted(tps, key=lambda f: f.GetReference()):
    if any(matches(x, names[fp.GetReference()]) for x in near_texts(fp)): skipped.append(fp.GetReference()); continue
    layer = pcbnew.B_SilkS if fp.IsFlipped() else pcbnew.F_SilkS
    pad = R(list(fp.Pads())[0].GetBoundingBox()); pc = ((pad[0] + pad[2]) / 2, (pad[1] + pad[3]) / 2)
    obs = obstacles(layer)
    t = pcbnew.PCB_TEXT(b); t.SetLayer(layer)
    if layer == pcbnew.B_SilkS: t.SetMirrored(True)
    half = max(list(fp.Pads())[0].GetSize().x, list(fp.Pads())[0].GetSize().y) / 2 / MM
    best = None
    texts = [names[fp.GetReference()]] + ([short(names[fp.GetReference()])] if short(names[fp.GetReference()]) else [])
    for txt, h in [(x, hh) for hh in (0.8, 0.6) for x in texts]:
        t.SetText(txt)
        t.SetTextSize(pcbnew.VECTOR2I(int(h * MM), int(h * MM))); t.SetTextThickness(int(0.15 * MM))
        for ang in (0, 90):
            t.SetTextAngle(pcbnew.EDA_ANGLE(ang, pcbnew.DEGREES_T))
            for ring in range(0, 41):
                rr = ring * 0.1; n = max(1, int(2 * math.pi * rr / 0.1))
                for k in range(n):
                    th = 2 * math.pi * k / n
                    t.SetPosition(pcbnew.VECTOR2I(int((pc[0] + rr * math.cos(th)) * MM), int((pc[1] + rr * math.sin(th)) * MM)))
                    r = R(t.GetBoundingBox())
                    gap = math.hypot(max(pad[0] - r[2], 0, r[0] - pad[2]), max(pad[1] - r[3], 0, r[1] - pad[3]))
                    if gap < 0.15 or rr > half + 2.0 - 0.05: continue
                    if r[0] < edge[0] + 0.3 or r[1] < edge[1] + 0.3 or r[2] > edge[2] - 0.3 or r[3] > edge[3] - 0.3: continue
                    if any(hit(r, o) for o in obs): continue
                    best = (txt, h, ang, round(rr, 2)); break
                if best: break
            if best: break
        if best: break
    if best: b.Add(t); done.append((fp.GetReference(), *best))
    else: failed.append((fp.GetReference(), names[fp.GetReference()]))
print('removed old labels:', removed); print('already labelled:', skipped)
for d in done: print('label', *d)
for f in failed: print('NO SPOT', *f)
if not dry: b.Save(brd); print('saved')
