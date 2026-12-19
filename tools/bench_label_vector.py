"""The device label (tools/bench_label.py layout) as SVG and PDF: 40 x 40 mm, black on white,
text drawn as glyph outlines (fontTools, the same DejaVu fonts), so no font needs to be
installed where the file is opened or printed, and the password is not stored as text.

Each glyph is placed where Pillow places it for the PNG: the x of each character is Pillow's
textlength() of the text before it (kerning included), the baseline is Pillow's ascent for
anchor "la" text. The PDF is hand-written (PDF 1.4, one page, filled paths only).
"""

import functools

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw

import bench_label

PAGE_PT = 113.386  # 40 mm in points
_DOT_PT = PAGE_PT / bench_label.SIZE_DOTS


@functools.lru_cache(maxsize=None)
def _ttfont(path):
    return TTFont(path)


@functools.lru_cache(maxsize=None)
def _pil_font(path, size):
    """The PNG's font (bench_label._font: Pillow's own layout), for the same anchors."""
    return bench_label._font(path, size)


_MEASURE = ImageDraw.Draw(Image.new("1", (1, 1)))


class _OutlinePen(BasePen):
    """Collects a glyph's outline as ("M"|"L"|"C"|"Z", points) in label dots (y down)."""

    def __init__(self, glyphset, ops, x, baseline, scale):
        super().__init__(glyphset)
        self.ops, self.x, self.base, self.k = ops, x, baseline, scale

    def _pt(self, p):
        return (self.x + p[0] * self.k, self.base - p[1] * self.k)

    def _moveTo(self, p):
        self.ops.append(("M", [self._pt(p)]))

    def _lineTo(self, p):
        self.ops.append(("L", [self._pt(p)]))

    def _curveToOne(self, p1, p2, p3):
        self.ops.append(("C", [self._pt(p1), self._pt(p2), self._pt(p3)]))

    def _closePath(self):
        self.ops.append(("Z", []))


def text_ops(item: "bench_label.Text") -> list:
    """The outline of a Text item in label dots."""
    font = _pil_font(item.font_path, item.size)
    baseline = item.y + font.getmetrics()[0] if item.anchor == "la" else item.y
    tt = _ttfont(item.font_path)
    glyphset = tt.getGlyphSet()
    cmap = tt.getBestCmap()
    scale = item.size / tt["head"].unitsPerEm
    ops = []
    for i, ch in enumerate(item.text):
        x = item.x + _MEASURE.textlength(item.text[:i], font=font)
        name = cmap.get(ord(ch))
        if name is None:
            continue
        glyphset[name].draw(_OutlinePen(glyphset, ops, x, baseline, scale))
    return ops


def text_bbox(item: "bench_label.Text") -> tuple:
    """(left, top, right, bottom) of a Text item's outline in dots (for comparing with the PNG)."""
    pts = [p for _, ps in text_ops(item) for p in ps]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _f(v):
    return ("%.3f" % v).rstrip("0").rstrip(".")


def svg(items: list) -> str:
    """The label as an SVG document, 40 x 40 mm, viewBox in dots."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<svg xmlns="http://www.w3.org/2000/svg" width="40mm" height="40mm" viewBox="0 0 %d %d">'
           % (bench_label.SIZE_DOTS, bench_label.SIZE_DOTS),
           '<rect x="0" y="0" width="%d" height="%d" fill="#fff"/>' % (bench_label.SIZE_DOTS, bench_label.SIZE_DOTS)]
    for item in items:
        if isinstance(item, bench_label.Rect):
            out.append('<rect x="%d" y="%d" width="%d" height="%d" fill="#000"/>'
                       % (item.x0, item.y0, item.x1 - item.x0 + 1, item.y1 - item.y0 + 1))
        else:
            d = []
            for op, pts in text_ops(item):
                d.append(op + " ".join("%s %s" % (_f(x), _f(y)) for x, y in pts))
            out.append('<path fill="#000" d="%s"/>' % " ".join(d))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _pdf_pt(x, y):
    return "%s %s" % (_f(x * _DOT_PT), _f(PAGE_PT - y * _DOT_PT))


def pdf(items: list) -> bytes:
    """The label as a one-page PDF, 40 x 40 mm."""
    ops = ["0 g"]
    for item in items:
        if isinstance(item, bench_label.Rect):
            w = (item.x1 - item.x0 + 1) * _DOT_PT
            h = (item.y1 - item.y0 + 1) * _DOT_PT
            ops.append("%s %s %s re f" % (_pdf_pt(item.x0, item.y1 + 1), _f(w), _f(h)))
        else:
            path = []
            for op, pts in text_ops(item):
                coords = " ".join(_pdf_pt(x, y) for x, y in pts)
                path.append({"M": coords + " m", "L": coords + " l", "C": coords + " c", "Z": "h"}[op])
            ops.append(" ".join(path) + " f")
    content = ("\n".join(ops) + "\n").encode("ascii")
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 113.386 113.386] /Contents 4 0 R /Resources << >> >>",
               b"<< /Length %d >>\nstream\n" % len(content) + content + b"endstream"]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)
