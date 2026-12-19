"""The 40 x 40 mm device label for the bench tool (tools/bench_provision.py).

The label is white print on a black label (NIIMBOT M2, white ribbon), 300 dpi:
472 x 472 dots. The printer transfers ribbon wherever the image is dark, so
the file to print (render_ink) is black on white; render_preview inverts it
to show how the label will look.

Top to bottom: "RF Power Monitor", the board revision, a rule, the hostname,
MAC / User / PW, then S/N, firmware and date bottom left with a QR code
bottom right. The QR code holds hostname, MAC, serial number and firmware,
never the password. Fonts: DejaVu (tools/fonts, see its LICENSE).
"""

import os
from dataclasses import dataclass

import segno
from PIL import Image, ImageDraw, ImageFont, ImageOps

SIZE_DOTS = 472          # 40 mm at 300 dpi
MARGIN_DOTS = 24         # 2 mm
QR_MODULE_DOTS = 4       # 0.34 mm per module
QR_BORDER_MODULES = 2    # quiet zone without ink
QR_ERROR = "l"           # version 4 for the usual text: about 12.5 mm with 4-dot modules
DPI = 300
WEB_USER = "admin"

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
SANS = os.path.join(FONT_DIR, "DejaVuSans.ttf")
SANS_BOLD = os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")
MONO = os.path.join(FONT_DIR, "DejaVuSansMono.ttf")

# Start sizes in dots; each line shrinks until it fits its width
TITLE_DOTS = 46
REVISION_DOTS = 22
HOSTNAME_DOTS = 38
DETAIL_LABEL_DOTS = 24
DETAIL_VALUE_DOTS = 30
SMALL_DOTS = 21
DETAIL_LABEL_WIDTH = 78  # MAC / User / PW column
RULE_DOTS = 3
GAP_DOTS = 6


@dataclass
class LabelData:
    """What goes on one label. mac as 2C:CF:67:A1:B2:C3, date as YYYY-MM-DD."""
    hostname: str
    mac: str
    serial: str
    firmware: str
    password: str
    revision: str
    date: str


def qr_text(d: LabelData) -> str:
    """The QR code's text: RFPM;H=<hostname>;M=<12 hex, upper case>;S=<serial>;FW=<firmware>."""
    mac = d.mac.replace(":", "").replace("-", "").upper()
    return "RFPM;H=%s;M=%s;S=%s;FW=%s" % (d.hostname, mac, d.serial, d.firmware)


def _font(path, size):
    """The font at size with Pillow's own text layout: libraqm (which Pillow on Linux uses when it
    has it) places glyphs differently, and the Windows and Linux programs must draw the same label."""
    return ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.BASIC)


def _fit(draw, text, path, size, width):
    """The font from path at size, made smaller in 1-dot steps until text is at most width wide."""
    while size > 6:
        font = _font(path, size)
        if draw.textlength(text, font=font) <= width:
            return font
        size -= 1
    return _font(path, size)


@dataclass
class Text:
    """Text drawn as Pillow draws it: at (x, y) with anchor "la" (left, ascender) or "ls" (left, baseline)."""
    x: float
    y: float
    text: str
    font_path: str
    size: int
    anchor: str


@dataclass
class Rect:
    """A filled rectangle, corners included (Pillow's rectangle): x0..x1, y0..y1 in dots."""
    x0: int
    y0: int
    x1: int
    y1: int


def _text(draw, items, x, y, text, font, path):
    """Add text with its top at y; return the y below it."""
    left, top, right, bottom = draw.textbbox((x, y), text, font=font, anchor="la")
    items.append(Text(x, y - (top - y), text, path, font.size, "la"))
    return y + (bottom - top)


def _qr_rects(text, x0, y0):
    """The QR code's dark modules as rectangles, the quiet zone starting at (x0, y0); and its size in dots."""
    qr = segno.make(text, error=QR_ERROR, boost_error=False)
    n = len(qr.matrix)
    rects = []
    for r, row in enumerate(qr.matrix):
        for c, dark in enumerate(row):
            if dark:
                x = x0 + (QR_BORDER_MODULES + c) * QR_MODULE_DOTS
                y = y0 + (QR_BORDER_MODULES + r) * QR_MODULE_DOTS
                rects.append(Rect(x, y, x + QR_MODULE_DOTS - 1, y + QR_MODULE_DOTS - 1))
    return rects, (n + 2 * QR_BORDER_MODULES) * QR_MODULE_DOTS


def layout(d: LabelData) -> list:
    """Everything on the label, as Text and Rect items in dots of the 472 x 472 image, top to bottom.
    render_ink draws these with Pillow; bench_label_vector draws them as SVG and PDF."""
    draw = ImageDraw.Draw(Image.new("1", (SIZE_DOTS, SIZE_DOTS), 1))  # for measuring only
    items = []
    left, right = MARGIN_DOTS, SIZE_DOTS - MARGIN_DOTS
    width = right - left

    y = MARGIN_DOTS
    y = _text(draw, items, left, y, "RF Power Monitor",
              _fit(draw, "RF Power Monitor", SANS_BOLD, TITLE_DOTS, width), SANS_BOLD)
    y = _text(draw, items, left, y + GAP_DOTS, d.revision, _fit(draw, d.revision, SANS, REVISION_DOTS, width), SANS)
    y += GAP_DOTS + 2
    items.append(Rect(left, y, right - 1, y + RULE_DOTS - 1))
    y += RULE_DOTS + GAP_DOTS + 2
    y = _text(draw, items, left, y, d.hostname, _fit(draw, d.hostname, SANS_BOLD, HOSTNAME_DOTS, width), SANS_BOLD)
    y += GAP_DOTS + 2

    for label, value in (("MAC", d.mac.upper()), ("User", WEB_USER), ("PW", d.password)):
        value_font = _fit(draw, value, MONO, DETAIL_VALUE_DOTS, width - DETAIL_LABEL_WIDTH)
        # Both parts on one baseline
        base = y + value_font.getmetrics()[0]
        items.append(Text(left, base, label, SANS_BOLD, DETAIL_LABEL_DOTS, "ls"))
        items.append(Text(left + DETAIL_LABEL_WIDTH, base, value, MONO, value_font.size, "ls"))
        y = base + value_font.getmetrics()[1] + 2

    qr_size = _qr_rects(qr_text(d), 0, 0)[1]
    qr_x = right - qr_size
    qr_y = SIZE_DOTS - MARGIN_DOTS - qr_size
    items.extend(_qr_rects(qr_text(d), qr_x, qr_y)[0])

    # Bottom left, bottom-aligned with the QR code's last module row
    small_width = qr_x - left - GAP_DOTS
    lines = ("S/N " + d.serial, "FW " + d.firmware, d.date)
    fonts = [_fit(draw, t, SANS, SMALL_DOTS, small_width) for t in lines]
    bottom = SIZE_DOTS - MARGIN_DOTS - QR_BORDER_MODULES * QR_MODULE_DOTS
    for text, font in reversed(list(zip(lines, fonts))):
        ascent, descent = font.getmetrics()
        items.append(Text(left, bottom - descent, text, SANS, font.size, "ls"))
        bottom -= ascent + descent + 2
    return items


def render_ink(d: LabelData) -> Image.Image:
    """The image to print: 472 x 472, mode "1", ink (ribbon) black on white."""
    img = Image.new("1", (SIZE_DOTS, SIZE_DOTS), 1)
    draw = ImageDraw.Draw(img)
    for item in layout(d):
        if isinstance(item, Rect):
            draw.rectangle((item.x0, item.y0, item.x1, item.y1), fill=0)
        else:
            font = _font(item.font_path, item.size)
            draw.text((item.x, item.y), item.text, font=font, fill=0, anchor=item.anchor)
    return img


def render_preview(d: LabelData) -> Image.Image:
    """How the label looks: white print on black, mode "L"."""
    return ImageOps.invert(render_ink(d).convert("L"))


def save_label(d: LabelData, folder: str) -> tuple:
    """Write <hostname>.png (to print, 300 dpi) and <hostname>-preview.png into folder; return both paths."""
    os.makedirs(folder, exist_ok=True)
    ink_path = os.path.join(folder, d.hostname + ".png")
    preview_path = os.path.join(folder, d.hostname + "-preview.png")
    render_ink(d).save(ink_path, dpi=(DPI, DPI))
    render_preview(d).save(preview_path, dpi=(DPI, DPI))
    return ink_path, preview_path


def save_label_files(d: LabelData, folder: str) -> dict:
    """Write the label as <hostname>.png (to print, 300 dpi), <hostname>-preview.png, <hostname>.svg and
    <hostname>.pdf (40 x 40 mm, vector) into folder; return the paths by kind (png, preview, svg, pdf)."""
    import bench_label_vector
    ink, preview = save_label(d, folder)
    items = layout(d)
    svg_path = os.path.join(folder, d.hostname + ".svg")
    pdf_path = os.path.join(folder, d.hostname + ".pdf")
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(bench_label_vector.svg(items))
    with open(pdf_path, "wb") as f:
        f.write(bench_label_vector.pdf(items))
    return {"png": ink, "preview": preview, "svg": svg_path, "pdf": pdf_path}
