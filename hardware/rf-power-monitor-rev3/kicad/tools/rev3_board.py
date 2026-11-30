#!/usr/bin/env python3
"""Rev 3 board from rev 2's routed board (kicad/base/rev2-routed.kicad_pcb, as ordered 2026-11-07).

What changes:
  - 4 copper layers (JLC04161H-7628: F.Cu / In1.Cu / In2.Cu / B.Cu, 1.6 mm)
  - U2 (WIZPoE-P1) removed; the on-board PD (design/netlist.py, block "poe") placed where it sat (PLACE below)
  - C45 and TP14 (TMP1075 decoupling and its I2C_SDA pad) moved 2+ mm away from the PD primary
  - every pad's net from design/netlist.json
  - copper (tracks, arcs, vias) removed on the PoE nets and wherever it crosses the PD area (REGION), then
    dangling stubs cleaned up; everything else of rev 2's routing is kept for AI Flow's router to complete
  - rules: JLCPCB 4-layer pack + rev 2's isolation rules + the Y-capacitor mid-node rule
Board mm below, origin at the board's top-left corner, y down; rotation in degrees as KiCad shows it.
Run: python3 kicad/tools/rev3_board.py
"""
import json
import math
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import parse, dump, q, uq, find, findall  # noqa: E402
import gen_sch  # noqa: E402
import gen_pcb  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
KDIR = os.path.dirname(HERE)
ROOT = os.path.dirname(KDIR)
NAME = "rf-power-monitor-rev3"
BASE = os.path.join(KDIR, "base", "rev2-routed.kicad_pcb")
OX, OY = gen_pcb.OX, gen_pcb.OY
gen_pcb.NAME = NAME
if not os.path.isdir(gen_pcb.STOCK):
    gen_pcb.STOCK = "/mnt/c/Users/kenneth/AppData/Local/Programs/KiCad/10.0/share/kicad/footprints"

# ---------------------------------------------------------------------------------------------------
# PD placement. T101 primary (pins 1-5) on the left, secondary (6-10) on the right: the isolation barrier
# runs down the transformer body; above it, through the Y-capacitor pairs and the optocoupler body.
#   primary:   left column x 13.6..21.1 (bridge D101 on top, input caps, Si3404 beside T101 pin 4, clamp),
#              top band y 23.6..34.6 (bridge D102, TVS, ferrites, detection/class resistors, opto primary)
#   secondary: right of T101 x 41..48 (SS34, output caps, snubber, TLV431 feedback next to VSYS at C1/C2)
# ---------------------------------------------------------------------------------------------------
PLACE = {
    # transformer: pins 3 (VPOS) at (23.02, 44.4), 4 (SWO) at (23.02, 41.9); 7/8 GND, 9/10 VSEC at x 38.98
    "T101": (31.0, 44.4, 270),
    # input: bridges, TVS, ferrites
    "D101": (25.6, 26.8, 0), "D102": (17.6, 26.8, 0),
    "FB101": (30.4, 25.6, 90), "FB102": (32.2, 25.6, 90),
    "D103": (25.4, 31.6, 0),
    # signature / class / frequency
    "R101": (20.9, 33.1, 90), "C101": (14.4, 33.6, 90),
    "R102": (22.6, 34.0, 0), "R103": (24.6, 34.0, 0), "R104": (26.6, 34.0, 0), "R105": (28.6, 34.0, 0),
    "R106": (14.3, 37.0, 90),
    # input capacitors, Si3404 beside T101 pin 4 (SWO faces it), sense resistor, VDD, EROUT pull-up
    "C103": (17.7, 31.2, 0), "C104": (17.7, 34.5, 0),
    "C102": (16.9, 36.8, 0), "R114": (18.9, 36.8, 0), "C105": (17.6, 38.3, 0),
    "U101": (17.9, 41.9, 270),
    "R107": (14.25, 42.2, 90),
    "R115": (14.3, 39.3, 90), "C111": (20.9, 30.6, 90),
    # clamp: D105 (SWO -> CLAMP) and D104 (CLAMP -> VPOS) side by side, CLAMP joined at the bottom
    "D104": (15.6, 48.0, 90), "D105": (19.3, 48.0, 90),
    # across the barrier: optocoupler (primary pins 3/4 left) and the Y-capacitor pairs
    "U102": (35.6, 31.8, 180),
    "C112": (35.4, 25.0, 0), "C113": (40.0, 25.0, 0),
    "C114": (35.4, 27.6, 0), "C115": (40.0, 27.6, 0),
    # secondary: rectifier, snubber, output capacitors
    "D106": (43.4, 48.0, 90),
    "C106": (46.5, 43.75, 0), "R108": (46.6, 39.6, 90),
    "C107": (46.6, 47.2, 90), "C108": (43.4, 52.8, 0), "C109": (43.8, 41.5, 90),
    # feedback: TLV431 next to the opto's secondary pins and VSYS
    "U103": (44.8, 32.4, 0),
    "R109": (44.0, 36.0, 0),
    "R111": (47.8, 30.4, 0), "R112": (47.8, 31.4, 0), "R113": (47.8, 32.4, 0), "C110": (47.8, 33.4, 0),
    "R110": (47.8, 34.4, 0),
}
# new test pads, by net: placed by place_test_pads() at the nearest free spot to an anchor (board mm) next to a pad of
# their net; free = courtyard clear of every other courtyard, 0.3 mm from other nets' pads, 2.1 mm across the barrier
TP_ANCHOR = {"POE_VPOS": (21.2, 36.0), "POE_VNEG": (14.0, 30.0), "POE_VDD": (15.6, 38.6), "POE_VSS": (20.3, 38.8),
             "POE_SWO": (20.9, 40.2), "POE_EROUT": (15.6, 40.2), "FB_INJ": (45.8, 36.2), "VSEC": (41.3, 45.6),
             "GND": (41.4, 42.6), "POE_ISNS": (13.6, 44.4), "I2C_SCL": (14.6, 57.0),
             }   # keyed by net (GND beside VSEC, ISNS beside R107, SCL beside SDA)
# test pad groups: one straight row at the pitch (2.54 mm takes a pogo or header-style probe), in this order,
# nearest free row to the anchor inside the search box (board mm). TP11 (rev 2's SCK pad) joins its bus, and TP10
# (rev 2's W5500 reset pad) the end of the row.
TP_GROUPS = {"SPI": {"nets": ["SPI_SCK", "SPI_MOSI", "SPI_MISO", "SPI_CS", "W_RST"], "pitch": 2.54, "name": "SPI", "label": ["SPI SCK MOSI MISO CS", "SCK MOSI MISO CS", "SPI CK MO MI CS", "CK MO MI CS"], "short": ["CK", "MO", "MI", "CS", "RST"],
                     "anchor": (57.0, 11.0), "search": (49.0, 0.8, 62.0, 24.0)}}
MOVE = {"C45": (10.6, 48.9, 0), "TP14": (13.0, 57.0, 0), "TP2": (42.2, 30.5, 0)}
REMOVE = {"U2"}
# PD area: rev 2 copper crossing it is removed (union of rectangles, board mm)
REGION = [(13.3, 22.9, 41.0, 54.6), (41.0, 29.9, 49.0, 54.6), (8.0, 46.5, 13.3, 58.5)]
STACKUP = """(stackup
  (layer "F.SilkS" (type "Top Silk Screen") (color "White"))
  (layer "F.Paste" (type "Top Solder Paste"))
  (layer "F.Mask" (type "Top Solder Mask") (color "Black") (thickness 0.01))
  (layer "F.Cu" (type "copper") (thickness 0.035))
  (layer "dielectric 1" (type "prepreg") (thickness 0.2104) (material "7628") (epsilon_r 4.4) (loss_tangent 0.02))
  (layer "In1.Cu" (type "copper") (thickness 0.0152))
  (layer "dielectric 2" (type "core") (thickness 1.065) (material "FR4") (epsilon_r 4.6) (loss_tangent 0.02))
  (layer "In2.Cu" (type "copper") (thickness 0.0152))
  (layer "dielectric 3" (type "prepreg") (thickness 0.2104) (material "7628") (epsilon_r 4.4) (loss_tangent 0.02))
  (layer "B.Cu" (type "copper") (thickness 0.035))
  (layer "B.Mask" (type "Bottom Solder Mask") (color "Black") (thickness 0.01))
  (layer "B.Paste" (type "Bottom Solder Paste"))
  (layer "B.SilkS" (type "Bottom Silk Screen") (color "White"))
  (copper_finish "ENIG")
  (dielectric_constraints no))"""
YC_RULES = """
# Y-capacitor mid-nodes (two 1 nF 2 kV 1206 in series per path across the PoE barrier): each node sits
# between a PoE pad and a logic pad of the same capacitor pair, 1.8 mm apart inside a 1206; the pair as a
# whole spans the 2 mm barrier twice. Evaluated after the PoE rule, so it wins for these nets.
(rule "Y-cap mid-node"
	(condition "A.NetName == '/YC1' || A.NetName == '/YC2'")
	(constraint clearance (min 0.5mm)))
"""


def in_region(x, y):
    return any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in REGION)


def seg_in_region(a, b):
    n = max(2, int(math.dist(a, b) / 0.25) + 1)
    return any(in_region(a[0] + (b[0] - a[0]) * i / (n - 1), a[1] + (b[1] - a[1]) * i / (n - 1)) for i in range(n))


def ref_of(fp):
    for p in findall(fp, "property"):
        if uq(p[1]) == "Reference":
            return uq(p[2])


def bxy(node, key):
    p = find(node, key)
    return (float(p[1]) - OX, float(p[2]) - OY)


def net_of(node):
    n = find(node, "net")
    return uq(n[1]) if n else ""


def pad_boxes(board):
    """(layerset, net, x0, y0, x1, y1) per pad, board mm (rotated bbox)."""
    out = []
    for fp in findall(board, "footprint"):
        at = find(fp, "at")
        fx, fy = float(at[1]) - OX, float(at[2]) - OY
        fr = math.radians(float(at[3]) if len(at) > 3 else 0.0)
        for pad in findall(fp, "pad"):
            pa = find(pad, "at")
            px, py = float(pa[1]), float(pa[2])
            sz = find(pad, "size")
            w, h = float(sz[1]), float(sz[2])
            # local -> board (KiCad: positive angle is counter-clockwise on screen, y down)
            x = fx + px * math.cos(fr) + py * math.sin(fr)
            y = fy - px * math.sin(fr) + py * math.cos(fr)
            r = max(w, h) / 2
            lay = find(pad, "layers")
            layers = {uq(v) for v in lay[1:]} if lay else set()
            out.append((layers, net_of(pad), x - r, y - r, x + r, y + r))
    return out


POE_PREFIX = ("/POE_", "/MDI_", "/BS", "CHASSIS")


def is_poe(net):
    return net.startswith(POE_PREFIX)


def courtyards(board):
    """ref -> (x0, y0, x1, y1) of the front courtyard, board mm (rotated bbox)."""
    out = {}
    for fp in findall(board, "footprint"):
        at = find(fp, "at")
        fx, fy = float(at[1]) - OX, float(at[2]) - OY
        fr = math.radians(float(at[3]) if len(at) > 3 else 0.0)
        pts = []
        for g in fp:
            if not (isinstance(g, list) and g and g[0] in ("fp_line", "fp_rect", "fp_circle", "fp_poly")):
                continue
            lay = find(g, "layer")
            if not lay or uq(lay[1]) != "F.CrtYd":
                continue
            if g[0] == "fp_circle":
                c, e = find(g, "center"), find(g, "end")
                cx, cy = float(c[1]), float(c[2])
                r = math.dist((cx, cy), (float(e[1]), float(e[2])))
                pts += [(cx - r, cy - r), (cx + r, cy + r), (cx - r, cy + r), (cx + r, cy - r)]
            for k in ("start", "end"):
                p = find(g, k)
                if p and g[0] != "fp_circle":
                    pts.append((float(p[1]), float(p[2])))
            pl = find(g, "pts")
            if pl:
                pts += [(float(xy[1]), float(xy[2])) for xy in findall(pl, "xy")]
        if pts:
            bp = [(fx + px * math.cos(fr) + py * math.sin(fr), fy - px * math.sin(fr) + py * math.cos(fr)) for px, py in pts]
            out[ref_of(fp)] = (min(p[0] for p in bp), min(p[1] for p in bp), max(p[0] for p in bp), max(p[1] for p in bp))
    return out


def place_test_pads(board, comps):
    """New (and grouped) test pads: the nearest free spot to their anchor. Free = the pad's 0.55 mm courtyard
    clear of every other courtyard, 0.3 mm from other nets' pads (2.1 mm across the PoE barrier), 0.2 mm from
    other nets' F.Cu tracks and every via of another net. A spot on the net's own F.Cu track is preferred.
    A group (TP_GROUPS) is one straight row at its pitch, in the order given."""
    fps = {ref_of(fp): fp for fp in findall(board, "footprint")}
    tps = {c["pins"]["1"]: r for r, c in comps.items() if r.startswith("TP") and r in fps}
    grouped = {n for g in TP_GROUPS.values() for n in g["nets"]}
    movers = {tps[n] for n in list(TP_ANCHOR) + sorted(grouped)}
    cy_all = courtyards(board)
    pads_all = pad_boxes(board)
    segs = [(bxy(s, "start"), bxy(s, "end"), float(find(s, "width")[1]) / 2, net_of(s))
            for s in findall(board, "segment") if uq(find(s, "layer")[1]) == "F.Cu"]
    vias = [(bxy(v, "at"), float(find(v, "size")[1]) / 2, net_of(v)) for v in findall(board, "via")]
    # pads of the test pads being moved are not obstacles (they are about to move)
    tp_boxes = {}
    for r in movers:
        tp_boxes[r] = cy_all.get(r)

    def seg_d(pt, a, b2):
        L2 = (b2[0] - a[0]) ** 2 + (b2[1] - a[1]) ** 2
        u = 0 if L2 == 0 else max(0, min(1, ((pt[0] - a[0]) * (b2[0] - a[0]) + (pt[1] - a[1]) * (b2[1] - a[1])) / L2))
        return math.dist(pt, (a[0] + u * (b2[0] - a[0]), a[1] + u * (b2[1] - a[1])))

    placed = []   # (x, y, net) already placed in this pass

    def spot(x, y, net):
        """None if blocked, else True when the spot sits on the net's own F.Cu track."""
        for r, b in cy_all.items():
            if r in movers:
                continue
            if x - 0.55 < b[2] and x + 0.55 > b[0] and y - 0.55 < b[3] and y + 0.55 > b[1]:
                return None
        for px, py, pn in placed:
            if math.dist((x, y), (px, py)) < 1.15:
                return None
        moved_pts = {(round((b[0] + b[2]) / 2, 2), round((b[1] + b[3]) / 2, 2)) for b in tp_boxes.values() if b}
        for ls, pn, x0, y0, x1, y1 in pads_all:
            if pn == net or not ("F.Cu" in ls or "*.Cu" in ls):
                continue
            if (round((x0 + x1) / 2, 2), round((y0 + y1) / 2, 2)) in moved_pts:
                continue
            d = math.hypot(max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1)) - 0.25
            if d < (2.1 if (is_poe(net) != is_poe(pn) and pn) else 0.3):
                return None
        on = False
        for sa, sb, hw, sn in segs:
            if sn == net:
                on = on or seg_d((x, y), sa, sb) < hw
            elif seg_d((x, y), sa, sb) - hw - 0.25 < 0.2:
                return None
        if any(math.dist((x, y), c) - r - 0.25 < 0.2 for c, r, vn in vias if vn != net):
            return None
        return on

    # existing silkscreen texts (labels of kept parts, board texts) as boxes, for the label room check
    silk = []
    for fp in findall(board, "footprint"):
        r = ref_of(fp)
        if r in movers:
            continue
        at = find(fp, "at")
        X, Y, rot = float(at[1]) - OX, float(at[2]) - OY, float(at[3]) if len(at) > 3 else 0.0
        rp = [x for x in findall(fp, "property") if uq(x[1]) == "Reference"][0]
        ra = find(rp, "at")
        if ra is not None and not find(rp, "hide") and find(rp, "layer") and uq(find(rp, "layer")[1]) == "F.SilkS":
            t_ = math.radians(rot)
            gx = X + float(ra[1]) * math.cos(t_) + float(ra[2]) * math.sin(t_)
            gy = Y - float(ra[1]) * math.sin(t_) + float(ra[2]) * math.cos(t_)
            w, h = len(r) * 0.66 + 0.2, 1.0
            if round(float(ra[3]) if len(ra) > 3 else 0) % 180 == 90:
                w, h = h, w
            silk.append((gx - w / 2, gy - h / 2, gx + w / 2, gy + h / 2))
    for tx in findall(board, "gr_text"):
        if uq(find(tx, "layer")[1]) == "F.SilkS":
            at = find(tx, "at")
            w, h = len(uq(tx[1])) * 0.66 + 0.2, 1.0
            if round(float(at[3]) if len(at) > 3 else 0) % 180 == 90:
                w, h = h, w
            gx, gy = float(at[1]) - OX, float(at[2]) - OY
            silk.append((gx - w / 2, gy - h / 2, gx + w / 2, gy + h / 2))

    def label_room(pts, horiz, shorts):
        """each short 0.8 mm label (its width + clearance, 1.1 mm tall) beside its pad, all on one side"""
        sides = [(0, -1.25), (0, 1.25)] if horiz else [(-1.45, 0), (1.45, 0)]
        for dx, dy in sides:
            good = True
            for (px, py), s_ in zip(pts, shorts):
                hw = (len(s_) * 0.66 + 0.2) / 2
                bx = (px + dx - hw, py + dy - 0.55, px + dx + hw, py + dy + 0.55)
                if any(bx[0] < b[2] and bx[2] > b[0] and bx[1] < b[3] and bx[3] > b[1] for r, b in cy_all.items() if r not in movers):
                    good = False
                    break
                if any(bx[0] < x1 + 0.15 and bx[2] > x0 - 0.15 and bx[1] < y1 + 0.15 and bx[3] > y0 - 0.15 for ls, pn, x0, y0, x1, y1 in pads_all if "F.Cu" in ls or "*.Cu" in ls):
                    good = False
                    break
                if any(math.hypot(max(bx[0] - c[0], 0, c[0] - bx[2]), max(bx[1] - c[1], 0, c[1] - bx[3])) < r + 0.15 for c, r, vn in vias):
                    good = False
                    break
                if any(bx[0] < s_[2] and bx[2] > s_[0] and bx[1] < s_[3] and bx[3] > s_[1] for s_ in silk):
                    good = False
                    break
            if good:
                return (dx, dy)
        return None

    def put(ref, x, y, net):
        at = find(fps[ref], "at")
        at[1], at[2] = gen_pcb.f(OX + x), gen_pcb.f(OY + y)
        del at[3:]
        placed.append((x, y, net))

    for gname, g in TP_GROUPS.items():
        nets = [gen_pcb.bnet(n) for n in g["nets"]]
        x0, y0, x1, y1 = g["search"]
        ax, ay = g["anchor"]
        best = None
        for horiz in (True, False):
            for i in range(int((x1 - x0) / 0.1) + 1):
                for j in range(int((y1 - y0) / 0.1) + 1):
                    x, y = x0 + i * 0.1, y0 + j * 0.1
                    pts = [(x + k * g["pitch"], y) if horiz else (x, y + k * g["pitch"]) for k in range(len(nets))]
                    res = [spot(px, py, n) for (px, py), n in zip(pts, nets)]
                    if any(r is None for r in res):
                        continue
                    side = label_room(pts, horiz, g["short"]) if g.get("short") else None
                    if g.get("short") and side is None:
                        continue
                    cx = sum(p[0] for p in pts) / len(pts)
                    cyy = sum(p[1] for p in pts) / len(pts)
                    score = math.dist((cx, cyy), (ax, ay)) - 0.5 * sum(1 for r in res if r)
                    if best is None or score < best[0]:
                        best = (score, pts, side, horiz)
        if best is None:
            print(f"WARNING: no free row for test pad group {gname}")
            continue
        for (px, py), n in zip(best[1], g["nets"]):
            put(tps[n], px, py, gen_pcb.bnet(n))
        # labels: the short name right beside each pad, on the side checked for room, and the group's name before the row
        dx, dy = best[2] or (0, -1.25)
        p0, p1 = best[1][0], best[1][1]
        ux, uy = (p0[0] - p1[0]), (p0[1] - p1[1])
        L = math.hypot(ux, uy) or 1
        g["placed_labels"] = [(s_, px + dx, py + dy) for (px, py), s_ in zip(best[1], g["short"])]
        g["placed_labels"].append((g["name"], p0[0] + dx + ux / L * (0.65 + 0.45 + 0.33 * len(g["name"]) + 0.1), p0[1] + dy + uy / L * (0.65 + 0.45 + 0.33 * len(g["name"]) + 0.1)))
        print(f"test pad group {gname}: {', '.join(tps[n] + ' ' + n for n in g['nets'])} in a row from "
              f"({best[1][0][0]:.1f}, {best[1][0][1]:.1f}) to ({best[1][-1][0]:.1f}, {best[1][-1][1]:.1f})")

    for netname, (ax, ay) in TP_ANCHOR.items():
        if netname in grouped:
            continue
        ref = tps[netname]
        net = gen_pcb.bnet(netname)
        best = None
        for i in range(-30, 31):
            for j in range(-30, 31):
                x, y = ax + i * 0.1, ay + j * 0.1
                r = spot(x, y, net)
                if r is None:
                    continue
                d = math.dist((x, y), (ax, ay)) - (5.0 if r else 0.0)
                if best is None or d < best[0]:
                    best = (d, x, y)
        if best is None:
            print(f"WARNING: no free spot for {ref} near {ax}, {ay}")
            continue
        put(ref, best[1], best[2], net)
    return movers


def main():
    nl = json.load(open(os.path.join(ROOT, "design", "netlist.json")))
    comps = {c["ref"]: c for c in nl["components"]}
    board = parse(open(BASE, encoding="utf-8").read())

    # --- layers and stackup ---------------------------------------------------------------------
    layers = find(board, "layers")
    if not any(isinstance(l, list) and len(l) > 1 and uq(l[1]) == "In1.Cu" for l in layers[1:]):
        i = next(k for k, l in enumerate(layers) if isinstance(l, list) and len(l) > 1 and uq(l[1]) == "B.Cu")
        layers[i:i] = [["4", q("In1.Cu"), "signal"], ["6", q("In2.Cu"), "signal"]]   # KiCad wants them between F.Cu and B.Cu
    setup = find(board, "setup")
    k = next(k for k, it in enumerate(setup) if isinstance(it, list) and it[0] == "stackup")
    setup[k] = parse(STACKUP)
    tb = find(board, "title_block")
    if tb is not None:
        for it in tb[1:]:
            if isinstance(it, list) and it[0] == "title":
                it[1] = q("RF-Power-Monitor rev3")
            elif isinstance(it, list) and it[0] == "date":
                it[1] = q("2026-11-28")
            elif isinstance(it, list) and it[0] == "rev":
                it[1] = q("3.0")

    # --- footprints: remove, move, renet ----------------------------------------------------------
    for fp in list(findall(board, "footprint")):
        r = ref_of(fp)
        if r in REMOVE:
            board.remove(fp)
            continue
        if r in MOVE:
            x, y, rot = MOVE[r]
            at = find(fp, "at")
            old = float(at[3]) if len(at) > 3 else 0.0
            del at[1:]
            at += [gen_pcb.f(OX + x), gen_pcb.f(OY + y)] + ([gen_pcb.f(rot)] if rot else [])
            for it in fp:
                if isinstance(it, list) and it[0] in ("pad", "property", "fp_text"):
                    gen_pcb.rotate_at(it, rot - old)
        c = comps.get(r)
        if c is None:
            sys.exit(f"{r} is on rev 2's board but not in the rev 3 netlist")
        for pad in findall(fp, "pad"):
            num = uq(pad[1])
            for old in findall(pad, "net"):
                pad.remove(old)
            net = c["pins"].get(num)
            if net:
                pad.append(["net", q(gen_pcb.bnet(net))])
        for p in findall(fp, "path"):
            pass
        for it in fp:
            if isinstance(it, list) and it[0] == "sheetfile":
                it[1] = q(NAME + ".kicad_sch")

    # --- copper: remove PoE nets and whatever crosses the PD area, then dangling stubs ----------------
    def doomed(node):
        n = net_of(node)
        if n.startswith("/POE_") or n in ("/VSEC", "/SNUB", "/FB_INJ", "/FB_REF", "/FB_COMP", "/YC1", "/YC2", "/FB_OPTO_A", "/FB_OPTO_K"):
            return True
        if node[0] == "via":
            return in_region(*bxy(node, "at"))
        if node[0] == "arc":
            return seg_in_region(bxy(node, "start"), bxy(node, "mid")) or seg_in_region(bxy(node, "mid"), bxy(node, "end"))
        return seg_in_region(bxy(node, "start"), bxy(node, "end"))

    removed = 0
    for node in list(board):
        if isinstance(node, list) and node and node[0] in ("segment", "arc", "via") and doomed(node):
            board.remove(node)
            removed += 1

    # new footprints (before the stub clean-up, so their pads count as connections)
    pcm = gen_sch.pcm_parts(nl)
    have = {ref_of(fp) for fp in findall(board, "footprint")}
    added = []
    for c in nl["components"]:
        if c["ref"] in have:
            continue
        gnets = {n: g["anchor"] for g in TP_GROUPS.values() for n in g["nets"]}
        if c["ref"].startswith("TP") and (c["pins"]["1"] in TP_ANCHOR or c["pins"]["1"] in gnets):
            x, y = TP_ANCHOR.get(c["pins"]["1"]) or gnets[c["pins"]["1"]]
            board.insert(len(board) - 1, parse(gen_pcb.place_fp(c, c["fp"], x, y, 0, "F", gen_sch.U("sym", c["ref"]))))
            added.append(c["ref"])
            continue
        if c["ref"] not in PLACE:
            sys.exit(f"no placement for {c['ref']}")
        x, y, rot = PLACE[c["ref"]]
        fpid = pcm[c["ref"]][1] if c["ref"] in pcm else c["fp"]
        board.insert(len(board) - 1, parse(gen_pcb.place_fp(c, fpid, x, y, rot, "F", gen_sch.U("sym", c["ref"]))))
        added.append(c["ref"])

    tp_moved = place_test_pads(board, comps)
    # a part placed from rev 2's PCM footprint that carries no model line (0402WGF2202TCE) gets the model
    # from rev 2's installed package, the same path every other rev 2 part on this board uses
    pcm3d = os.path.join(KDIR, "lib", "pcm", "3dmodels", "rf-power-monitor-rev2.3dshapes")
    for fp in findall(board, "footprint"):
        lib = uq(fp[1])
        if lib.startswith("PCM_rf-power-monitor-rev2:") and not findall(fp, "model"):
            name = lib.split(":", 1)[1].lower()
            for cand in (name + "-mpn.step", name + ".step"):
                if os.path.exists(os.path.join(pcm3d, cand)):
                    fp.insert(len(fp), parse(f'(model "${{KICAD10_3RD_PARTY}}/3dmodels/inc_adom_wiki_thekingofchaos_rf-power-monitor-rev2/'
                                             f'rf-power-monitor-rev2.3dshapes/{cand}" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))'))
                    print(f"3D model bound for {ref_of(fp)}: {cand}")
                    break

    pads = pad_boxes(board)
    stubs = 0
    while True:
        tracks = [n for n in board if isinstance(n, list) and n and n[0] in ("segment", "arc")]
        vias = [n for n in board if isinstance(n, list) and n and n[0] == "via"]
        ends = {}
        for t in tracks:
            lay = uq(find(t, "layer")[1])
            for kx in ("start", "end"):
                p = bxy(t, kx)
                ends.setdefault((lay, round(p[0], 3), round(p[1], 3)), []).append(t)
        via_pts = {(round(bxy(v, "at")[0], 3), round(bxy(v, "at")[1], 3)) for v in vias}

        def connected(t, kx):
            lay = uq(find(t, "layer")[1])
            p = bxy(t, kx)
            key = (lay, round(p[0], 3), round(p[1], 3))
            if len(ends.get(key, [])) > 1 or (key[1], key[2]) in via_pts:
                return True
            for ls, net, x0, y0, x1, y1 in pads:
                if (lay in ls or "*.Cu" in ls) and x0 - 0.01 <= p[0] <= x1 + 0.01 and y0 - 0.01 <= p[1] <= y1 + 0.01:
                    return True
            # a T onto the middle of another track of the same layer
            for o in tracks:
                if o is t or uq(find(o, "layer")[1]) != lay or o[0] != "segment":
                    continue
                a, b = bxy(o, "start"), bxy(o, "end")
                L = math.dist(a, b)
                if L < 1e-6:
                    continue
                u = ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / L ** 2
                if 0 <= u <= 1 and math.dist(p, (a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1]))) < 0.01:
                    return True
            return False

        dead = [t for t in tracks if not (connected(t, "start") and connected(t, "end"))]
        # vias with no track left on them (GND vias stitch pours: kept)
        tpts = {(round(p[0], 3), round(p[1], 3)) for t in tracks for p in (bxy(t, "start"), bxy(t, "end"))}
        dead += [v for v in vias if net_of(v) != "GND" and (round(bxy(v, "at")[0], 3), round(bxy(v, "at")[1], 3)) not in tpts]
        if not dead:
            break
        for d in dead:
            board.remove(d)
        stubs += len(dead)

    # zones: drop stale fills (the pour step refills)
    for z in findall(board, "zone"):
        for fpoly in findall(z, "filled_polygon"):
            z.remove(fpoly)
    # inner planes and the PD primary pours from aiflow/spec.json "pours" (rev 2's outer GND pour is kept as it is)
    spec = json.load(open(os.path.join(ROOT, "aiflow", "spec.json")))
    rev2_zone = findall(board, "zone")[0]
    outline_pts = find(find(rev2_zone, "polygon"), "pts")
    for k, pz in enumerate(spec["pours"]):
        if pz["net"] == "GND" and set(pz["layers"]) == {"F.Cu", "B.Cu"}:
            continue
        pts = outline_pts if pz.get("outline") else ["pts"] + [["xy", gen_pcb.f(x), gen_pcb.f(y)] for x, y in pz["polygon"]]
        conn = "(connect_pads yes (clearance 0.1))" if pz.get("connection") == "solid" else "(connect_pads (clearance 0.1))"
        fill = (f'(fill yes (thermal_gap {pz.get("thermalGap", 0.3)}) (thermal_bridge_width {pz.get("thermalBridge", 0.35)}) (island_removal_mode 0))')
        z = parse(f'(zone (net {q(pz["net"])}) (layers {" ".join(q(l) for l in pz["layers"])}) (uuid {q(str(uuid.uuid5(gen_sch.NS, "zone/" + pz["name"])))}) '
                  f'(name {q(pz["name"])}) (hatch edge 0.5) (priority {pz.get("priority", 0)}) {conn} (min_thickness 0.25) {fill} (polygon {dump(pts)}))')
        board.insert(len(board) - 1, z)

    # silkscreen for the new and moved parts (rev3_silk.py)
    import rev3_silk
    targets = set(added) | set(MOVE) | set(tp_moved)
    tpref = {c["pins"]["1"]: r for r, c in comps.items() if r.startswith("TP")}
    groups = [([tpref[n] for n in g["nets"]], g.get("placed_labels") or g["label"], g.get("short")) for g in TP_GROUPS.values()]
    labelled, hidden = rev3_silk.apply(board, targets, in_region, OX, OY, groups)
    dz = rev3_silk.danger_labels(board, OX, OY)
    print(f"mains danger labels (front, back): {dz}")
    print(f"silkscreen: {len(labelled)} labels placed, {len(hidden)} references hidden (fab drawing only): {' '.join(sorted(hidden))}")

    out = os.path.join(KDIR, NAME + ".kicad_pcb")
    open(out, "w", encoding="utf-8").write(dump(board) + "\n")
    pack = open(os.path.join(ROOT, "aiflow-run", "rules", "jlcpcb-4L.kicad_dru")).read()
    extra = open(os.path.join(HERE, "isolation.kicad_dru")).read()
    open(os.path.join(KDIR, NAME + ".kicad_dru"), "w").write(pack.rstrip() + "\n\n" + extra.rstrip() + "\n" + YC_RULES)
    # refill the zones with KiCad's own filler (the router counts a pad inside its net's fill as joined)
    try:
        import pcbnew
        pb = pcbnew.LoadBoard(out)
        pcbnew.ZONE_FILLER(pb).Fill(list(pb.Zones()))
        pb.Save(out)
        fill = f", zones refilled ({pb.GetCopperLayerCount()} copper layers)"
    except ImportError:
        fill = ", zones NOT refilled (no pcbnew Python)"
    print(f"wrote {out}{fill}: removed U2, added {len(added)} parts, moved {sorted(MOVE)}, removed {removed} copper items "
          f"in the PD area and {stubs} dangling stubs")


if __name__ == "__main__":
    main()
