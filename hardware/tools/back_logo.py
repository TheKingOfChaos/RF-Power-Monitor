#!/usr/bin/env python3
"""Put the TKOC chip logo on the back silkscreen of a board (KiCad closed; edits the saved board).

The footprint TKOC_Logo:TKOC_Icon_10mm is flipped to the back, board only: not in the schematic, BOM or CPL.
Running it again moves the logo instead of adding a second one. The carrier's tools/generate.py calls
footprint_text() itself. Keep the logo clear of pads and vias; run DRC afterwards.

usage: back_logo.py <board.kicad_pcb> <x> <y>      (centre, board file coordinates, mm)
"""
import os
import re
import sys
import uuid

NAME = "TKOC_Icon_10mm"
NS = uuid.UUID("3f1f4c0e-5a0f-4d0c-9a55-7f0a10c0de01")


def footprint_text(mod_path, x, y):
    """The library footprint as a board footprint on the back, upright when the back is looked at."""
    t = open(mod_path, encoding="utf-8").read().strip()
    # a flipped footprint is stored with y mirrored; turned 180 degrees it reads left to right from the back
    t = re.sub(r"\(xy (\S+) ([^\s)]+)\)", lambda m: f"(xy {m[1]} {-float(m[2]):.4f})", t)
    t = re.sub(r"\(at 0 (\S+) 0\)", lambda m: f"(at 0 {-float(m[1]):.3f} 180)", t)
    t = re.sub(r'"F\.(Cu|SilkS|Fab|CrtYd)"', r'"B.\1"', t)
    t = t.replace("(thickness 0.15))", "(thickness 0.15)) (justify mirror)")
    n = iter(range(10000))
    t = re.sub(r'\(uuid "[^"]+"\)', lambda m: f'(uuid "{uuid.uuid5(NS, str(next(n)))}")', t)
    t = re.sub(r"\n \((version|generator) [^\n]*", "", t)
    t = t.replace(f'(footprint "{NAME}"', f'(footprint "TKOC_Logo:{NAME}"', 1)
    t = t.replace('(layer "B.Cu")', f'(layer "B.Cu")\n (uuid "{uuid.uuid5(NS, "footprint")}")\n (at {x} {y} 180)', 1)
    return "\t" + t.replace("\n", "\n\t") + "\n"


def remove(t):
    i = t.find(f'\t(footprint "TKOC_Logo:{NAME}"')
    if i < 0:
        return t
    d, k, instr = 0, i, False
    while True:
        c = t[k]
        if c == '"' and t[k - 1] != "\\":
            instr = not instr
        elif not instr:
            d += (c == "(") - (c == ")")
            if c == ")" and d == 0:
                return t[:i] + t[k + 1:].lstrip("\r\n")
        k += 1


def main():
    board, x, y = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
    here = os.path.dirname(os.path.abspath(board))
    mod = next(p for p in (os.path.join(here, d, "TKOC_Logo.pretty", NAME + ".kicad_mod") for d in ("lib", "")) if os.path.exists(p))
    t = open(board, encoding="utf-8", newline="").read()
    crlf = "\r\n" in t
    t = remove(t.replace("\r\n", "\n"))
    i = t.index("\t(embedded_fonts no)\n)", len(t) - 200)
    t = t[:i] + footprint_text(mod, x, y) + t[i:]
    open(board, "w", encoding="utf-8", newline="").write(t.replace("\n", "\r\n") if crlf else t)
    print(f"OK: {NAME} on the back of {os.path.basename(board)} at {x}, {y}")


if __name__ == "__main__":
    main()
