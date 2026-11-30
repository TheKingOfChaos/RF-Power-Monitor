#!/usr/bin/env python3
"""Rev 3: three plane connections the grid router finds no via site for (board mm, file offset 100).

  - C102.2 (POE_VSS, VDD decoupling) to U101.4 (VSS) pad to pad on F.Cu, and on to C105.2 (VSS), which has a via
    to the In1 VSS plane; the pair sits between VDD, C105.1 (VPOS) and EROUT with no room for a via
  - EROUT's branch from R115/TP24 used to run up between C105's pads (x = 17.9); it now hops on In1 from a via at
    (17.5, 35.2) to a via at (20.0, 37.9), inside the VSS plane, which clears it
  - FB102.2 (POE_VNEG) to a via at (31.4, 24.31) to the In2 VNEG plane
usage: hand_planes.py <board.kicad_pcb>
"""
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import parse, dump  # noqa: E402

O = 100.0
TRACKS = [
    ("/POE_VSS", "F.Cu", 0.2, [(17.08, 38.45), (17.08, 38.9), (17.4, 39.22), (17.4, 39.93)]),
    ("/POE_VSS", "F.Cu", 0.2, [(17.08, 38.45), (17.08, 38.15), (17.85, 37.38), (18.48, 36.75), (18.85, 36.75)]),
    ("/POE_EROUT", "In1.Cu", 0.2, [(17.5, 35.2), (20.0, 37.9)]),
    ("/POE_VNEG", "F.Cu", 0.25, [(32.2, 24.81), (31.4, 24.31)]),
    ("/POE_VSS", "F.Cu", 0.25, [(18.85, 36.75), (19.8, 36.8)]),
]
VIAS = [("/POE_EROUT", 17.5, 35.2), ("/POE_EROUT", 20.0, 37.9), ("/POE_VNEG", 31.4, 24.31), ("/POE_VSS", 19.8, 36.8)]


def U(*k):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "rev3-hand-planes/" + "/".join(map(str, k))))


def main(path):
    b = parse(open(path, encoding="utf-8").read())
    n = 0
    for k, (net, layer, w, pts) in enumerate(TRACKS):
        for m, (a, c) in enumerate(zip(pts, pts[1:])):
            b.insert(len(b) - 1, parse(f'(segment (start {a[0] + O:.3f} {a[1] + O:.3f}) (end {c[0] + O:.3f} {c[1] + O:.3f}) (width {w}) '
                                       f'(layer "{layer}") (net "{net}") (uuid "{U("s", k, m)}"))'))
            n += 1
    for k, (net, x, y) in enumerate(VIAS):
        b.insert(len(b) - 1, parse(f'(via (at {x + O:.3f} {y + O:.3f}) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net "{net}") (uuid "{U("v", k)}"))'))
    open(path, "w", encoding="utf-8").write(dump(b) + "\n")
    print(f"hand plane connections: {n} track segments, {len(VIAS)} vias")


if __name__ == "__main__":
    main(sys.argv[1])
