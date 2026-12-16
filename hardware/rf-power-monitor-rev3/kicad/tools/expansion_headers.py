#!/usr/bin/env python3
"""One-shot (applied 2026-12-16, do not run on a board that already has J5/J6): places the expansion headers
J5 (I2C) and J6 (inputs) with R42/R43 on the routed board and routes their signal nets with a small A* grid
router on F.Cu/B.Cu that keeps every other net's copper at its class clearance. Kept to show how the copper
came about. usage (from kicad/): GRID=0.05 python3 tools/expansion_headers.py rf-power-monitor-rev3.kicad_pcb out.kicad_pcb --pins 3,5
"""
import heapq, math, re, sys
import pcbnew

SRC, DST = sys.argv[1], sys.argv[2]
PINS = (sys.argv[sys.argv.index("--pins") + 1].split(",") if "--pins" in sys.argv else None)
KDIR = SRC.rsplit("/", 1)[0]
OFF = 100.0
FM, TM = pcbnew.FromMM, pcbnew.ToMM


def V(x, y):
    return pcbnew.VECTOR2I(FM(x + OFF), FM(y + OFF))


def P(v):
    return (TM(v.x) - OFF, TM(v.y) - OFF)


b = pcbnew.LoadBoard(SRC)
sch = open(SRC.replace(".kicad_pcb", ".kicad_sch")).read()


def sym_uuid(ref):
    i = sch.find(f'(property "Reference" "{ref}"')
    st = sch.rfind("(symbol (lib_id", 0, i)
    if st < 0:
        st = sch.rfind("(symbol\n", 0, i)
    m = re.search(r'\(uuid "([^"]+)"\)', sch[st:i])
    return m.group(1)


def net(name):
    n = b.FindNet(name)
    if n is None:
        n = pcbnew.NETINFO_ITEM(b, name)
        b.Add(n)
    return n


# ---------------------------------------------------------------- footprints
HDR = ("/usr/share/kicad/footprints/Connector_PinHeader_2.54mm.pretty", "PinHeader_1x04_P2.54mm_Vertical")
RLIB = (f"{KDIR}/lib/pcm/footprints/rf-power-monitor-rev2.pretty", "R_0402_1005Metric_0402WGF1003TCE")
r31 = b.FindFootprintByReference("R31")


def add_fp(lib, ref, value, x, y, rot, nets, fpid, dnp=False, fields=None):
    f = pcbnew.FootprintLoad(*lib)
    f.SetFPIDAsString(fpid)
    f.SetReference(ref)
    f.SetValue(value)
    f.SetPosition(V(x, y))
    f.SetOrientationDegrees(rot)
    f.SetPath(pcbnew.KIID_PATH("/" + sym_uuid(ref)))
    f.SetSheetname("/")
    f.SetSheetfile("rf-power-monitor-rev3.kicad_sch")
    if dnp:
        f.SetExcludedFromBOM(True)
        f.SetExcludedFromPosFiles(True)
    for k, v in (fields or {}).items():
        f.SetField(k, v)
        fl = f.GetField(k)
        fl.SetVisible(False)
        fl.SetLayer(pcbnew.F_Fab)
    b.Add(f)
    for p in f.Pads():
        if p.GetNumber() in nets:
            p.SetNet(net(nets[p.GetNumber()]))
    f.Reference().SetTextSize(pcbnew.VECTOR2I(FM(0.8), FM(0.8)))
    f.Reference().SetTextThickness(FM(0.15))
    return f


J6Y, J6X = 32.5, 86.0          # inputs: pin 1 left, row along x
J5Y, J5X = 61.2, 39.95         # I2C: pin 1 right (GND); the GND via at (33.6, 58.8) sits between the SCL and SDA labels
j6 = add_fp(HDR, "J6", "INPUTS", J6X, J6Y, 90, {"1": "+3V3", "2": "/EXT_IN1", "3": "/EXT_IN2", "4": "GND"},
            "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical", dnp=True)
j5 = add_fp(HDR, "J5", "I2C", J5X, J5Y, -90, {"1": "GND", "2": "+3V3", "3": "/I2C_SDA", "4": "/I2C_SCL"},
            "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical", dnp=True)
RF = {"MPN": "0402WGF1001TCE", "LCSC": "C11702"}
r42 = add_fp(RLIB, "R42", "1k", J6X + 2.54, J6Y - 3.0, 90, {"1": "/EXT_IN1", "2": "/IN1"},
             "PCM_rf-power-monitor-rev2:R_0402_1005Metric_0402WGF1003TCE", fields=RF)
r43 = add_fp(RLIB, "R43", "1k", J6X + 5.08, J6Y - 3.0, 90, {"1": "/EXT_IN2", "2": "/IN2"},
             "PCM_rf-power-monitor-rev2:R_0402_1005Metric_0402WGF1003TCE", fields=RF)
for f in (j5, j6, r42, r43):
    print("placed", f.GetReference(), [(p.GetNumber(), tuple(round(c, 2) for c in P(p.GetPosition())), p.GetNetname())
                                       for p in f.Pads()])

u4 = b.FindFootprintByReference("U4")
GPIO = {"38": "GP26", "40": "GP28", "2": "GP0", "3": "GP1", "4": "GP2", "5": "GP3", "8": "GP6", "9": "GP7",
        "11": "GP8", "12": "GP9", "13": "GP10", "14": "GP11"}

# ---------------------------------------------------------------- router
G = float(__import__("os").environ.get("GRID", "0.1"))
W = 0.15
VIA_D, VIA_H = 0.5, 0.25
LAYERS = [pcbnew.F_Cu, pcbnew.B_Cu]
ALL_CU = [pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]
edge = b.GetBoardEdgesBoundingBox()


def clearance_for(item_net):
    nc = item_net.GetNetClassName() if item_net else ""
    if "PoE" in nc or item_net.GetNetname() == "CHASSIS":
        return 2.0
    if "Mains" in nc:
        return 6.5
    if "Power" in nc:
        return 0.2
    return 0.15


def obstacles(layer, own, skip=None):
    """(shape, clearance) of every copper item on layer not on net own; zone fills of the big pours are skipped
    (they are refilled), other zones count."""
    out = []
    for t in b.GetTracks():
        if t.GetNetname() == own:
            continue
        if t.GetClass() == "PCB_VIA":
            if not t.IsOnLayer(layer):
                continue
        elif t.GetLayer() != layer:
            continue
        out.append((t.GetEffectiveShape(layer), clearance_for(t.GetNet()), t.GetBoundingBox()))
    for f in b.GetFootprints():
        for p in f.Pads():
            if p.GetNetname() == own and own or (skip is not None and p.m_Uuid.AsString() == skip):
                continue
            if p.IsOnLayer(layer):
                out.append((p.GetEffectiveShape(layer), clearance_for(p.GetNet()), p.GetBoundingBox()))
            if p.HasHole():
                out.append((p.GetEffectiveHoleShape(), 0.3, p.GetBoundingBox()))
    for z in b.Zones():
        if z.GetIsRuleArea():
            if z.IsOnLayer(layer) and z.GetDoNotAllowTracks():
                out.append((z.Outline(), 0.0, z.GetBoundingBox()))
            continue
        if z.GetNetname() in ("GND", "+3V3") or z.GetNetname() == own or not z.IsOnLayer(layer):
            continue
        out.append((z.Outline(), clearance_for(z.GetNet()), z.GetBoundingBox()))
    return out


class Grid:
    def __init__(self, x0, y0, x1, y1, own, skip=None):
        self.x0, self.y0 = x0, y0
        self.nx, self.ny = int((x1 - x0) / G) + 1, int((y1 - y0) / G) + 1
        self.own = own
        self.block = {}    # (layer, r) -> set of blocked cells for a circle of radius r
        self.obs = {L: obstacles(L, own, skip) for L in ALL_CU}

    def xy(self, i, j):
        return self.x0 + i * G, self.y0 + j * G

    def blocked(self, layer, r):
        key = (layer, r)
        if key in self.block:
            return self.block[key]
        bl = set()
        for shape, cl, bb in self.obs[layer]:
            m = r + cl + 0.01
            bx0, by0 = TM(bb.GetLeft()) - OFF - m, TM(bb.GetTop()) - OFF - m
            bx1, by1 = TM(bb.GetRight()) - OFF + m, TM(bb.GetBottom()) - OFF + m
            i0, i1 = max(0, int((bx0 - self.x0) / G)), min(self.nx - 1, int((bx1 - self.x0) / G) + 1)
            j0, j1 = max(0, int((by0 - self.y0) / G)), min(self.ny - 1, int((by1 - self.y0) / G) + 1)
            for i in range(i0, i1 + 1):
                for j in range(j0, j1 + 1):
                    if (i, j) in bl:
                        continue
                    x, y = self.xy(i, j)
                    c = pcbnew.SHAPE_CIRCLE(V(x, y), FM(r))
                    if shape.Collide(c, FM(cl + 0.01)):
                        bl.add((i, j))
        # board edge: 0.5 mm
        for i in range(self.nx):
            for j in range(self.ny):
                x, y = self.xy(i, j)
                if x < 0.5 + r or y < 0.5 + r or x > TM(edge.GetWidth()) - 0.5 - r or y > TM(edge.GetHeight()) - 0.5 - r:
                    bl.add((i, j))
        self.block[key] = bl
        return bl

    def cell(self, x, y):
        return int(round((x - self.x0) / G)), int(round((y - self.y0) / G))


def route(grid, starts, targets, via_cost=2.0):
    """starts/targets: sets of (layer_index, i, j). Returns the cell path. No via within 0.45 mm of a start or
    target cell (keeps vias off the SMD pads)."""
    trk = [grid.blocked(L, W / 2) for L in LAYERS]
    via = set().union(*[grid.blocked(L, VIA_D / 2) for L in ALL_CU])
    for c in set(starts) | set(targets):
        rr = int(((0.45 if c in targets else 0.1) + VIA_D / 2) / G + 0.999)
        for di in range(-rr, rr + 1):
            for dj in range(-rr, rr + 1):
                via.add((c[1] + di, c[2] + dj))
    tlist = list(targets)

    def h(n):
        return min(math.hypot(n[1] - t[1], n[2] - t[2]) for t in tlist[:50]) * G if len(tlist) < 50 else 0

    openq, came, cost = [], {}, {}
    for s in starts:
        cost[s] = 0
        heapq.heappush(openq, (h(s), 0, s, None))
    D8 = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]
    while openq:
        f, g, n, d = heapq.heappop(openq)
        if g > cost.get(n, 1e9):
            continue
        if n in targets:
            path = [n]
            while path[-1] in came:
                path.append(came[path[-1]])
            return path[::-1], g
        L, i, j = n
        for di, dj in D8:
            m = (L, i + di, j + dj)
            if not (0 <= m[1] < grid.nx and 0 <= m[2] < grid.ny):
                continue
            if (m[1], m[2]) in trk[L] and m not in targets:
                continue
            step = G * (1.4142 if di and dj else 1.0)
            if d is not None and d != (di, dj):
                step += 0.05
            ng = g + step + (0.02 if L == 0 else 0)  # slight preference for the bottom layer away from parts
            if ng < cost.get(m, 1e9):
                cost[m] = ng
                came[m] = n
                heapq.heappush(openq, (ng + h(m), ng, m, (di, dj)))
        m = (1 - L, i, j)
        if (i, j) not in via and (i, j) not in trk[1 - L]:
            ng = g + via_cost
            if ng < cost.get(m, 1e9):
                cost[m] = ng
                came[m] = n
                heapq.heappush(openq, (ng + h(m), ng, m, None))
    return None, None


def pad_cells(grid, pad, li):
    """cells inside a pad on layer index li"""
    shape = pad.GetEffectiveShape(LAYERS[li])
    bb = pad.GetBoundingBox()
    out = set()
    x0, y0 = TM(bb.GetLeft()) - OFF, TM(bb.GetTop()) - OFF
    x1, y1 = TM(bb.GetRight()) - OFF, TM(bb.GetBottom()) - OFF
    i0, j0 = grid.cell(x0, y0)
    i1, j1 = grid.cell(x1, y1)
    for i in range(i0, i1 + 1):
        for j in range(j0, j1 + 1):
            x, y = grid.xy(i, j)
            if shape.Collide(pcbnew.SHAPE_CIRCLE(V(x, y), FM(0.01)), 0):
                out.add((li, i, j))
    return out


def net_cells(grid, netname):
    """cells on the copper (pads, vias, track centre lines) of an existing net, both outer layers"""
    out = set()
    for li, L in enumerate(LAYERS):
        for f in b.GetFootprints():
            if f.GetReference() in ("J5", "J6"):
                continue
            for p in f.Pads():
                if p.GetNetname() == netname and p.IsOnLayer(L):
                    out |= pad_cells(grid, p, li)
        for t in b.GetTracks():
            if t.GetNetname() != netname:
                continue
            if t.GetClass() == "PCB_VIA":
                x, y = P(t.GetPosition())
                i, j = grid.cell(x, y)
                out.add((li, i, j))
            elif t.GetLayer() == L:
                (xa, ya), (xb, yb) = P(t.GetStart()), P(t.GetEnd())
                n = max(1, int(math.hypot(xb - xa, yb - ya) / (G / 2)))
                for k in range(n + 1):
                    x, y = xa + (xb - xa) * k / n, ya + (yb - ya) * k / n
                    i, j = grid.cell(x, y)
                    gx, gy = grid.xy(i, j)
                    if math.hypot(gx - x, gy - y) < 0.03:
                        out.add((li, i, j))
    return {c for c in out if 0 <= c[1] < grid.nx and 0 <= c[2] < grid.ny}


def commit(grid, path, netname, start_xy=None, end_xy=None):
    """path cells -> tracks and vias; start_xy/end_xy: exact pad centres joined to the first/last cell"""
    nt = net(netname)
    pts = [(c[0], *grid.xy(c[1], c[2])) for c in path]
    if start_xy:
        pts.insert(0, (pts[0][0], *start_xy))
    if end_xy:
        pts.append((pts[-1][0], *end_xy))
    # split into runs per layer, then merge collinear points
    runs, cur = [], [pts[0]]
    vias = []
    for p in pts[1:]:
        if p[0] != cur[-1][0]:
            runs.append(cur)
            vias.append((p[1], p[2]))
            cur = [p]
        else:
            cur.append(p)
    runs.append(cur)
    n = 0
    for run in runs:
        simp = [run[0]]
        for k in range(1, len(run) - 1):
            a, c, d = simp[-1], run[k], run[k + 1]
            if abs((c[1] - a[1]) * (d[2] - a[2]) - (c[2] - a[2]) * (d[1] - a[1])) > 1e-6:
                simp.append(c)
        simp.append(run[-1])
        for a, c in zip(simp, simp[1:]):
            if abs(a[1] - c[1]) < 1e-6 and abs(a[2] - c[2]) < 1e-6:
                continue
            t = pcbnew.PCB_TRACK(b)
            t.SetStart(V(a[1], a[2]))
            t.SetEnd(V(c[1], c[2]))
            t.SetWidth(FM(W))
            t.SetLayer(LAYERS[a[0]])
            t.SetNet(nt)
            b.Add(t)
            n += 1
    for x, y in vias:
        v = pcbnew.PCB_VIA(b)
        v.SetPosition(V(x, y))
        v.SetWidth(FM(VIA_D))
        v.SetDrill(FM(VIA_H))
        v.SetNet(nt)
        b.Add(v)
    return n, len(vias)


def pad_xy(f, num):
    for p in f.Pads():
        if p.GetNumber() == num:
            return p


def length(path):
    return sum(G * (1.4142 if a[1] != c[1] and a[2] != c[2] else 1.0) if a[0] == c[0] else 0 for a, c in zip(path, path[1:]))


# --- J6 pads to R42/R43 pad 1 (EXT_IN), straight on F.Cu
for jp, r, nm in (("2", r42, "/EXT_IN1"), ("3", r43, "/EXT_IN2")):
    g = Grid(80, 24, 99.5, 37, nm)
    s = pad_cells(g, pad_xy(j6 if True else None, jp), 0)
    t = pad_cells(g, pad_xy(r, "1"), 0)
    path, _ = route(g, s, t, via_cost=5)
    print(nm, "len", round(length(path), 2), "tracks/vias", commit(g, path, nm, P(pad_xy(j6, jp).GetPosition()),
                                                                     P(pad_xy(r, "1").GetPosition())))

# --- U4 GPIO to R42/R43 pad 2 (IN): pick the pins
cands = PINS or [k for k in GPIO]
chosen = []
for k, (nm, r) in enumerate((("/IN1", r42), ("/IN2", r43))):
    best = None
    for pin in ([PINS[k]] if PINS else cands):
        if pin in chosen:
            continue
        pad = pad_xy(u4, pin)
        if pad.GetNetname():
            continue
        g = Grid(58, 4, 99.5, 40, nm, pad.m_Uuid.AsString())
        t = pad_cells(g, pad_xy(r, "2"), 0)
        s = pad_cells(g, pad, 0)
        path, cost = route(g, s, t)
        print(f"  {nm} from U4.{pin} ({GPIO[pin]}):", "no route" if path is None else
              f"len {length(path):.1f} mm, vias {sum(1 for a, c in zip(path, path[1:]) if a[0] != c[0])}, cost {cost:.1f}")
        if path and (best is None or cost < best[1]):
            best = (pin, cost, path, g)
    pin, cost, path, g = best
    chosen.append(pin)
    pad = pad_xy(u4, pin)
    pad.SetNet(net(nm))
    print(nm, "->", pin, GPIO[pin], commit(g, path, nm, P(pad.GetPosition()), P(pad_xy(r, "2").GetPosition())))

# --- J5 SDA/SCL to the existing I2C nets
for jp, nm in (("3", "/I2C_SDA"), ("4", "/I2C_SCL")):
    g = Grid(0.5, 40, 50, 63.5, nm)
    s = pad_cells(g, pad_xy(j5, jp), 0) | pad_cells(g, pad_xy(j5, jp), 1)
    t = net_cells(g, nm)
    path, cost = route(g, s, t)
    print(nm, "len", None if path is None else round(length(path), 2),
          commit(g, path, nm, P(pad_xy(j5, jp).GetPosition())) if path else "NO ROUTE")

print("CHOSEN", chosen)


def text(t, x, y, size=0.8, angle=0):
    tx = pcbnew.PCB_TEXT(b)
    tx.SetText(t)
    tx.SetPosition(V(x, y))
    tx.SetLayer(pcbnew.F_SilkS)
    tx.SetTextSize(pcbnew.VECTOR2I(FM(size), FM(size)))
    tx.SetTextThickness(FM(0.15))
    tx.SetTextAngleDegrees(angle)
    b.Add(tx)


for k, t in enumerate(("3V3", "IN1", "IN2", "GND")):
    text(t, J6X + 2.54 * k, J6Y + 2.25)
text("INPUTS", J6X + 3.81, J6Y + 3.35)
for k, t in enumerate(("GND", "3V3", "SDA", "SCL")):   # upright text would run into "MAINS ON": one column per pin
    text(t, J5X - 2.54 * k, J5Y - 2.75, angle=90)
for f, dx in ((r42, -1.05), (r43, 1.05)):
    fx, fy = P(f.GetPosition())
    f.Reference().SetPosition(V(fx + dx, fy))
    f.Reference().SetTextAngleDegrees(90)
for f, dx in ((j6, -2.6), (j5, 2.1)):
    fx, fy = P(f.GetPosition())
    f.Reference().SetPosition(V(fx + dx if f is j6 else fx + dx, fy))
    f.Reference().SetTextAngleDegrees(0)
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
b.Save(DST)
print("saved", DST)
