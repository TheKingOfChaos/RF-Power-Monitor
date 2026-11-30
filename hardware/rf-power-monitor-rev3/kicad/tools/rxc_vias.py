#!/usr/bin/env python3
"""Rev 3: take the two ETH_RXC_N vias out of the 0402 pads C24.2 and R22.1 (inherited from rev 2).

Rev 2 joined C24.2 and R22.1 by a B.Cu jumper through a 0.6 mm via in each pad (pads 0.56 x 0.62 mm: the via was
as large as the pad and wicks solder in reflow), because ETH_RXC_P ran down between them on F.Cu. Now ETH_RXC_N goes
pad to pad on F.Cu and its B.Cu branch lands on a via beside R22.1; ETH_RXC_P crosses under on B.Cu through two
0.5/0.3 mm vias in the pad-free gap between the C23/C24 and R21/R22 columns. Board mm (file offset 100).
usage: rxc_vias.py <board.kicad_pcb>
"""
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import parse, dump, uq, find  # noqa: E402

O = 100.0
DROP_SEG = {
    "/ETH_RXC_N": {((32.5, 14.6), (32.48, 14.6)), ((34.69, 14.6), (34.7, 14.6)), ((34.7, 14.6), (32.5, 14.6)),
                   ((34.3, 15.3), (34.3, 14.9)), ((34.3, 14.9), (34.0, 14.6))},
    "/ETH_RXC_P": {((32.48, 13.2), (33.4, 14.1)), ((33.4, 14.1), (33.4, 15.4)), ((33.4, 15.4), (33.3, 15.5)),
                   ((33.3, 15.5), (33.1, 15.5)), ((33.1, 15.5), (33.0, 15.4))},
}
DROP_VIA = {("/ETH_RXC_N", (32.5, 14.6)), ("/ETH_RXC_N", (34.7, 14.6))}
TRACKS = [
    ("/ETH_RXC_N", "F.Cu", [(32.48, 14.6), (34.69, 14.6)]),
    ("/ETH_RXC_N", "F.Cu", [(34.25, 15.35), (34.69, 14.91), (34.69, 14.6)]),
    ("/ETH_RXC_P", "F.Cu", [(32.48, 13.2), (33.18, 13.9), (33.4, 13.9)]),
    ("/ETH_RXC_P", "B.Cu", [(33.4, 13.9), (33.4, 15.3)]),
    ("/ETH_RXC_P", "F.Cu", [(33.4, 15.3), (33.3, 15.4), (33.0, 15.4)]),
]
VIAS = [("/ETH_RXC_N", 34.25, 15.35), ("/ETH_RXC_P", 33.4, 13.9), ("/ETH_RXC_P", 33.4, 15.3)]


def P(n, k):
    p = find(n, k)
    return (round(float(p[1]) - O, 2), round(float(p[2]) - O, 2))


def main(path):
    b = parse(open(path, encoding="utf-8").read())
    rs = rv = 0
    for n in list(b):
        if not (isinstance(n, list) and n and n[0] in ("segment", "via") and find(n, "net")):
            continue
        net = uq(find(n, "net")[1])
        if n[0] == "segment" and net in DROP_SEG:
            s, e = P(n, "start"), P(n, "end")
            if (s, e) in DROP_SEG[net] or (e, s) in DROP_SEG[net]:
                b.remove(n); rs += 1
        elif n[0] == "via" and (net, P(n, "at")) in DROP_VIA:
            b.remove(n); rv += 1
    for k, (net, layer, pts) in enumerate(TRACKS):
        for m, (a, c) in enumerate(zip(pts, pts[1:])):
            b.insert(len(b) - 1, parse(f'(segment (start {a[0] + O:.3f} {a[1] + O:.3f}) (end {c[0] + O:.3f} {c[1] + O:.3f}) (width 0.2) '
                                       f'(layer "{layer}") (net "{net}") (uuid "{uuid.uuid5(uuid.NAMESPACE_URL, f"rev3-rxc/{k}/{m}")}"))'))
    for k, (net, x, y) in enumerate(VIAS):
        b.insert(len(b) - 1, parse(f'(via (at {x + O:.3f} {y + O:.3f}) (size 0.5) (drill 0.3) (layers "F.Cu" "B.Cu") (net "{net}") '
                                   f'(uuid "{uuid.uuid5(uuid.NAMESPACE_URL, f"rev3-rxc-via/{k}")}"))'))
    open(path, "w", encoding="utf-8").write(dump(b) + "\n")
    print(f"RXC vias: removed {rs} segments and {rv} in-pad vias, added {len(VIAS)} vias outside the pads")


if __name__ == "__main__":
    main(sys.argv[1])
