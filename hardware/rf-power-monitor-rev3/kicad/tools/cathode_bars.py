"""Cathode bars on the silkscreen for every polarized diode and LED (D<n> with pads 1 and 2; pad 1 is the cathode).

KiCad's diode footprints mark the cathode only with the closed end of a thin bracket, which is easy to misread at
assembly. This adds a filled bar, 0.4 mm wide, on the outside of that closed end, so the board shows the same band
as the part body. A bar is kept clear of pads, vias, holes, other silkscreen and the board edge. Where it does not
fit, it is shortened to the cathode pad's width, then narrowed (0.3, 0.25, 0.2 mm). Bridge rectifiers (4 pads) keep
their own pin-1 mark.

Each bar belongs to its diode's footprint (it moves with the part, and DRC does not report it touching the
bracket it extends). Idempotent: bars have uuid5 IDs; existing ones are replaced. KiCad must be closed.
usage: cathode_bars.py <board.kicad_pcb>
"""
import re
import sys
import uuid

import pcbnew

NS = uuid.UUID("6c1d0f3a-5e2b-4f7c-8a96-3b7e1d4c2f58")
WIDTHS = (0.4, 0.3, 0.25, 0.2)   # bar width (mm), widest that fits
PAD_CLR = 0.2               # bar to pad copper (JLCPCB silk-to-pad 0.15 + margin)
SILK_CLR = 0.15             # bar to other silkscreen
EDGE_CLR = 0.5

mm, MM = pcbnew.ToMM, pcbnew.FromMM
V = lambda x, y: pcbnew.VECTOR2I(MM(x), MM(y))


def strip_old_bars(path):
    """Remove earlier bars (gr_rect/fp_rect with one of our uuid5 IDs) from the file text. Removing them through
    pcbnew (BOARD.Remove) breaks KiCad 10's SWIG wrappers for the rest of the run."""
    text = open(path, encoding="utf-8").read()
    refs = re.findall(r'\(property "Reference" "([^"]+)"', text)
    ids = {str(uuid.uuid5(NS, r)) for r in refs}
    out, i, n = [], 0, 0
    for m in re.finditer(r'\((gr_rect|fp_rect)\b', text):
        if m.start() < i:
            continue
        depth, j = 0, m.start()
        while True:
            depth += {"(": 1, ")": -1}.get(text[j], 0)
            j += 1
            if depth == 0:
                break
        block = text[m.start():j]
        if any(f'"{u}"' in block for u in ids):
            k = m.start()
            while k > 0 and text[k - 1] in " \t":
                k -= 1
            out.append(text[i:k])
            i = j + 1 if text[j:j + 1] == "\n" else j
            n += 1
    out.append(text[i:])
    if n:
        open(path, "w", encoding="utf-8", newline="").write("".join(out))
    return n


strip_old_bars(sys.argv[1])
b = pcbnew.LoadBoard(sys.argv[1])
edge = b.GetBoardEdgesBoundingBox()
ex0, ey0, ex1, ey1 = mm(edge.GetLeft()), mm(edge.GetTop()), mm(edge.GetRight()), mm(edge.GetBottom())


def rect_poly(x0, y0, x1, y1):
    s = pcbnew.SHAPE_POLY_SET()
    s.NewOutline()
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        s.Append(MM(x), MM(y))
    return s


def hits(poly, item, clr, layer):
    other = pcbnew.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(other, layer, MM(clr), MM(0.005), pcbnew.ERROR_INSIDE)
    t = pcbnew.SHAPE_POLY_SET(poly)
    t.BooleanIntersection(other)
    return t.OutlineCount() > 0 and t.Area() > MM(0.001) ** 2


def obstacles(f, layer):
    copper = pcbnew.F_Cu if layer == pcbnew.F_SilkS else pcbnew.B_Cu
    pads, silk = [], []
    for g in b.GetFootprints():
        for pd in g.Pads():
            if pd.IsOnLayer(copper) or pd.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH):
                pads.append(pd)
        if g.GetReference() != f.GetReference():   # the diode's own bracket is what the bar joins
            silk += [s for s in g.GraphicalItems() if s.GetLayer() == layer]
        for fld in (g.Reference(), g.Value()):
            if fld.GetLayer() == layer and fld.IsVisible():
                silk.append(fld)
    pads += [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    silk += [d for d in b.GetDrawings() if d.GetLayer() == layer]
    return pads, silk


placed, failed = [], []
for f in sorted(b.GetFootprints(), key=lambda f: f.GetReference()):
    ref = f.GetReference()
    pads = {p.GetNumber(): p for p in f.Pads()}
    if not re.match(r'^D\d', ref) or set(pads) != {'1', '2'}:
        continue
    layer = pcbnew.B_SilkS if f.IsFlipped() else pcbnew.F_SilkS
    k = pads['1'].GetPosition()
    a = pads['2'].GetPosition()
    kx, ky, ax, ay = mm(k.x), mm(k.y), mm(a.x), mm(a.y)
    horiz = abs(kx - ax) > abs(ky - ay)
    sgn = 1 if (kx > ax if horiz else ky > ay) else -1
    # the bracket's closed end: the silkscreen line across the pad axis on the cathode side
    ends = []
    for g in f.GraphicalItems():
        if g.GetLayer() != layer or g.GetShapeStr() != 'Line':
            continue
        s, e = g.GetStart(), g.GetEnd()
        if horiz and abs(s.x - e.x) < MM(0.01) and sgn * (mm(s.x) - kx) > 0:
            ends.append((mm(s.x), sorted((mm(s.y), mm(e.y))), mm(g.GetWidth())))
        if not horiz and abs(s.y - e.y) < MM(0.01) and sgn * (mm(s.y) - ky) > 0:
            ends.append((mm(s.y), sorted((mm(s.x), mm(e.x))), mm(g.GetWidth())))
    if not ends:
        failed.append(f"{ref} (no closed bracket end)")
        continue
    c, (lo, hi), lw = max(ends, key=lambda e: sgn * e[0])
    obst_pads, obst_silk = obstacles(f, layer)
    done = None
    kb = pads['1'].GetBoundingBox()
    pad_span = (mm(kb.GetTop()), mm(kb.GetBottom())) if horiz else (mm(kb.GetLeft()), mm(kb.GetRight()))
    for w in WIDTHS:
        for q0, q1 in ((lo - lw / 2, hi + lw / 2), pad_span):   # across the whole bracket, else the pad's width
            inner = c - sgn * lw / 2          # the bar covers the bracket line and grows outward
            outer = c + sgn * (w - lw / 2)
            p0, p1 = sorted((inner, outer))
            x0, y0, x1, y1 = (p0, q0, p1, q1) if horiz else (q0, p0, q1, p1)
            if not (ex0 + EDGE_CLR <= x0 and x1 <= ex1 - EDGE_CLR and ey0 + EDGE_CLR <= y0 and y1 <= ey1 - EDGE_CLR):
                continue
            poly = rect_poly(x0, y0, x1, y1)
            if any(hits(poly, p, PAD_CLR, pcbnew.F_Cu if layer == pcbnew.F_SilkS else pcbnew.B_Cu) for p in obst_pads):
                continue
            if any(hits(poly, s, SILK_CLR, layer) for s in obst_silk):
                continue
            done = (w, x0, y0, x1, y1)
            break
        if done:
            break
    if not done:
        failed.append(ref)
        continue
    w, x0, y0, x1, y1 = done
    bar = pcbnew.PCB_SHAPE(f)
    bar.SetShape(pcbnew.SHAPE_T_RECT)
    bar.SetLayer(layer)
    bar.SetStart(V(x0, y0))
    bar.SetEnd(V(x1, y1))
    bar.SetFilled(True)
    bar.SetWidth(0)
    bar.SetUuidDirect(pcbnew.KIID(str(uuid.uuid5(NS, ref))))
    f.Add(bar)
    placed.append(f"{ref} {w} x {max(x1 - x0, y1 - y0):.1f} mm")

b.Save(sys.argv[1])
print(f"OK: cathode bars for {len(placed)} diodes: " + ", ".join(placed))
if failed:
    print("ERROR: no room for a cathode bar on: " + ", ".join(failed))
    sys.exit(1)
