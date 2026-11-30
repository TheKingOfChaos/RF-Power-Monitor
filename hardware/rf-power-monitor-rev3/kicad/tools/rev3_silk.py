"""Silkscreen for the parts rev 3 adds or moves (called by rev3_board.py on the parsed board).

Rev 2's labels for the parts that did not change are kept as rev 2's silkscreen.py placed them. Here:
  - board texts that sat in the PD area, or named a moved test pad, are dropped; "rev2" becomes "rev3"
  - each new or moved part's Reference is placed by rev 2's greedy search (silkscreen.py: 0.8 mm text,
    candidate spots around the courtyard, 0.15 mm clear of every front pad, via, hole, silk graphic and
    label already on the board, never on a part body); a part with no free spot gets its reference hidden
    (it stays on the fab drawing)
  - a test pad's label is its net name (a board text), its reference hidden, as on rev 2
"""
import math
import uuid

from sexp import parse, q, uq, find, findall
import silkscreen as s2

NS = uuid.UUID("6c0f3b52-3a43-4a5e-8d0e-2f1b7f4c9a31")


def U(*k):
    return str(uuid.uuid5(NS, "/".join(map(str, k))))


def _ref(fp):
    return uq([p for p in findall(fp, "property") if uq(p[1]) == "Reference"][0][2])


def _font(node, default=s2.H):
    eff = find(node, "effects")
    font = find(eff, "font") if eff else None
    size = find(font, "size") if font else None
    return float(size[1]) if size else default


def apply(b, targets, region, ox, oy, groups=()):
    """groups: [(refs, text)]: one label for a row of test pads, its text in pad order."""
    """targets: refs to (re)label; region(x, y) in board mm says whether a point lies in the PD area."""
    # 1. board texts: drop those in the PD area or naming a moved test pad, rename the revision
    moved_tp_nets = set()
    for fp in findall(b, "footprint"):
        r = _ref(fp)
        if r in targets and r.startswith("TP"):
            n = find(find(fp, "pad"), "net")
            if n:
                moved_tp_nets.add(uq(n[1]).lstrip("/"))
    for t in list(findall(b, "gr_text")):
        at = find(t, "at")
        txt = uq(t[1])
        lay = uq(find(t, "layer")[1])
        if lay == "F.SilkS" and (region(float(at[1]) - ox, float(at[2]) - oy) or txt in moved_tp_nets):
            b.remove(t)
            continue
        if "rev2" in txt:
            t[1] = q(txt.replace("rev2", "rev3"))

    # rev 2 labels of kept parts that now sit in the PD area, or touch a new/moved part's pad, are placed again too
    targets = set(targets)
    tpads = []
    for fp in findall(b, "footprint"):
        if _ref(fp) in targets:
            at = find(fp, "at")
            X, Y, rot = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0
            for pd in findall(fp, "pad"):
                a2 = find(pd, "at")
                gx, gy = s2.xform(X, Y, rot, float(a2[1]), float(a2[2]))
                sz = find(pd, "size")
                r2 = max(float(sz[1]), float(sz[2])) / 2
                tpads.append((gx - r2, gy - r2, gx + r2, gy + r2))
    for fp in findall(b, "footprint"):
        r = _ref(fp)
        if r in targets:
            continue
        at = find(fp, "at")
        X, Y, rot = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0
        rp = [x for x in findall(fp, "property") if uq(x[1]) == "Reference"][0]
        ra = find(rp, "at")
        if ra is not None and not find(rp, "hide"):
            gx, gy = s2.xform(X, Y, rot, float(ra[1]), float(ra[2]))
            trot = round(float(ra[3]) if len(ra) > 3 else 0) % 180
            tb = s2.text_box(gx, gy, r, _font(rp), 90 if trot == 90 else 0)
            if region(gx - ox, gy - oy) or any(s2.overlap(tb, pb, s2.CLR) for pb in tpads):
                targets.add(r)

    # rev 2 test-pad net labels (board texts) that touch a new/moved pad: removed, their test pad labelled again
    tp_by_net = {}
    for fp in findall(b, "footprint"):
        r = _ref(fp)
        if r.startswith("TP") and find(fp, "pad") is not None and find(find(fp, "pad"), "net"):
            tp_by_net[uq(find(find(fp, "pad"), "net")[1]).lstrip("/")] = r
    for tx in list(findall(b, "gr_text")):
        if uq(find(tx, "layer")[1]) != "F.SilkS":
            continue
        at = find(tx, "at")
        trot = round(float(at[3]) if len(at) > 3 else 0) % 180
        tb = s2.text_box(float(at[1]), float(at[2]), uq(tx[1]), _font(tx), 90 if trot == 90 else 0)
        if any(s2.overlap(tb, pb, s2.CLR) for pb in tpads) and uq(tx[1]) in tp_by_net:
            b.remove(tx)
            targets.add(tp_by_net[uq(tx[1])])

    # 2. obstacles: every front pad, via, hole, footprint silk graphic, board text and visible reference
    obstacles, bodies, parts = [], {}, {}
    for fp in findall(b, "footprint"):
        at = find(fp, "at")
        X, Y, rot = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0
        ref = _ref(fp)
        xs, ys = [], []
        for g in fp:
            if not (isinstance(g, list) and g and g[0] in ("fp_line", "fp_rect", "fp_poly", "fp_circle", "fp_arc")):
                continue
            lay = uq(find(g, "layer")[1]) if find(g, "layer") else ""
            pts = []
            for k in ("start", "end", "center", "mid"):
                n = find(g, k)
                if n:
                    pts.append(s2.xform(X, Y, rot, float(n[1]), float(n[2])))
            pl = find(g, "pts")
            if pl:
                pts += [s2.xform(X, Y, rot, float(xy[1]), float(xy[2])) for xy in findall(pl, "xy")]
            if g[0] == "fp_circle" and find(g, "center") and find(g, "end"):
                c, e = find(g, "center"), find(g, "end")
                rr = math.dist((float(c[1]), float(c[2])), (float(e[1]), float(e[2])))
                cx, cy = s2.xform(X, Y, rot, float(c[1]), float(c[2]))
                pts += [(cx - rr, cy - rr), (cx + rr, cy + rr)]
            if not pts:
                continue
            if "CrtYd" in lay and lay.startswith("F"):
                xs += [p[0] for p in pts]
                ys += [p[1] for p in pts]
            elif lay == "F.SilkS":
                obstacles.append((min(p[0] for p in pts) - 0.1, min(p[1] for p in pts) - 0.1,
                                  max(p[0] for p in pts) + 0.1, max(p[1] for p in pts) + 0.1))
        pads = []
        for p in findall(fp, "pad"):
            a = find(p, "at")
            gx, gy = s2.xform(X, Y, rot, float(a[1]), float(a[2]))
            sz = find(p, "size")
            w, h = float(sz[1]), float(sz[2])
            pr = float(a[3]) if len(a) > 3 else rot
            if round(pr) % 180 == 90:
                w, h = h, w
            rr = max(w, h) / 2 if round(pr) % 90 else None
            box = (gx - (rr or w / 2), gy - (rr or h / 2), gx + (rr or w / 2), gy + (rr or h / 2))
            lays = [uq(v) for v in find(p, "layers")[1:]]
            if any(l in ("F.Cu", "*.Cu", "F.Mask", "*.Mask") for l in lays) or p[2] in ("thru_hole", "np_thru_hole"):
                obstacles.append(box)
            pads.append(box)
        if not xs:
            pb = pads or [(X - 0.5, Y - 0.5, X + 0.5, Y + 0.5)]
            xs, ys = [min(p[0] for p in pb), max(p[2] for p in pb)], [min(p[1] for p in pb), max(p[3] for p in pb)]
        bodies[ref] = (min(xs), min(ys), max(xs), max(ys))
        parts[ref] = {"node": fp, "X": X, "Y": Y, "rot": rot}
        # a visible reference of a part we keep is an obstacle
        if ref not in targets:
            rp = [x for x in findall(fp, "property") if uq(x[1]) == "Reference"][0]
            ra = find(rp, "at")
            lay = find(rp, "layer")
            if ra is not None and lay is not None and uq(lay[1]) == "F.SilkS" and not find(rp, "hide"):
                gx, gy = s2.xform(X, Y, rot, float(ra[1]), float(ra[2]))
                trot = round(float(ra[3]) if len(ra) > 3 else 0) % 180
                obstacles.append(s2.text_box(gx, gy, ref, _font(rp), 90 if trot == 90 else 0))
    for v in findall(b, "via"):
        a = find(v, "at")
        sv = float(find(v, "size")[1]) / 2
        obstacles.append((float(a[1]) - sv, float(a[2]) - sv, float(a[1]) + sv, float(a[2]) + sv))
    for t in findall(b, "gr_text"):
        if uq(find(t, "layer")[1]) == "F.SilkS":
            at = find(t, "at")
            trot = round(float(at[3]) if len(at) > 3 else 0) % 180
            obstacles.append(s2.text_box(float(at[1]), float(at[2]), uq(t[1]), _font(t), 90 if trot == 90 else 0))
    for g in findall(b, "gr_line") + findall(b, "gr_circle") + findall(b, "gr_poly"):
        if uq(find(g, "layer")[1]) == "F.SilkS":
            pts = [(float(find(g, k)[1]), float(find(g, k)[2])) for k in ("start", "end", "center") if find(g, k)]
            pl = find(g, "pts")
            if pl:
                pts += [(float(xy[1]), float(xy[2])) for xy in findall(pl, "xy")]
            if pts:
                obstacles.append((min(p[0] for p in pts) - 0.2, min(p[1] for p in pts) - 0.2, max(p[0] for p in pts) + 0.2, max(p[1] for p in pts) + 0.2))

    inside = (ox + s2.EDGE, oy + s2.EDGE, ox + s2.W - s2.EDGE, oy + s2.HB - s2.EDGE)
    placed = []

    def free(box):
        if box[0] < inside[0] or box[1] < inside[1] or box[2] > inside[2] or box[3] > inside[3]:
            return False
        if any(s2.overlap(box, o, s2.CLR) for o in obstacles) or any(s2.overlap(box, o, s2.CLR + 0.25) for o in placed):
            return False
        return not any(s2.overlap(box, bb, 0.05) for bb in bodies.values())

    def place(text, near, rots=(0, 90)):
        x0, y0, x1, y1 = near
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        cands = []
        for rot in rots:
            tb = s2.text_box(0, 0, text, s2.H, rot)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
            for gap in (0.2, 0.4, 0.7, 1.0, 1.5, 2.2):
                for px, py in ((cx, y0 - gap - th / 2), (cx, y1 + gap + th / 2), (x0 - gap - tw / 2, cy), (x1 + gap + tw / 2, cy),
                               (x0 + tw / 2, y0 - gap - th / 2), (x1 - tw / 2, y0 - gap - th / 2),
                               (x0 + tw / 2, y1 + gap + th / 2), (x1 - tw / 2, y1 + gap + th / 2),
                               (x0 - gap - tw / 2, y0 + th / 2), (x1 + gap + tw / 2, y0 + th / 2),
                               (x0 - gap - tw / 2, y1 - th / 2), (x1 + gap + tw / 2, y1 - th / 2)):
                    cands.append((gap + 0.3 * (rot != 0), px, py, rot))
        cands.sort()
        for _, px, py, rot in cands:
            box = s2.text_box(px, py, text, s2.H, rot)
            if free(box):
                placed.append(box)
                return px, py, rot
        return None

    def prio(r):
        order = ["U", "T1", "D", "TP", "C1", "R1", "FB"]
        k = next((i for i, p in enumerate(order) if r.startswith(p)), 99)
        bb = bodies[r]
        return (k, -(bb[2] - bb[0]) * (bb[3] - bb[1]))

    labelled, hidden = [], []
    in_group = set()
    for refs, text, *rest in groups:
        short = rest[0] if rest else None
        refs = [r for r in refs if r in parts]
        in_group |= set(refs)
        if not isinstance(text, str) and text and isinstance(text[0], tuple):
            # positions given by the row search (it checked the room): place them as they are
            for s_, lx, ly in text:
                gx, gy = lx + ox, ly + oy
                b.insert(len(b) - 1, parse(f'(gr_text {q(s_)} (at {gx:.3f} {gy:.3f} 0) (layer "F.SilkS") (uuid {q(U("grp", s_, lx, ly))}) '
                                           f'(effects (font (size {s2.H} {s2.H}) (thickness {s2.STROKE}))))'))
                nb = s2.text_box(gx, gy, s_, s2.H, 0)
                placed.append(nb)
                labelled.append(f"group={s_}")
                # a rev 2 test-pad label this one touches is moved (its test pad labelled again below)
                for tx in list(findall(b, "gr_text")):
                    if uq(find(tx, "layer")[1]) != "F.SilkS" or uq(tx[1]) not in tp_by_net or uq(tx[1]) == s_:
                        continue
                    at2 = find(tx, "at")
                    trot2 = round(float(at2[3]) if len(at2) > 3 else 0) % 180
                    ob = s2.text_box(float(at2[1]), float(at2[2]), uq(tx[1]), _font(tx), 90 if trot2 == 90 else 0)
                    if s2.overlap(nb, ob, s2.CLR + 0.1):
                        b.remove(tx)
                        if ob in obstacles:
                            obstacles.remove(ob)
                        targets.add(tp_by_net[uq(tx[1])])
            for r in refs:
                rp = [x for x in findall(parts[r]["node"], "property") if uq(x[1]) == "Reference"][0]
                for k in list(rp[3:]):
                    rp.remove(k)
                rp += [["at", "0", "0", "0"], ["layer", q("F.SilkS")], ["hide", "yes"], ["uuid", q(U("ref", r))],
                       parse(f"(effects (font (size {s2.H} {s2.H}) (thickness {s2.STROKE})))")]
            continue
        bb = (min(bodies[r][0] for r in refs), min(bodies[r][1] for r in refs), max(bodies[r][2] for r in refs), max(bodies[r][3] for r in refs))
        vertical = (bb[3] - bb[1]) > (bb[2] - bb[0])
        res = None
        for cand in ([text] if isinstance(text, str) else text):
            res = place(cand, bb, rots=(90, 0) if vertical else (0, 90))
            if res:
                text = cand
                break
        text = text if isinstance(text, str) else text[0]
        if not res and short:
            ok = []
            for r, s in zip(refs, short):
                rr = place(s, bodies[r], rots=(0,))
                if rr:
                    px, py, rot = rr
                    b.insert(len(b) - 1, parse(f'(gr_text {q(s)} (at {px:.3f} {py:.3f} {rot}) (layer "F.SilkS") (uuid {q(U("grp", text, r))}) '
                                               f'(effects (font (size {s2.H} {s2.H}) (thickness {s2.STROKE}))))'))
                    ok.append(f"{r}={s}")
                else:
                    hidden.append(r)
            labelled += ok
            res = None
            text = None
        if res:
            px, py, rot = res
            b.insert(len(b) - 1, parse(f'(gr_text {q(text)} (at {px:.3f} {py:.3f} {rot}) (layer "F.SilkS") (uuid {q(U("grp", text))}) '
                                       f'(effects (font (size {s2.H} {s2.H}) (thickness {s2.STROKE}))))'))
            labelled.append(f"group={text}")
        elif text:
            hidden.append("group:" + text)
        for r in refs:
            rp = [x for x in findall(parts[r]["node"], "property") if uq(x[1]) == "Reference"][0]
            for k in list(rp[3:]):
                rp.remove(k)
            rp += [["at", "0", "0", "0"], ["layer", q("F.SilkS")], ["hide", "yes"], ["uuid", q(U("ref", r))],
                   parse(f"(effects (font (size {s2.H} {s2.H}) (thickness {s2.STROKE})))")]
    for ref in sorted((r for r in targets if r in parts and r not in in_group), key=prio):
        p = parts[ref]
        fp = p["node"]
        label = ref
        if ref.startswith("TP"):
            n = find(find(fp, "pad"), "net")
            label = uq(n[1]).lstrip("/").replace("POE_", "").replace("SPI_", "") if n else ref
        res = place(label, bodies[ref])
        rp = [x for x in findall(fp, "property") if uq(x[1]) == "Reference"][0]
        for k in list(rp[3:]):
            rp.remove(k)
        eff = parse(f"(effects (font (size {s2.H} {s2.H}) (thickness {s2.STROKE})))")
        if res and label == ref:
            px, py, rot = res
            lx, ly = s2.inv(p["X"], p["Y"], p["rot"], px, py)
            rp += [["at", f"{lx:.3f}", f"{ly:.3f}", str(rot)], ["layer", q("F.SilkS")], ["uuid", q(U("ref", ref))], eff]
            labelled.append(ref)
        else:
            rp += [["at", "0", "0", "0"], ["layer", q("F.SilkS")], ["hide", "yes"], ["uuid", q(U("ref", ref))], eff]
            if res:
                px, py, rot = res
                b.insert(len(b) - 1, parse(f'(gr_text {q(label)} (at {px:.3f} {py:.3f} {rot}) (layer "F.SilkS") (uuid {q(U("tp", ref))}) '
                                           f'(effects (font (size {s2.H} {s2.H}) (thickness {s2.STROKE}))))'))
                labelled.append(f"{ref}={label}")
            else:
                hidden.append(ref)
    return labelled, hidden


# --- mains danger labels (both sides, inside the mains frame) --------------------------------------
MAINS_FRAME = (68.6, 42.6, 99.2, 63.2)     # board mm, rev 2's frame (silkscreen.py)


def _symbol(cx, cy, s, layer, key):
    """IEC 60417-5036 style: a triangle with a lightning bolt, side s mm, centred at (cx, cy) (file coords)."""
    h = s * math.sqrt(3) / 2
    tri = [(cx, cy - 2 * h / 3), (cx + s / 2, cy + h / 3), (cx - s / 2, cy + h / 3)]
    out = []
    for i in range(3):
        a, c = tri[i], tri[(i + 1) % 3]
        out.append(f'(gr_line (start {a[0]:.3f} {a[1]:.3f}) (end {c[0]:.3f} {c[1]:.3f}) (stroke (width 0.25) (type solid)) '
                   f'(layer "{layer}") (uuid "{U("dz", key, layer, i)}"))')
    k = s / 10.0          # bolt: a filled zig-zag inside the triangle
    bolt = [(0.6, -3.2), (-1.4, 0.6), (0.0, 0.6), (-0.9, 3.4), (1.6, -0.6), (0.2, -0.6), (1.1, -3.2)]
    pts = " ".join(f"(xy {cx + x * k:.3f} {cy + 0.25 * k * 3 + y * k:.3f})" for x, y in bolt)
    out.append(f'(gr_poly (pts {pts}) (stroke (width 0.1) (type solid)) (fill yes) (layer "{layer}") (uuid "{U("dzb", key, layer)}"))')
    return out


def danger_labels(b, ox, oy):
    """Warning block (symbol + 'DANGER 230VAC' + 'HAZARDOUS VOLTAGE') inside the mains frame on F.SilkS and
    B.SilkS (mirrored), each at the free spot nearest the frame's centre; rev 2's stray back danger text is removed."""
    for t in list(findall(b, "gr_text")):
        if uq(t[1]).startswith("DANGER") or uq(t[1]) == "HAZARDOUS VOLTAGE":
            b.remove(t)
    for g in list(b):
        if isinstance(g, list) and g and g[0] in ("gr_line", "gr_poly") and find(g, "uuid") and \
                any(uq(find(g, "uuid")[1]) == U(k, "mains", lay, *ix) for k, ix in (("dz", (0,)), ("dz", (1,)), ("dz", (2,)), ("dzb", ())) for lay in ("F.SilkS", "B.SilkS")):
            b.remove(g)
    fx0, fy0, fx1, fy1 = (MAINS_FRAME[0] + ox, MAINS_FRAME[1] + oy, MAINS_FRAME[2] + ox, MAINS_FRAME[3] + oy)
    vias = []
    for v in findall(b, "via"):
        a = find(v, "at")
        r = float(find(v, "size")[1]) / 2
        vias.append((float(a[1]) - r, float(a[2]) - r, float(a[1]) + r, float(a[2]) + r))
    placed = {}
    for side in ("F", "B"):
        obst = list(vias)
        for fp in findall(b, "footprint"):
            at = find(fp, "at")
            X, Y, rot = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0
            for p in findall(fp, "pad"):
                lays = [uq(v) for v in find(p, "layers")[1:]]
                if not (p[2] in ("thru_hole", "np_thru_hole") or any(l.startswith(side + ".") or l.startswith("*.") for l in lays)):
                    continue
                a = find(p, "at")
                gx, gy = s2.xform(X, Y, rot, float(a[1]), float(a[2]))
                sz = find(p, "size")
                r = max(float(sz[1]), float(sz[2])) / 2
                obst.append((gx - r, gy - r, gx + r, gy + r))
            for g in fp:
                if isinstance(g, list) and g and g[0] in ("fp_line", "fp_rect", "fp_poly", "fp_circle", "fp_arc") and find(g, "layer"):
                    lay = uq(find(g, "layer")[1])
                    if lay in (f"{side}.SilkS", f"{side}.CrtYd"):
                        pts = [s2.xform(X, Y, rot, float(find(g, k)[1]), float(find(g, k)[2])) for k in ("start", "end", "center", "mid") if find(g, k)]
                        pl = find(g, "pts")
                        if pl:
                            pts += [s2.xform(X, Y, rot, float(xy[1]), float(xy[2])) for xy in findall(pl, "xy")]
                        if pts:
                            obst.append((min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)))
            rp = [x for x in findall(fp, "property") if uq(x[1]) == "Reference"][0]
            ra = find(rp, "at")
            if side == "F" and ra is not None and not find(rp, "hide") and find(rp, "layer") and uq(find(rp, "layer")[1]) == "F.SilkS":
                gx, gy = s2.xform(X, Y, rot, float(ra[1]), float(ra[2]))
                obst.append(s2.text_box(gx, gy, uq(rp[2]), _font(rp), 90 if round(float(ra[3]) if len(ra) > 3 else 0) % 180 == 90 else 0))
        for t in findall(b, "gr_text"):
            if uq(find(t, "layer")[1]) == f"{side}.SilkS":
                at = find(t, "at")
                obst.append(s2.text_box(float(at[1]), float(at[2]), uq(t[1]), _font(t), 0))
        # the block, largest layout that fits: symbol left of the two lines, or symbol above them
        l1, l2 = "DANGER 230VAC", "HAZARDOUS VOLTAGE"
        cxf, cyf = (fx0 + fx1) / 2, (fy0 + fy1) / 2
        best = None
        for h1, h2, sym, stacked in ((1.2, 0.8, 4.4, False), (1.0, 0.8, 3.6, False), (1.2, 0.8, 4.4, True), (1.0, 0.8, 3.6, True), (1.0, 0.8, 3.0, True)):
            w1 = s2.text_box(0, 0, l1, h1)[2] * 2
            w2 = s2.text_box(0, 0, l2, h2)[2] * 2
            tw, th = max(w1, w2), h1 + h2 + 0.9
            bw, bh = (max(sym, tw), sym + 0.5 + th) if stacked else (sym + 0.6 + tw, max(sym, th))
            y = fy0 + 0.4 + bh / 2
            while y <= fy1 - 0.4 - bh / 2:
                x = fx0 + 0.4 + bw / 2
                while x <= fx1 - 0.4 - bw / 2:
                    box = (x - bw / 2, y - bh / 2, x + bw / 2, y + bh / 2)
                    if not any(s2.overlap(box, o, s2.CLR) for o in obst):
                        d = math.dist((x, y), (cxf, cyf))
                        if best is None or d < best[0]:
                            best = (d, x, y, h1, h2, sym, stacked, bw, bh, tw)
                    x += 0.25
                y += 0.25
            if best:
                break
        if best is None:
            placed[side] = None
            continue
        _, x, y, h1, h2, sym, stacked, bw, bh, tw = best
        layer = f"{side}.SilkS"
        mirror = side == "B"
        if stacked:
            sx, sy = x, y - bh / 2 + sym / 2
            tx, ty = x, y - bh / 2 + sym + 0.5 + (h1 + h2 + 0.9) / 2
        else:
            x0 = x - bw / 2
            sx = x0 + sym / 2 if not mirror else x0 + bw - sym / 2
            tx = x0 + sym + 0.6 + tw / 2 if not mirror else x0 + tw / 2
            sy, ty = y, y
        for e2 in _symbol(sx, sy, sym, layer, "mains"):
            b.insert(len(b) - 1, parse(e2))
        just = " (justify mirror)" if mirror else ""
        for txt, hh, yy in ((l1, h1, ty - (h2 + 0.9) / 2), (l2, h2, ty + (h1 + 0.9) / 2)):
            b.insert(len(b) - 1, parse(f'(gr_text {q(txt)} (at {tx:.3f} {yy:.3f} 0) (layer "{layer}") (uuid "{U("dzt", txt, layer)}") '
                                       f'(effects (font (size {hh} {hh}) (thickness {0.2 if hh > 1 else s2.STROKE})){just}))'))
        placed[side] = (round(x - ox, 2), round(y - oy, 2), f"{h1} mm text, {sym} mm symbol, {'stacked' if stacked else 'side by side'}")
    return placed
