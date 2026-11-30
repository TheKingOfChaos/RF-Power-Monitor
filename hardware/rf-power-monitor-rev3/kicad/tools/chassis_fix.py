#!/usr/bin/env python3
"""Chassis path for rev 3 (run on the saved board, KiCad closed or reloaded after; edits it in place).

Rev 2 joined J2's two shield tabs (13, 14) with a track squeezed between the jack's contact pins (0.47-0.74 mm
from MDI/spare-pair pins 1, 3, 5, 7) and dropped CHASSIS to B.Cu through a via 0.8 mm from R10's pads. The
IEEE 802.3 1500 Vrms isolation test and cable surges put the full voltage between those nets and chassis.

  - J2's shield tabs are joined by the jack's metal shell: declared as a jumper pad group ("13" "14"), so
    KiCad's connectivity knows it and the track between the contact pins goes
  - C10 stays on tab 13 (unchanged); C9 is fed from tab 14 by a 0.4 mm B.Cu track down x = 4.6 mm, a via at
    (5.4, 36.8) and a short F.Cu track to C9 pad 2: >= 2.77 mm from every cable-side or PD copper item
  - the rule "Chassis to cable side" (2 mm, CHASSIS to /MDI_*, /BS*, /POE_*) goes into the board's .kicad_dru
    and tools/isolation.kicad_dru, so DRC keeps it that way
Board mm, origin at the board's top-left corner (file offset 100, 100).
usage: chassis_fix.py <board.kicad_pcb>
"""
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import parse, dump, q, uq, find, findall  # noqa: E402

O = 100.0
NS = uuid.UUID("0c4a7f1e-5b9d-4d0e-9e1a-6f2b8c3d4e5f")
RULE = """
# CHASSIS (the RJ45 shield, C9/C10) to the cable side and the PD primary: IEEE 802.3 1500 Vrms isolation from the
# MDI to chassis; C9 and C10 (1 nF 2 kV) are the only parts across it.
(rule "Chassis to cable side"
	(condition "A.NetName == 'CHASSIS' && (B.NetName == '/MDI_*' || B.NetName == '/BS*' || B.NetName == '/POE_*')")
	(constraint clearance (min 2.0mm)))
"""
PATH = [((5.66, 19.63), (4.6, 20.7), "B.Cu"), ((4.6, 20.7), (4.6, 36.2), "B.Cu"), ((4.6, 36.2), (5.4, 36.8), "B.Cu"),
        ((5.4, 36.8), (6.9, 37.6), "F.Cu"), ((6.9, 37.6), (7.47, 38.37), "F.Cu")]
VIA = (5.4, 36.8)


def U(*k):
    return str(uuid.uuid5(NS, "/".join(map(str, k))))


def P(n, k):
    p = find(n, k)
    return (round(float(p[1]) - O, 3), round(float(p[2]) - O, 3))


def main(path):
    b = parse(open(path, encoding="utf-8").read())
    removed = 0
    for n in list(b):
        if not (isinstance(n, list) and n and n[0] in ("segment", "via") and find(n, "net") and uq(find(n, "net")[1]) == "CHASSIS"):
            continue
        pts = [P(n, "at")] if n[0] == "via" else [P(n, "start"), P(n, "end")]
        between_tabs = n[0] == "segment" and uq(find(n, "layer")[1]) == "F.Cu" and all(x < 6.1 and 3.3 <= y <= 19.7 for x, y in pts)
        to_c9 = any(y > 19.0 and x < 9.5 for x, y in pts) and not between_tabs
        if between_tabs or to_c9:
            b.remove(n)
            removed += 1
    for fp in findall(b, "footprint"):
        ref = [uq(x[2]) for x in findall(fp, "property") if uq(x[1]) == "Reference"][0]
        if ref == "J2" and not find(fp, "jumper_pad_groups"):
            fp.insert(4, parse('(jumper_pad_groups ("13" "14"))'))
    added = []
    for k, (a, c, layer) in enumerate(PATH):
        added.append(parse(f'(segment (start {a[0] + O:.3f} {a[1] + O:.3f}) (end {c[0] + O:.3f} {c[1] + O:.3f}) (width 0.4) '
                           f'(layer "{layer}") (net "CHASSIS") (uuid "{U("seg", k)}"))'))
    added.append(parse(f'(via (at {VIA[0] + O:.3f} {VIA[1] + O:.3f}) (size 0.8) (drill 0.4) (layers "F.Cu" "B.Cu") (net "CHASSIS") (uuid "{U("via")}"))'))
    for n in added:
        b.insert(len(b) - 1, n)
    open(path, "w", encoding="utf-8").write(dump(b) + "\n")
    here = os.path.dirname(os.path.abspath(__file__))
    for dru in (os.path.join(os.path.dirname(path), os.path.splitext(os.path.basename(path))[0] + ".kicad_dru"),
                os.path.join(here, "isolation.kicad_dru")):
        if os.path.exists(dru):
            t = open(dru).read()
            if "Chassis to cable side" not in t:
                open(dru, "w").write(t.rstrip() + "\n" + RULE)
    print(f"chassis path: removed {removed} copper items, added {len(added)} (J2 tabs 13/14 joined by the shell), rule added")


if __name__ == "__main__":
    main(sys.argv[1])
