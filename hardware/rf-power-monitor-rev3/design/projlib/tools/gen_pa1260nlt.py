#!/usr/bin/env python3
"""PA1260NLT (Pulse EP13 SMT flyback): AI-generated footprint and simplified STEP model.

Source: Pulse P675.C (09/21) "High Frequency Wire Wound Transformers, EP13 Platforms - SMT",
page 2 (PA1260NL schematic: pri 3-4, sec 8,7 - 10,9, aux 2-1) and page 14 (PAXXXXNL mechanical,
standard pinout: pin 1 lower right, clockwise to pin 10 upper right, top view).
Dimensions used (mm): body 14.00 max x 17.65 max, height 12.32 max (12.07 max shown on the side
view; 12.32 used), 13.11 max top width; 10 leads, pitch 2.50, lead 0.70 +-0.05 at the body,
foot 1.22 +-0.05 wide; foot rows: inner 13.36, outer 18.16 (tip to tip); coplanarity 0.13.
Land pattern (own, IPC-7351 style, nominal): pad 1.50 x 3.20 at y = +-7.98 (heel 0.30 inside
13.36/2, toe 0.50 beyond 18.16/2), x = -5.0 .. +5.0.
Model: simplified boxes (body, 10 feet), no core/winding detail. AI-generated, labelled so.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.dirname(HERE)
NAME = "PA1260NLT"
PITCH, ROWY, PADW, PADL = 2.50, 7.98, 1.50, 3.20
xs = [5.0, 2.5, 0.0, -2.5, -5.0]          # pins 1..5 bottom row (y +), right to left
pads = [(i + 1, xs[i], ROWY) for i in range(5)] + [(6 + i, -5.0 + 2.5 * i, -ROWY) for i in range(5)]

# --- footprint ---------------------------------------------------------------------------
cy = 9.58 + 0.25
cx = 7.0 + 0.25
fp = [f'(footprint "{NAME}"', '\t(version 20241229)', '\t(generator "rev3-projlib-gen")', '\t(layer "F.Cu")',
      '\t(descr "Pulse PA1260NLT EP13 SMT flyback transformer, 10 pins, AI-generated from Pulse P675.C p.14 (see gen_pa1260nlt.py)")',
      '\t(tags "transformer flyback PoE EP13 Pulse")', '\t(attr smd)',
      f'\t(property "Reference" "T**" (at 0 {-cy - 1.2:.2f} 0) (layer "F.SilkS") (effects (font (size 1 1) (thickness 0.15))))',
      f'\t(property "Value" "{NAME}" (at 0 {cy + 1.2:.2f} 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))']
for (x1, y1, x2, y2, layer, w) in [(-7.0, -8.825, 7.0, 8.825, "F.Fab", 0.1), (-cx, -cy, cx, cy, "F.CrtYd", 0.05)]:
    fp.append(f'\t(fp_rect (start {x1} {y1}) (end {x2} {y2}) (stroke (width {w}) (type default)) (fill no) (layer "{layer}"))')
# silkscreen: body sides between the pad rows, pin-1 dot near pad 1 (lower right)
for sx in (-7.11, 7.11):
    fp.append(f'\t(fp_line (start {sx} -6.1) (end {sx} 6.1) (stroke (width 0.12) (type default)) (layer "F.SilkS"))')
fp.append('\t(fp_circle (center 6.2 9.4) (end 6.45 9.4) (stroke (width 0.12) (type default)) (fill yes) (layer "F.SilkS"))')
for n, x, y in pads:
    fp.append(f'\t(pad "{n}" smd roundrect (at {x} {y}) (size {PADW} {PADL}) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.15))')
fp.append(f'\t(model "${{KIPRJMOD}}/../design/projlib/3dmodels/{NAME}.step" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))')
fp.append(')')
os.makedirs(os.path.join(OUT, "projlib.pretty"), exist_ok=True)
open(os.path.join(OUT, "projlib.pretty", f"{NAME}.kicad_mod"), "w").write("\n".join(fp) + "\n")

# --- STEP (AP214, axis-aligned boxes as closed shells) ------------------------------------
ents = []


def add(s):
    ents.append(s)
    return len(ents)


def box(x0, y0, z0, x1, y1, z1):
    P = {}
    for i, x in enumerate((x0, x1)):
        for j, y in enumerate((y0, y1)):
            for k, z in enumerate((z0, z1)):
                cp = add(f"CARTESIAN_POINT('',({x:.4f},{y:.4f},{z:.4f}))")
                P[(i, j, k)] = (add(f"VERTEX_POINT('',#{cp})"), (x, y, z))
    E = {}

    def edge(a, b):
        key = tuple(sorted((a, b)))
        if key in E:
            return E[key]
        (va, pa), (vb, pb) = P[key[0]], P[key[1]]
        d = [pb[i] - pa[i] for i in range(3)]
        L = max(abs(c) for c in d)
        dr = add(f"DIRECTION('',({d[0]/L:.4f},{d[1]/L:.4f},{d[2]/L:.4f}))")
        vec = add(f"VECTOR('',#{dr},{L:.4f})")
        cp = add(f"CARTESIAN_POINT('',({pa[0]:.4f},{pa[1]:.4f},{pa[2]:.4f}))")
        ln = add(f"LINE('',#{cp},#{vec})")
        E[key] = add(f"EDGE_CURVE('',#{va},#{vb},#{ln},.T.)")
        return E[key]

    faces = [  # (corner loop, normal)
        ([(0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)], (0, 0, -1)), ([(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)], (0, 0, 1)),
        ([(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)], (0, -1, 0)), ([(0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)], (0, 1, 0)),
        ([(0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)], (-1, 0, 0)), ([(1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)], (1, 0, 0))]
    fids = []
    for loop, n in faces:
        oes = []
        for a, b in zip(loop, loop[1:] + loop[:1]):
            e = edge(a, b)
            same = tuple(sorted((a, b)))[0] == a
            oes.append(add(f"ORIENTED_EDGE('',*,*,#{e},{'.T.' if same else '.F.'})"))
        el = add(f"EDGE_LOOP('',({','.join('#%d' % o for o in oes)}))")
        fb = add(f"FACE_OUTER_BOUND('',#{el},.T.)")
        p0 = P[loop[0]][1]
        cp = add(f"CARTESIAN_POINT('',({p0[0]:.4f},{p0[1]:.4f},{p0[2]:.4f}))")
        nd = add(f"DIRECTION('',({n[0]:.1f},{n[1]:.1f},{n[2]:.1f}))")
        ref = (1, 0, 0) if n[0] == 0 else (0, 1, 0)
        rd = add(f"DIRECTION('',({ref[0]:.1f},{ref[1]:.1f},{ref[2]:.1f}))")
        ax = add(f"AXIS2_PLACEMENT_3D('',#{cp},#{nd},#{rd})")
        pl = add(f"PLANE('',#{ax})")
        fids.append(add(f"ADVANCED_FACE('',(#{fb}),#{pl},.T.)"))
    sh = add(f"CLOSED_SHELL('',({','.join('#%d' % f for f in fids)}))")
    return add(f"MANIFOLD_SOLID_BREP('',#{sh})")


solids = [box(-7.0, -6.68, 0.25, 7.0, 6.68, 12.32)]            # body (feet carry it 0.25 off the board)
for n, x, y in pads:
    sgn = 1 if y > 0 else -1
    yin, yout = sgn * 6.68, sgn * 9.08
    solids.append(box(x - 0.61, min(yin, yout), 0.0, x + 0.61, max(yin, yout), 0.25))   # foot 1.22 wide, 13.36..18.16
o = add("CARTESIAN_POINT('',(0.,0.,0.))")
z = add("DIRECTION('',(0.,0.,1.))")
xd = add("DIRECTION('',(1.,0.,0.))")
ax = add(f"AXIS2_PLACEMENT_3D('',#{o},#{z},#{xd})")
lu = add("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))")
au = add("(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))")
su = add("(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())")
unc = add(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-07),#{lu},'distance_accuracy_value','')")
ctx = add(f"(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{unc}))GLOBAL_UNIT_ASSIGNED_CONTEXT((#{lu},#{au},#{su}))REPRESENTATION_CONTEXT('',''))")
srep = add(f"ADVANCED_BREP_SHAPE_REPRESENTATION('{NAME}',({','.join('#%d' % s for s in solids)},#{ax}),#{ctx})")
appc = add("APPLICATION_CONTEXT('automotive_design')")
add(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#{appc})")
pc = add(f"PRODUCT_CONTEXT('',#{appc},'mechanical')")
prod = add(f"PRODUCT('{NAME}','{NAME}','AI-generated simplified model, Pulse P675.C p.14',(#{pc}))")
pdc = add(f"PRODUCT_DEFINITION_CONTEXT('part definition',#{appc},'design')")
pdf = add(f"PRODUCT_DEFINITION_FORMATION('','',#{prod})")
pd = add(f"PRODUCT_DEFINITION('design','',#{pdf},#{pdc})")
pds = add(f"PRODUCT_DEFINITION_SHAPE('','',#{pd})")
add(f"SHAPE_DEFINITION_REPRESENTATION(#{pds},#{srep})")
hdr = ("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('PA1260NLT simplified, AI-generated'),'2;1');\n"
       f"FILE_NAME('{NAME}.step','2026-11-28T00:00:00',(''),(''),'gen_pa1260nlt.py','','');\n"
       "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\nENDSEC;\nDATA;\n")
os.makedirs(os.path.join(OUT, "3dmodels"), exist_ok=True)
with open(os.path.join(OUT, "3dmodels", f"{NAME}.step"), "w") as fh:
    fh.write(hdr + "\n".join(f"#{i+1}={e};" for i, e in enumerate(ents)) + "\nENDSEC;\nEND-ISO-10303-21;\n")
print("wrote", NAME, len(ents), "STEP entities")
