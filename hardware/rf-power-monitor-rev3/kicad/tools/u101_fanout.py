#!/usr/bin/env python3
"""Hand fanout for the Si3404 (U101) where AI Flow's router (0.1 mm grid) could not get out of the 0.5 mm-pitch
pins (run on the saved board; edits it in place; the router keeps this copper and routes the rest).
  - VNEG pins 7, 11, 12, 14, 15, 17, 20: short F.Cu stubs inward to the exposed pad (itself VNEG, with its own vias
    to the In2 VNEG plane), so no VNEG via takes a spot on the chip edge
  - VSS pin 19: F.Cu to a 0.6/0.3 via right of the chip (In1 VSS plane)
  - VDD pin 5: F.Cu to C102's VDD pad
  - ISNS pin 1: F.Cu to a 0.5/0.2 via above-right of the chip (the router joins it on B.Cu)
  - ISNS pin 8: F.Cu straight to R107's ISNS pad, with test pad TP28 on that track
  - RCL pin 9: F.Cu to a 0.5/0.2 via left of the pin; RFREQ pin 10: F.Cu under it to R106
Board mm (file offset 100, 100). usage: u101_fanout.py <board.kicad_pcb>
"""
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import parse, dump, q, find, findall  # noqa: E402
import rev3_board as rb  # noqa: E402
import gen_pcb  # noqa: E402

O = 100.0
NS = uuid.UUID("4b8e2d1c-9a7f-4c3e-b5d6-1e2f3a4b5c6d")
TRACKS = [  # (net, width, points)
    ("/POE_VNEG", 0.2, [(16.275, 41.4), (16.75, 41.4)]),
    ("/POE_VNEG", 0.2, [(19.525, 40.9), (19.05, 40.9)]),
    ("/POE_VNEG", 0.2, [(19.525, 42.4), (19.05, 42.4)]),
    ("/POE_VNEG", 0.2, [(16.9, 43.525), (16.9, 43.05)]),
    ("/POE_VNEG", 0.2, [(17.4, 43.525), (17.4, 43.05)]),
    ("/POE_VNEG", 0.2, [(18.4, 43.525), (18.4, 43.05)]),
    ("/POE_VNEG", 0.2, [(18.9, 43.525), (18.9, 43.05)]),
    ("/POE_VSS", 0.2, [(20.225, 41.4), (20.95, 41.4), (20.95, 40.75)]),
    ("/POE_VDD", 0.2, [(16.9, 39.575), (16.9, 39.45), (16.3, 39.45), (16.15, 39.3), (16.15, 38.76)]),
    ("/POE_ISNS", 0.2, [(18.9, 39.575), (19.05, 38.95)]),
    ("/POE_ISNS", 0.25, [(15.575, 41.9), (13.52, 41.9)]),
    # RCL pin 9: to a via just left of the pin (the router takes it on B.Cu to R105); RFREQ pin 10 under it to R106
    ("/POE_RCL", 0.2, [(15.575, 42.4), (15.2, 42.4), (14.8, 42.8)]),
    ("/POE_RFREQ", 0.2, [(15.575, 42.9), (15.45, 42.9), (15.0, 43.35), (13.38, 43.35)]),
]
VIAS = [("/POE_VSS", (20.95, 40.75), 0.6, 0.3), ("/POE_ISNS", (19.05, 38.95), 0.5, 0.2), ("/POE_RCL", (14.8, 42.8), 0.5, 0.2)]
TP28 = (14.35, 41.9)


def U(*k):
    return str(uuid.uuid5(NS, "/".join(map(str, k))))


def main(path):
    b = parse(open(path, encoding="utf-8").read())
    have = {find(n, "uuid")[1].strip('"') for n in b if isinstance(n, list) and n and n[0] in ("segment", "via") and find(n, "uuid")}
    k = 0
    for net, w, pts in TRACKS:
        for a, c in zip(pts, pts[1:]):
            u = U("seg", k)
            k += 1
            if u in have:
                continue
            b.insert(len(b) - 1, parse(f'(segment (start {a[0] + O:.3f} {a[1] + O:.3f}) (end {c[0] + O:.3f} {c[1] + O:.3f}) (width {w}) '
                                       f'(layer "F.Cu") (net {q(net)}) (uuid "{u}"))'))
    for j, (net, at, size, drill) in enumerate(VIAS):
        u = U("via", j)
        if u not in have:
            b.insert(len(b) - 1, parse(f'(via (at {at[0] + O:.3f} {at[1] + O:.3f}) (size {size}) (drill {drill}) (layers "F.Cu" "B.Cu") '
                                       f'(net {q(net)}) (uuid "{u}"))'))
    for fp in findall(b, "footprint"):
        if rb.ref_of(fp) == "TP28":
            at = find(fp, "at")
            at[1], at[2] = gen_pcb.f(O + TP28[0]), gen_pcb.f(O + TP28[1])
    open(path, "w", encoding="utf-8").write(dump(b) + "\n")
    print(f"U101 fanout: {k} segments, {len(VIAS)} vias, TP28 on the pin 8 ISNS track")


if __name__ == "__main__":
    main(sys.argv[1])
