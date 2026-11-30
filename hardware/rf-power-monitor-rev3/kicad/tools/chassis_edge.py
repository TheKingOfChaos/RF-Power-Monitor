#!/usr/bin/env python3
"""Rev 3: move the B.Cu chassis track from x = 4.6 mm to x = 1.2 mm (board mm, beside the left edge).

At x = 4.6 the track and its 2 mm "Chassis to cable side" barrier left no room for vias next to the Bob Smith
resistors R7-R10 (pin 1 at x = 6.99, on the centre-tap and spare-pair nets), so those nets could only reach them on
F.Cu and boxed each other in. At x = 1.2 (edge clearance 0.3, track 0.4) the barrier ends at x ~ 3.4 on B.Cu.
J2.14 -> 45 deg to (1.2, 24.09) -> down to (1.2, 35.0) -> 45 deg to (3.0, 36.8) -> the existing via at (5.4, 36.8).
usage: chassis_edge.py <board.kicad_pcb>
"""
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import parse, dump, uq, find  # noqa: E402

O = 100.0
NS = uuid.UUID("5d3c1b2a-7e4f-4a6b-9c8d-1e2f3a4b5c6d")
PATH = [(5.66, 19.63), (1.2, 24.09), (1.2, 35.0), (3.0, 36.8), (5.4, 36.8)]


def main(path):
    b = parse(open(path, encoding="utf-8").read())
    removed = 0
    for n in list(b):
        if isinstance(n, list) and n and n[0] == "segment" and find(n, "net") and uq(find(n, "net")[1]) == "CHASSIS" \
                and uq(find(n, "layer")[1]) == "B.Cu":
            b.remove(n)
            removed += 1
    for k, (a, c) in enumerate(zip(PATH, PATH[1:])):
        b.insert(len(b) - 1, parse(f'(segment (start {a[0] + O:.3f} {a[1] + O:.3f}) (end {c[0] + O:.3f} {c[1] + O:.3f}) (width 0.4) '
                                   f'(layer "B.Cu") (net "CHASSIS") (uuid "{uuid.uuid5(NS, str(k))}"))'))
    open(path, "w", encoding="utf-8").write(dump(b) + "\n")
    print(f"chassis edge path: removed {removed} B.Cu segments, added {len(PATH) - 1}")


if __name__ == "__main__":
    main(sys.argv[1])
