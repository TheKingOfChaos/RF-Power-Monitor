#!/usr/bin/env python3
"""Rev 3: feed the RJ45 LED resistor R25 from the In2 +3V3 plane, not by a track through the MDI corridor.

Rev 2 joined R25 (top, LINK LED) and R26 (bottom, ACT LED) with a 0.5 mm F.Cu +3V3 track down x = 14.4-16.8 mm,
between the jack's contact pins and T1's primary. With the 2 mm PoE-to-logic barrier that track closed F.Cu in the
whole corridor the MDI pairs, centre taps and spare pairs must cross. On 4 layers R25 takes +3V3 from In2 through a
via (R25 already has one at (16.5, 3.7)); R26 keeps its feed from the +3V3 line at y = 20.6. Board mm (file offset 100).
usage: led_feed.py <board.kicad_pcb>
"""
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import parse, dump, uq, find  # noqa: E402

O = 100.0
DROP = {((16.2, 4.0), (16.2, 7.1)), ((16.2, 7.1), (14.4, 8.9)), ((14.4, 8.9), (14.4, 10.4)), ((14.4, 10.4), (14.9, 10.9)),
        ((14.9, 10.9), (14.9, 17.8)), ((14.9, 17.8), (16.8, 19.7)), ((16.8, 19.7), (17.09, 20.0)), ((16.5, 3.7), (16.2, 4.0))}


def P(n, k):
    p = find(n, k)
    return (round(float(p[1]) - O, 2), round(float(p[2]) - O, 2))


def main(path):
    b = parse(open(path, encoding="utf-8").read())
    removed = 0
    for n in list(b):
        if isinstance(n, list) and n and n[0] == "segment" and uq(find(n, "net")[1]) == "+3V3":
            s, e = P(n, "start"), P(n, "end")
            if (s, e) in DROP or (e, s) in DROP:
                b.remove(n)
                removed += 1
    open(path, "w", encoding="utf-8").write(dump(b) + "\n")
    print(f"LED feed: removed {removed} of {len(DROP)} +3V3 segments; R25 keeps its own via to In2")


if __name__ == "__main__":
    main(sys.argv[1])
