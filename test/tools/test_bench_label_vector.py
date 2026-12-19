"""Tests for tools/bench_label_vector.py: the label as SVG and PDF, the same layout as the PNG."""

import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw  # noqa: E402

import bench_label  # noqa: E402
import bench_label_vector  # noqa: E402
from test_bench_label import LONG, SAMPLE  # noqa: E402

SVG_NS = "{http://www.w3.org/2000/svg}"


class SvgTests(unittest.TestCase):
    def setUp(self):
        self.svg = bench_label_vector.svg(bench_label.layout(SAMPLE))
        self.root = ET.fromstring(self.svg)

    def test_svg_is_40mm_and_has_no_text_elements(self):
        self.assertEqual(("40mm", "40mm", "0 0 472 472"),
                         (self.root.get("width"), self.root.get("height"), self.root.get("viewBox")))
        self.assertEqual([], self.root.findall(".//" + SVG_NS + "text"))
        self.assertTrue(self.root.findall(".//" + SVG_NS + "path"))

    def test_svg_contains_qr_rects(self):
        rects = self.root.findall(".//" + SVG_NS + "rect")
        n = sum(1 for i in bench_label.layout(SAMPLE) if isinstance(i, bench_label.Rect))
        self.assertEqual(n + 1, len(rects))  # + the white background
        self.assertGreater(n, 100)

    def test_svg_has_no_password_as_text(self):
        self.assertNotIn("k7mq2xr9tp", self.svg)  # text is drawn as outlines


class PdfTests(unittest.TestCase):
    def setUp(self):
        self.pdf = bench_label_vector.pdf(bench_label.layout(SAMPLE))

    def test_pdf_page_is_40mm(self):
        self.assertTrue(self.pdf.startswith(b"%PDF-1.4"))
        self.assertIn(b"/MediaBox [0 0 113.386 113.386]", self.pdf)
        self.assertTrue(self.pdf.rstrip().endswith(b"%%EOF"))

    def test_pdf_xref_offsets_point_at_objects(self):
        start = int(re.search(rb"startxref\s+(\d+)", self.pdf).group(1))
        self.assertTrue(self.pdf[start:].startswith(b"xref"))
        entries = re.findall(rb"(\d{10}) 00000 n", self.pdf[start:])
        self.assertGreaterEqual(len(entries), 4)
        for i, off in enumerate(entries, start=1):
            self.assertTrue(self.pdf[int(off):].startswith(b"%d 0 obj" % i), i)

    def test_pdf_stream_length_matches(self):
        m = re.search(rb"/Length (\d+) >>\s*stream\r?\n", self.pdf)
        body = self.pdf[m.end():]
        self.assertTrue(body[int(m.group(1)):].lstrip().startswith(b"endstream"))

    def test_pdf_has_no_password_as_text(self):
        self.assertNotIn(b"k7mq2xr9tp", self.pdf)


class SameLayoutTests(unittest.TestCase):
    """The vector labels draw each text where the PNG draws it: the outline's box and the PNG's ink
    box (each text drawn alone, as render_ink draws it) agree within 2 dots."""

    def check(self, data):
        for item in bench_label.layout(data):
            if not isinstance(item, bench_label.Text):
                continue
            img = Image.new("L", (472, 472), 0)
            font = bench_label._font(item.font_path, item.size)  # as render_ink loads it
            ImageDraw.Draw(img).text((item.x, item.y), item.text, font=font, fill=255, anchor=item.anchor)
            x0, y0, x1, y1 = img.getbbox()
            want = (x0, y0, x1 - 1, y1 - 1)
            got = bench_label_vector.text_bbox(item)
            for a, b in zip(want, got):
                self.assertLessEqual(abs(a - b), 2, (item.text, want, got))

    def test_svg_rasterised_matches_png(self):
        self.check(SAMPLE)

    def test_long_values_match_png(self):
        self.check(LONG)


if __name__ == "__main__":
    unittest.main()
