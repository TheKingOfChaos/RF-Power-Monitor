#!/usr/bin/env python3
"""Open up the Si3404 (U101) for routing (run on the saved board; edits it in place). The PD has no tracks yet.

The router could not escape U101's signal pins (1-10): C105 sat 0.7 mm above the top pins, C102/R114 and four test
pads filled the rest. Moves (board mm): D101 up 0.2 (D102 stays: a +3V3 via sits 2 mm above it), C103 up 0.3, C104 up 0.4, C105 into the row they free
(above the chip, 1.6 mm higher), C102/R114 down beside each other 1.0 mm above the top pins (a 0.85 mm channel
between their pads and the pin ends); the test pads TP19 (VPOS), TP21 (VDD), TP22 (VSS), TP23 (SWO) found again by
rev3_board.place_test_pads (clear of courtyards, pads, tracks and vias).
usage: u101_cluster.py <board.kicad_pcb>
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import parse, dump, find, findall, uq  # noqa: E402
import rev3_board as rb  # noqa: E402
import gen_pcb  # noqa: E402

MOVES = {"D101": (25.6, 26.8, 0), "D102": (17.6, 26.6, 0), "C103": (17.7, 30.9, 0), "C104": (17.7, 34.1, 0),
         "C105": (17.9, 36.75, 0), "C102": (16.6, 38.45, 0), "R114": (18.7, 38.45, 0)}
TPS = {"POE_VPOS": (20.9, 35.3), "POE_VDD": (15.0, 37.2), "POE_VSS": (20.6, 34.4), "POE_SWO": (20.9, 39.3)}
# stage 2: the chip's left-side parts (and R114) into the free area left of it, below C9 (x 10.4-15.2, y 39.7-45; > 2 mm
# from the chassis pad and from U8's logic copper), so pins 1-10 escape; only C102 (VDD decoupling) stays above the chip
MOVES2 = {"R115": (12.8, 40.6, 180), "C111": (10.95, 40.6, 180), "R107": (12.1, 42.05, 180), "R106": (12.6, 43.6, 0),
          "R114": (10.7, 43.6, 0)}
TPS2 = {"POE_EROUT": (13.4, 39.2), "POE_ISNS": (12.9, 44.6)}


STAGE2_ONLY = True   # stage 1 (MOVES, TPS) is already on the board (2026-11-28)


def main(path):
    import json
    b = parse(open(path, encoding="utf-8").read())
    for fp in findall(b, "footprint") if not STAGE2_ONLY else []:
        r = rb.ref_of(fp)
        if r in MOVES:
            x, y, rot = MOVES[r]
            at = find(fp, "at")
            old = float(at[3]) if len(at) > 3 else 0.0
            del at[1:]
            at += [gen_pcb.f(rb.OX + x), gen_pcb.f(rb.OY + y)] + ([gen_pcb.f(rot)] if rot else [])
            for it in fp:
                if isinstance(it, list) and it[0] in ("pad", "property", "fp_text"):
                    gen_pcb.rotate_at(it, rot - old)
    nl = json.load(open(os.path.join(rb.ROOT, "design", "netlist.json")))
    comps = {c["ref"]: c for c in nl["components"]}
    rb.TP_GROUPS = {}
    for fp in findall(b, "footprint"):
        r = rb.ref_of(fp)
        if r in MOVES2:
            x, y, rot = MOVES2[r]
            at = find(fp, "at")
            old = float(at[3]) if len(at) > 3 else 0.0
            del at[1:]
            at += [gen_pcb.f(rb.OX + x), gen_pcb.f(rb.OY + y)] + ([gen_pcb.f(rot)] if rot else [])
            for it in fp:
                if isinstance(it, list) and it[0] in ("pad", "property", "fp_text"):
                    gen_pcb.rotate_at(it, rot - old)
    rb.TP_ANCHOR = TPS2 if STAGE2_ONLY else {**TPS, **TPS2}
    moved = rb.place_test_pads(b, comps)
    open(path, "w", encoding="utf-8").write(dump(b) + "\n")
    print("moved", sorted(MOVES), "and test pads", sorted(moved))


if __name__ == "__main__":
    main(sys.argv[1])
