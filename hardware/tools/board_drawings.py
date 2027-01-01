#!/usr/bin/env python3
"""Draw the board map and the LED / test point map of the rev 2, rev 2.1 and rev 3 hardware references.

Reads positions from the KiCad board, so run it again after a board change:

    python3 hardware/tools/board_drawings.py [2] [2.1] [3]     (default: all)

Needs KiCad 10's Python module (pcbnew), e.g. in WSL. Writes
hardware/rf-power-monitor-rev{2,2.1,3}/docs/img/board-map.svg and leds-testpoints.svg.
"""
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

import pcbnew

HARDWARE = Path(__file__).resolve().parent.parent
W, H = 100, 64            # board size, mm
ORIGIN = 100              # the board's top-left corner is at (100, 100) in KiCad
MAINS = (68.6, 42.6, 99.3, 63.2)  # silkscreen frame of the 230 V area

STYLE = ("text{font-family:Arial,Helvetica,sans-serif;fill:#111}"
         ".b{fill:#f4f7f4;stroke:#2c5f3f;stroke-width:.4}.p{fill:#dde4e8;stroke:#9aa7ae;stroke-width:.1}"
         ".c{fill:#f7c873;stroke:#8a5a00;stroke-width:.2}.s{fill:#8fc1e8;stroke:#1d5c8f;stroke-width:.2}"
         ".u{fill:#c9c3e6;stroke:#51459a;stroke-width:.2}.l{fill:#7fd18b;stroke:#1d7a2c;stroke-width:.2}"
         ".t{fill:#ffe04a;stroke:#7a6500;stroke-width:.2}.h{fill:#fff;stroke:#555;stroke-width:.2}"
         ".m{fill:#fbe3e1;stroke:#b3261e;stroke-width:.35;stroke-dasharray:1.4 .8}"
         ".w{stroke:#555;stroke-width:.15}")

# ref: (class, label lines)
MAP = {
    "J1": ("c", ["J1", "USB-C"]), "J2": ("c", ["J2", "Ethernet", "+ PoE"]), "J3": ("c", ["J3 SWD"]),
    "J4": ("c", ["J4", "230 V"]), "F1": ("c", ["F1 fuse"]),
    "SW1": ("s", ["SW1", "BOOT"]), "SW2": ("s", ["SW2", "RESET"]), "SW3": ("s", ["SW3", "FACTORY RESET"]),
    "U1": ("u", ["U1"]), "U3": ("u", ["U3", "W5500"]), "U4": ("u", ["U4", "RP2040"]),
    "U5": ("u", ["U5"]), "U6": ("u", ["U6"]), "U7": ("u", ["U7"]), "U8": ("u", ["U8"]), "T1": ("u", ["T1"]),
}
EXTRA = {     # by revision, as in the folder name
    "2": {"U2": ("c", ["U2", "PoE module", "WIZPoE-P1"])},
    "2.1": {"U2": ("c", ["U2", "PoE module", "WIZPoE-P1"]), "U9": ("u", ["U9"]), "D107": ("u", ["D107"])},
    "3": {"J5": ("c", ["J5 I2C"]), "J6": ("c", ["J6 inputs"]), "T101": ("u", ["T101", "PoE transformer"]),
        "U101": ("u", ["U101"]), "U102": ("u", ["U102"]), "U9": ("u", ["U9"]), "D101": ("u", ["D101"]), "D102": ("u", ["D102"])},
}


# Rev 3's row of SPI test points is too tight for automatic labels: label centres above the board
SPOTS = {"2": {}, "2.1": {}, "3": {"TP11": (49, -2.6), "TP16": (54, -2.6), "TP17": (59, -2.6), "TP18": (64, -2.6), "TP10": (69, -2.6)}}


def mm(value):
    return pcbnew.ToMM(value) - ORIGIN


def edges(item_box):
    return (mm(item_box.GetLeft()), mm(item_box.GetTop()), mm(item_box.GetRight()), mm(item_box.GetBottom()))


def box(footprint):
    """Body outline from the fabrication layer, else the pads: (x0, y0, x1, y1) in board mm."""
    if footprint.GetReference() == "J2":     # its fabrication outline leaves out the front, 3.1 mm past the edge
        return -3.1, 3.4, 12.1, 19.6
    found = [edges(i.GetBoundingBox()) for i in footprint.GraphicalItems()
             if i.GetLayer() == pcbnew.F_Fab and i.GetClass() == "PCB_SHAPE"]
    found = found or [edges(p.GetBoundingBox()) for p in footprint.Pads()] or [edges(footprint.GetBoundingBox(False))]
    return (min(f[0] for f in found), min(f[1] for f in found), max(f[2] for f in found), max(f[3] for f in found))


def rect(cls, b):
    return f'<rect class="{cls}" x="{b[0]:.1f}" y="{b[1]:.1f}" width="{b[2]-b[0]:.1f}" height="{b[3]-b[1]:.1f}"/>'


def text(x, y, lines, size=1.9):
    first = y - (len(lines) - 1) * size * 0.55 + size * 0.35
    return "".join(f'<text x="{x:.1f}" y="{first + i * size * 1.1:.1f}" font-size="{size}" '
                   f'text-anchor="middle">{escape(t)}</text>' for i, t in enumerate(lines))


def overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def place(marks, fixed, size=1.9):
    """Labels beside their marks, free of each other and the marks; those in fixed get a leader line."""
    used = [(x - .9, y - .9, x + .9, y + .9) for _, x, y in marks]
    out = []
    directions = [(1, 0), (-1, 0), (0, -1), (0, 1), (1, -1), (-1, -1), (1, 1), (-1, 1)]
    for name, (cx, cy) in fixed.items():
        x, y = next((mx, my) for n, mx, my in marks if n == name)
        out += [f'<line class="w" x1="{x:.1f}" y1="{y:.1f}" x2="{cx:.1f}" y2="{cy + 1:.1f}"/>', text(cx, cy, [name], size)]
    for name, x, y in marks:
        if name in fixed:
            continue
        w = len(name) * size * 0.58
        spots = [(x + dx * (w / 2 + d), y + dy * (size / 2 + d)) for d in (1.2, 2.2) for dx, dy in directions]
        for cx, cy in spots:
            b = (cx - w / 2, cy - size / 2, cx + w / 2, cy + size / 2)
            if b[0] > -5 and b[2] < W + 5 and b[1] > -5 and b[3] < H + 5 and not any(overlap(b, u) for u in used):
                break
        else:
            raise SystemExit(f"no room for the label {name}")
        used.append(b)
        out.append(text(cx, cy, [name], size))
    return out


def svg(title, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-6 -6 112 76" role="img"><title>{title}</title>'
            f'<style>{STYLE}</style>\n<rect x="-6" y="-6" width="112" height="76" fill="#fff"/>'
            f'<rect class="b" width="{W}" height="{H}" rx="2"/>\n' + "\n".join(body) + "\n</svg>\n")


def draw(rev):
    folder = HARDWARE / f"rf-power-monitor-rev{rev}"
    board = pcbnew.LoadBoard(str(folder / "kicad" / f"rf-power-monitor-rev{rev}.kicad_pcb"))
    parts = {f.GetReference(): f for f in board.GetFootprints()}
    named = {**MAP, **EXTRA[rev]}
    missing = [r for r in named if r not in parts]
    if missing:
        raise SystemExit(f"rev {rev}: not on the board: {missing}")

    def plain(skip):
        body = [rect("m", MAINS)]
        for ref, f in sorted(parts.items()):
            if ref in skip or ref.startswith("TP"):
                continue
            if re.fullmatch(r"H\d", ref):
                body.append(f'<circle class="h" cx="{mm(f.GetPosition().x):.1f}" cy="{mm(f.GetPosition().y):.1f}" r="1.6"/>')
            else:
                body.append(rect("p", box(f)))
        return body

    body, labels = plain(named), []
    # Large outlines first: the module lies over small parts
    for ref in sorted(named, key=lambda r: -(box(parts[r])[2] - box(parts[r])[0])):
        cls, lines = named[ref]
        b = box(parts[ref])
        body.append(rect(cls, b))
        x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        size = min(1.7, (b[2] - b[0] - .4) / (max(map(len, lines)) * .68))
        if size >= 1.25:
            labels.append(text(x, y, lines, size))
            continue
        line, size = " ".join(lines), 1.7          # too small for its name
        if len(lines) == 1:                        # a narrow chip: to its left
            x = b[0] - .6 - len(line) * size * .32
        else:                                      # below, or above at the board's edge
            y = b[3] + 1.4 if b[3] + 1.4 < H - 2 else b[1] - 1.4
        labels.append(text(x, y, [line], size))
    out = folder / "docs" / "img"
    out.mkdir(parents=True, exist_ok=True)
    (out / "board-map.svg").write_text(svg(f"Rev {rev}: connectors, buttons and main chips", body + labels),
                                       encoding="utf-8", newline="\n")

    body, marks = plain(()), []
    for ref in ("D2", "D3", "D4"):
        b = box(parts[ref])
        body.append(rect("l", b))
        marks.append((ref, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
    for ref in sorted((r for r in parts if r.startswith("TP")), key=lambda r: int(r[2:])):
        p = parts[ref].GetPosition()
        body.append(f'<circle class="t" cx="{mm(p.x):.1f}" cy="{mm(p.y):.1f}" r=".7"/>')
        marks.append((ref, mm(p.x), mm(p.y)))
    (out / "leds-testpoints.svg").write_text(svg(f"Rev {rev}: LEDs and test points", body + place(marks, SPOTS[rev])),
                                             encoding="utf-8", newline="\n")
    print(f"rev {rev}: {len(named)} parts named, {len(marks) - 3} test points")


if __name__ == "__main__":
    for revision in sys.argv[1:] or EXTRA:
        draw(revision)
