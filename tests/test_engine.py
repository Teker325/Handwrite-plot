"""Smoke tests for the PERO layout engine.

    python -m unittest discover -s tests -v
"""

import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.abspath(os.path.join(ROOT, "..", ".pylibs")))

import engine  # noqa: E402

DOC = os.path.join(ROOT, "samples", "demo.docx")
FONT_DIR = os.path.join(ROOT, "assets", "fonts")
FONT = os.path.join(FONT_DIR, "Czizh Pen.svg")


def svg_bounds(svg):
    pts = [(float(a), float(b)) for a, b in re.findall(r"[ML] ([-\d.]+) ([-\d.]+)", svg)]
    return min(x for x, _ in pts), max(x for x, _ in pts), min(y for _, y in pts), max(y for _, y in pts)


def gcode_bounds(text):
    pts = []
    for line in text.splitlines():
        if "return to origin" in line:
            continue
        m = re.match(r"G[01] X([-\d.]+) Y([-\d.]+)", line)
        if m:
            pts.append((float(m.group(1)), float(m.group(2))))
    return min(x for x, _ in pts), max(x for x, _ in pts), min(y for _, y in pts), max(y for _, y in pts)


class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prepared = engine.prepare(DOC, FONT, engine.Config())

    def test_font(self):
        font = engine.Font(FONT)
        self.assertGreater(font.stats()["glyphs"], 100)
        self.assertTrue(font.stats()["has_cyrillic"])
        self.assertTrue(font.stats()["has_latin"])
        # A stray M/L subpath used to become a ghost dot at every glyph start.
        self.assertEqual(sum(len(g.dots) for g in font.glyphs.values()), 0)

    def test_bundled_font_scripts(self):
        czizh = engine.Font(FONT)
        self.assertTrue(czizh.has_latin)
        self.assertTrue(czizh.has_cyrillic)
        self.assertIn("A", czizh.glyphs)
        self.assertIn("А", czizh.glyphs)
        czizh2 = engine.Font(os.path.join(FONT_DIR, "Czizh Pen 2.svg"))
        self.assertTrue(czizh2.has_latin)
        self.assertTrue(czizh2.has_cyrillic)
        self.assertGreater(czizh2.stats()["variants"], 0)
        tech = engine.Font(os.path.join(FONT_DIR, "HersheySans.svg"))
        self.assertTrue(tech.has_latin)
        self.assertFalse(tech.has_cyrillic)
        self.assertIn("A", tech.glyphs)
        self.assertNotIn("А", tech.glyphs)

    def test_auto_hyphenation_by_script(self):
        hyphen = engine.Hyphenator("auto")
        self.assertTrue(hyphen.splits("internationalization"))
        self.assertTrue(hyphen.splits("княжество"))
        self.assertFalse(engine.Hyphenator("en").splits("княжество"))

    def test_path_parser_keeps_subpath_together(self):
        strokes, dots = engine.parse_svg_path("M 1 1 L 2 2 L 3 3 M 10 10 L 11 11")
        self.assertEqual(dots, [])
        self.assertEqual(len(strokes), 2)
        self.assertEqual(len(strokes[0]), 3)
        self.assertEqual(strokes[1], [(10.0, 10.0), (11.0, 11.0)])
        closed, _ = engine.parse_svg_path("M 0 0 L 10 0 Z")
        self.assertEqual(closed[0][-1], (0.0, 0.0))

    def test_document(self):
        self.assertEqual(self.prepared.page_count, 2)
        self.assertGreater(self.prepared.doc_stats["chars"], 900)
        self.assertTrue(self.prepared.pages[0])

    def test_svg_and_gcode_inside_sheet(self):
        cfg = self.prepared.cfg
        page = engine.render_page(self.prepared, 1)
        x0, x1, y0, y1 = svg_bounds(page["svg"])
        self.assertGreaterEqual(x0, 0)
        self.assertLessEqual(x1, cfg.page_w)
        self.assertGreaterEqual(y0, 0)
        self.assertLessEqual(y1, cfg.page_h)
        gx0, gx1, gy0, gy1 = gcode_bounds(page["gcode"])
        self.assertAlmostEqual(gx0, x0, places=2)
        self.assertAlmostEqual(gx1, x1, places=2)
        self.assertAlmostEqual(gy0, y0, places=2)
        self.assertAlmostEqual(gy1, y1, places=2)
        self.assertTrue(page["gcode"].rstrip().endswith("M2"))
        self.assertIn("G21", page["gcode"])
        self.assertIn("G90", page["gcode"])

    def test_y_flip_and_origin(self):
        cfg = engine.Config.from_dict({"y_flip": True, "origin_x": 5, "origin_y": 3,
                                       "origin_g92": False, "frame": False})
        prepared = engine.prepare(DOC, FONT, cfg)
        page = engine.render_page(prepared, 1)
        gx0, gx1, gy0, gy1 = gcode_bounds(page["gcode"])
        self.assertGreaterEqual(gx0, 5)
        self.assertGreaterEqual(gy0, 3)
        self.assertLessEqual(gy1, cfg.page_h + 3 + 0.01)

    def test_g92_origin_mode(self):
        cfg = engine.Config.from_dict({"origin_x": 5, "origin_y": 3,
                                      "origin_g92": True, "frame": False})
        prepared = engine.prepare(DOC, FONT, cfg)
        page = engine.render_page(prepared, 1)
        lines = page["gcode"].splitlines()
        self.assertIn("G92 X-5.000 Y-3.000 ; set work origin", lines)
        self.assertIn("; origin_mode=g92", lines)
        self.assertEqual(lines[-2], "G0 X-5.000 Y-3.000 F5000 ; return to origin")
        # The path coordinates themselves are not shifted by origin_x/y.
        base = engine.prepare(DOC, FONT, engine.Config.from_dict({"frame": False}))
        bx0, _bx1, by0, _by1 = gcode_bounds(engine.render_page(base, 1)["gcode"])
        gx0, _gx1, gy0, _gy1 = gcode_bounds(page["gcode"])
        self.assertAlmostEqual(gx0, bx0, places=3)
        self.assertAlmostEqual(gy0, by0, places=3)

    def test_axis_command_disables_formula(self):
        cfg = engine.Config.from_dict({
            "flip_x": True, "axis_command": "$3=3", "frame": False,
        })
        prepared = engine.prepare(DOC, FONT, cfg)
        page = engine.render_page(prepared, 1)
        self.assertIn("$3=3 ; axis direction", page["gcode"])
        base = engine.prepare(DOC, FONT, engine.Config.from_dict({"frame": False}))
        base_page = engine.render_page(base, 1)
        gx = re.search(r"G0 X([-\d.]+) Y([-\d.]+)", page["gcode"])
        bx = re.search(r"G0 X([-\d.]+) Y([-\d.]+)", base_page["gcode"])
        self.assertAlmostEqual(float(gx.group(1)), float(bx.group(1)), places=3)

    def test_deterministic(self):
        a = engine.render_page(self.prepared, 1, guides=False)["svg"]
        b = engine.render_page(self.prepared, 1, guides=False)["svg"]
        self.assertEqual(a, b)

    def test_page_spec(self):
        self.assertEqual(engine.parse_page_spec("1-3, 5,2"), [1, 2, 3, 5])
        self.assertEqual(engine.parse_page_spec("50-60", max_page=3), [])
        self.assertEqual(engine.parse_page_spec("3-1"), [1, 2, 3])

    def test_transform_scope(self):
        odd = engine.Config.from_dict({"rotate": 90, "transform_scope": "odd"})
        self.assertEqual([engine.page_transform(odd, n).active for n in range(1, 6)],
                         [True, False, True, False, True])
        even = engine.Config.from_dict({"rotate": 90, "transform_scope": "even"})
        self.assertEqual([engine.page_transform(even, n).active for n in range(1, 6)],
                         [False, True, False, True, False])
        custom = engine.Config.from_dict({
            "rotate": -90, "flip_x": True, "transform_scope": "custom",
            "transform_pages": "2,4",
        })
        self.assertEqual([engine.page_transform(custom, n).active for n in range(1, 6)],
                         [False, True, False, True, False])

    def test_rotation_changes_canvas_and_bounds(self):
        cfg = engine.Config.from_dict({"rotate": 90, "frame": False})
        prepared = engine.prepare(DOC, FONT, cfg)
        page = engine.render_page(prepared, 1)
        self.assertEqual(page["page_w"], cfg.page_h)
        self.assertEqual(page["page_h"], cfg.page_w)
        self.assertEqual(page["transform"]["label"], "90° ↻")
        x0, x1, y0, y1 = svg_bounds(page["svg"])
        self.assertLessEqual(x1, page["page_w"])
        self.assertLessEqual(y1, page["page_h"])
        gx0, gx1, gy0, gy1 = gcode_bounds(page["gcode"])
        self.assertLessEqual(gx1, page["page_w"])
        self.assertLessEqual(gy1, page["page_h"])
        self.assertIn("canvas 297.0 x 210.0 mm", page["gcode"])
        self.assertIn("orientation: rot90cw", page["gcode"])

    def test_flip_is_gcode_only(self):
        plain = engine.prepare(DOC, FONT, engine.Config.from_dict({"frame": False}))
        flipped = engine.prepare(DOC, FONT, engine.Config.from_dict({
            "frame": False, "flip_x": True, "y_flip": True,
        }))
        a = engine.render_page(plain, 1, guides=False)
        b = engine.render_page(flipped, 1, guides=False)
        # Axis inversion is a plotter-coordinate compensation: the paper view
        # (SVG/PDF) must stay the same.
        self.assertEqual(a["svg"], b["svg"])
        self.assertNotEqual(a["gcode"], b["gcode"])
        self.assertEqual(b["transform"]["label"], "X↔ · Y↕ · G-code")
        self.assertIn("orientation: x-mirror y-mirror", b["gcode"])
        ga = re.search(r"G0 X([-\d.]+) Y([-\d.]+)", a["gcode"])
        gb = re.search(r"G0 X([-\d.]+) Y([-\d.]+)", b["gcode"])
        ax, ay = float(ga.group(1)), float(ga.group(2))
        bx, by = float(gb.group(1)), float(gb.group(2))
        self.assertAlmostEqual(bx, 210.0 - ax, places=3)
        self.assertAlmostEqual(by, 297.0 - ay, places=3)

    def test_short_line_is_not_justified(self):
        font = engine.Font(FONT)
        cfg = engine.Config.from_dict({
            "page_w": 155, "page_h": 202, "margin_l": 5, "margin_r": 5,
            "margin_t": 3, "margin_b": 3, "lines": 20, "pitch": 10,
            "x_height": 3, "jitter": 0, "fill_lines": True,
        })
        text = "привет"

        def positions(fill):
            lay = engine.Layout(font, cfg)
            lay.lines = [{"y": 10, "runs": []}]
            lay._emit_line(text, 10, 3, False, "left", False, fill)
            return [round(r["x"], 4) for r in lay.lines[-1]["runs"]]

        self.assertEqual(positions(False), positions(True))

    def test_one_column_table_keeps_paragraph_breaks(self):
        import tempfile
        from docx import Document

        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "table.docx")
            doc = Document()
            table = doc.add_table(rows=1, cols=1)
            cell = table.rows[0].cells[0]
            cell.text = "Вопросы лекции:"
            cell.add_paragraph("1. Первый вопрос.")
            cell.add_paragraph("2. Второй вопрос.")
            doc.save(path)
            blocks = engine.read_docx(path)
            texts = [b.text for b in blocks]
            self.assertIn("Вопросы лекции:", texts)
            self.assertIn("1. Первый вопрос.", texts)
            self.assertIn("2. Второй вопрос.", texts)

    def test_letter_er_joins_top_left_and_right_tail_without_overlap(self):
        font = engine.Font(FONT)
        g = font.glyphs["р"]
        self.assertIsNotNone(g.entry)
        self.assertIsNotNone(g.exit)
        # Entry is near the top of the stem; exit is on the right side/tail.
        self.assertGreaterEqual(g.entry[1], g.bbox[3] * 0.72)
        self.assertGreaterEqual(g.exit[0], g.bbox[2] * 0.85)

        cfg = engine.Config.from_dict({
            "page_w": 210, "page_h": 297, "margin_l": 10, "margin_r": 10,
            "margin_t": 10, "margin_b": 10, "x_height": 4, "jitter": 0,
            "connect": True, "variants": True,
        })
        lay = engine.Layout(font, cfg)
        lay.add_block(engine.Block("p", "крупные операции Завершение территорию Красной Европу"))
        pages = lay.finish()
        line = pages[0][0]
        s = lay.s
        checked = 0
        for idx, run in enumerate(line["runs"]):
            if idx == 0:
                continue
            prev_run = line["runs"][idx - 1]
            prev_ch, ch = prev_run["ch"], run["ch"]
            if run.get("prev") != prev_ch or (prev_ch != "р" and ch != "р"):
                continue
            if not engine.joinable(prev_ch, ch, False):
                continue
            s_prev = font.place(prev_ch, prev_run["x"], prev_run["y"], s * prev_run["size"], None, cfg)
            s_cur = font.place(ch, run["x"], run["y"], s * run["size"], None, cfg)
            a = font.anchor_mm(prev_ch, prev_run["x"], prev_run["y"], s * prev_run["size"], False, cfg)
            b = font.anchor_mm(ch, run["x"], run["y"], s * run["size"], True, cfg)
            lnk = engine.er_connector(a, b, cfg.x_height, to_er=(ch == "р"),
                                      prev_strokes=s_prev, cur_strokes=s_cur)
            self.assertTrue(lnk, f"Expected clean connector for {prev_ch}->{ch}")
            self.assertFalse(engine._link_overlaps(lnk, s_prev, a))
            self.assertFalse(engine._link_overlaps(lnk, s_cur, b))
            checked += 1
        self.assertGreaterEqual(checked, 10)

    def test_axis_direction_inversion(self):
        tf = engine.PageTransform(210, 297, flip_x=True, flip_y=True,
                                  invert_mode="direction")
        self.assertEqual(tf.plot_point(10, 5), (-10, -5))
        self.assertEqual(tf.label, "X− · Y− · G-code")
        self.assertEqual(tf.label_ascii, "x-neg y-neg")
        mirror = engine.PageTransform(210, 297, flip_x=True, flip_y=True)
        self.assertEqual(mirror.plot_point(10, 5), (200, 292))

    def test_direction_inversion_without_g92(self):
        cfg = engine.Config.from_dict({
            "flip_x": True, "y_flip": True, "invert_mode": "direction",
            "origin_g92": False, "frame": False,
        })
        page = engine.render_page(engine.prepare(DOC, FONT, cfg), 1)
        self.assertNotIn("G92", page["gcode"])
        self.assertIn("; invert_mode=direction", page["gcode"])
        gx0, gx1, gy0, gy1 = gcode_bounds(page["gcode"])
        self.assertLess(gx0, 0)
        self.assertLess(gy0, 0)

    def test_transform_corner_mapping(self):
        tf = engine.PageTransform(210, 297, rotate=90)
        self.assertEqual(tf.art_point(0, 0), (297, 0))
        self.assertEqual(tf.art_point(210, 297), (0, 210))
        self.assertEqual((tf.canvas_w, tf.canvas_h), (297, 210))
        ccw = engine.PageTransform(210, 297, rotate=-90)
        self.assertEqual(ccw.art_point(0, 0), (0, 210))
        self.assertEqual(ccw.art_point(210, 297), (297, 0))

    def test_return_home(self):
        prepared = engine.prepare(DOC, FONT, engine.Config())
        page = engine.render_page(prepared, 1)
        lines = page["gcode"].splitlines()
        self.assertIn("; return_home=yes", lines)
        self.assertEqual(lines[-1], "M2")
        self.assertEqual(lines[-2], "G0 X0.000 Y0.000 F5000 ; return to origin")
        self.assertEqual(lines[-3], "G0 Z0.00 F8000")
        off = engine.prepare(DOC, FONT, engine.Config.from_dict({"return_home": False}))
        page_off = engine.render_page(off, 1)
        self.assertIn("; return_home=no", page_off["gcode"])
        self.assertNotIn("return to origin", page_off["gcode"])
        self.assertEqual(page_off["gcode"].splitlines()[-1], "M2")

    def test_heading_bold_switch(self):
        plain = engine.prepare(DOC, FONT, engine.Config())
        headings = [b for b in plain.blocks if b.kind == "h"]
        self.assertTrue(any(b.bold for b in headings))
        self.assertTrue(any((b.level or 1) >= 2 for b in headings))
        no_bold = engine.prepare(DOC, FONT,
                                 engine.Config.from_dict({"heading_bold": False}))
        self.assertFalse(any(b.bold for b in no_bold.blocks if b.kind == "h"))
        # Body bold from the source is ignored unless explicitly enabled.
        self.assertFalse(any(b.bold for b in plain.blocks if b.kind != "h"))

    def test_heading_spacing(self):
        cfg = engine.Config.from_dict({
            "h1_before": 2, "h1_after": 1,
            "h2_before": 1, "h2_after": 3,
        })
        h1 = engine.Block("h", "H1", level=1)
        h2 = engine.Block("h", "H2", level=2)
        body = engine.Block("p", "text")
        self.assertEqual(engine.heading_spacing(cfg, h1), (2, 1))
        self.assertEqual(engine.heading_spacing(cfg, h2), (1, 3))
        self.assertEqual(engine.heading_spacing(cfg, body), (0, 0))

        plain = engine.prepare(DOC, FONT, engine.Config())
        spaced = engine.prepare(DOC, FONT, engine.Config.from_dict({
            "h1_after": 2, "h2_after": 1,
        }))
        blank_plain = sum(1 for page in plain.pages for line in page if not line["runs"])
        blank_spaced = sum(1 for page in spaced.pages for line in page if not line["runs"])
        self.assertGreater(blank_spaced, blank_plain)

    def test_first_page_start_line(self):
        plain = engine.prepare(DOC, FONT, engine.Config())
        self.assertTrue(plain.pages[0][0]["runs"])
        offset = engine.prepare(DOC, FONT, engine.Config.from_dict({
            "first_page_line": 5, "h1_before": 2,
        }))
        page = offset.pages[0]
        self.assertEqual([len(line["runs"]) for line in page[:4]], [0, 0, 0, 0])
        self.assertTrue(page[4]["runs"])
        # The first heading must not add its "before" gap on top of the page offset.
        self.assertEqual([len(line["runs"]) for line in page[:4]], [0, 0, 0, 0])
        # Page 2 is not offset.
        self.assertTrue(offset.pages[1][0]["runs"])
        limited = engine.prepare(DOC, FONT, engine.Config.from_dict({
            "lines": 10, "first_page_line": 99,
        }))
        self.assertTrue(any("Стартовая строка" in w["text"] for w in limited.warnings))

    def test_hyphenation_punctuation(self):
        hyphen = engine.Hyphenator("ru")
        variants = hyphen.splits("княжество,")
        self.assertTrue(variants)
        self.assertTrue(any(head + tail == "княжество," for head, tail in variants))
        self.assertTrue(all(tail.endswith(",") for _head, tail in variants))
        self.assertTrue(any(head == "кня" for head, _tail in variants))
        self.assertIsNone(engine.Hyphenator("ru").split("кот"))

    def test_capital_does_not_leave_a_chasm(self):
        font = engine.Font(FONT)
        upper = font.glyphs["Р"]
        lower = font.glyphs["у"]
        gap_units = upper.adv + lower.bbox[0] - upper.bbox[2]
        self.assertLess(gap_units, 40)
        self.assertLess(gap_units / font.x_height_units, 0.1)

    def test_hyphenation_fills_the_line(self):
        font = engine.Font(FONT)
        cfg = engine.Config()
        layout = engine.Layout(font, cfg)
        short = font.measure("это госу-", layout.s, 1.0, cfg)
        long = font.measure("это государ-", layout.s, 1.0, cfg)
        self.assertLess(short, long)
        lines = layout._wrap("это государство", long + 0.05,
                             long + 0.05, 1.0)
        self.assertTrue(lines[0].endswith("государ-"), lines)
        # A fraction of a millimetre may be absorbed by condensing the line;
        # the longer syllable is still preferred over leaving a hole.
        lines = layout._wrap("это государство", long - 0.1,
                             long - 0.1, 1.0)
        self.assertTrue(lines[0].endswith("государ-"), lines)

    def test_fill_lines_tracking(self):
        font = engine.Font(FONT)
        cfg = engine.Config.from_dict({
            "page_w": 100, "page_h": 140, "margin_l": 10, "margin_r": 10,
            "margin_t": 5, "margin_b": 5, "lines": 10, "pitch": 8,
            "x_height": 4, "jitter": 0, "fill_lines": True,
        })
        layout = engine.Layout(font, cfg)
        layout._next_line()
        layout._emit_line("а б а б а б а б а б", 10, 1.0, False, "left", True, True)
        runs = layout.lines[0]["runs"]
        gap = runs[1]["x"] - runs[0]["x"] - font.advance("а", layout.s, 1.0, cfg)
        natural = font.advance(" ", layout.s, 1.0, cfg)
        self.assertGreater(gap, natural + 0.1)

    def test_a5_custom_grid(self):
        cfg = engine.Config.from_dict({
            "page_w": 148, "page_h": 210,
            "margin_l": 13, "margin_r": 13, "margin_t": 15, "margin_b": 15,
            "frame_margin": 8, "lines": 20, "pitch": 8, "x_height": 3.4,
        })
        prepared = engine.prepare(DOC, FONT, cfg)
        page = engine.render_page(prepared, 1)
        x0, x1, y0, y1 = svg_bounds(page["svg"])
        self.assertGreaterEqual(x0, 0)
        self.assertLessEqual(x1, 148)
        self.assertLessEqual(y1, 210)
        self.assertLessEqual(page["stats"]["lines"], 20)

    def test_no_text(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as f:
            path = f.name
        try:
            with self.assertRaises(Exception):
                engine.prepare(path, FONT, engine.Config())
        finally:
            os.unlink(path)

    def test_rotation_with_direction_and_mirror_inversion(self):
        # Direction mode after 90 deg CW rotation must produce negative coords
        # within [-297..0] x [-210..0], never 297 + y (> 297).
        tf_dir = engine.PageTransform(
            210, 297, rotate=90, flip_x=True, flip_y=True, invert_mode="direction"
        )
        px, py = tf_dir.plot_point(20, 30)
        self.assertEqual((px, py), (-267, -20))
        self.assertLessEqual(px, 0)
        self.assertGreaterEqual(px, -297)

        # Mirror X after 90 deg CW rotation must mirror the machine X axis
        # (canvas_w = 297), not the machine Y axis.
        tf_mir = engine.PageTransform(
            210, 297, rotate=90, flip_x=True, flip_y=False, invert_mode="mirror"
        )
        ax, ay = tf_mir.art_point(20, 30)
        mx, my = tf_mir.plot_point(20, 30)
        self.assertEqual((mx, my), (297 - ax, ay))

    def test_hershey_sans_latin_x_height(self):
        tech = engine.Font(os.path.join(FONT_DIR, "HersheySans.svg"))
        self.assertAlmostEqual(tech.x_height_units, 441.0, places=1)

    def test_smart_spacing_uses_right_ink_edge_for_positive_bearing(self):
        # A scanned glyph may sit well to the right of its origin.  Width-only
        # tightening ("advance = ink width + 30") then puts the next letter on
        # top of the glyph's right-hand tail.  Cyrillic "д" in Zahar 2 is such
        # a glyph; keep the advance at least at the real right ink edge.
        import tempfile

        svg = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg">
  <defs>
    <font id="BearingTest" horiz-adv-x="500">
      <font-face font-family="BearingTest" units-per-em="1000"
                 ascent="800" descent="-200" x-height="300"/>
      <glyph unicode="д" glyph-name="de" horiz-adv-x="620"
             d="M 150 0 L 500 0"/>
    </font>
  </defs>
</svg>
"""
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "bearing-test.svg")
            with open(path, "w", encoding="utf-8") as f:
                f.write(svg)
            font = engine.Font(path)
            glyph = font.glyphs["д"]
            self.assertGreaterEqual(glyph.adv, glyph.bbox[2] + 29.9)
            self.assertAlmostEqual(glyph.adv, 530.0, places=1)

    def test_pair_spacing_tightens_only_between_body_extents(self):
        # The ascender of "б" reaches far to the right, but its body ends much
        # earlier.  The next letter may tuck under the ascender; the pair
        # advance must use the inked body, not the complete bounding box.
        import tempfile

        svg = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg">
  <defs>
    <font id="PairTest" horiz-adv-x="500">
      <font-face font-family="PairTest" units-per-em="1000"
                 ascent="800" descent="-200" x-height="300"/>
      <glyph unicode="а" glyph-name="a" horiz-adv-x="230"
             d="M 0 0 L 200 0"/>
      <glyph unicode="б" glyph-name="be" horiz-adv-x="800"
             d="M 0 0 L 300 0 L 337.5 300 L 600 600"/>
    </font>
  </defs>
</svg>
"""
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "pair-test.svg")
            with open(path, "w", encoding="utf-8") as f:
                f.write(svg)
            font = engine.Font(path)
            s = 1.0 / font.x_height_units
            base = font.advance("б", s, 1.0)
            pair = font.advance("б", s, 1.0, next_ch="а")
            self.assertLess(pair, base)
            self.assertAlmostEqual(font.measure("ба", s, 1.0),
                                   pair + font.advance("а", s, 1.0))

    def test_capital_er_leaves_from_bottom_leg(self):
        # Capital Cyrillic Er must connect from the bottom of its leg, not from
        # the upper bowl.  The long connector is allowed for this pair.
        import tempfile

        svg = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg">
  <defs>
    <font id="ErTest" horiz-adv-x="500">
      <font-face font-family="ErTest" units-per-em="1000"
                 ascent="800" descent="-200" x-height="300"/>
      <glyph unicode="Р" glyph-name="er" horiz-adv-x="600"
             d="M 10 100 L 50 0 L 300 500 M 300 200 L 500 400 L 400 600"/>
    </font>
  </defs>
</svg>
"""
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "er-test.svg")
            with open(path, "w", encoding="utf-8") as f:
                f.write(svg)
            font = engine.Font(path)
            glyph = font.glyphs["Р"]
            self.assertEqual(glyph.exit, (50.0, 0.0))
            self.assertTrue(engine.capital_er_connector((0, 0), (10, 1), 4.0))

    def test_glyph_variation_changes_shape_not_only_slant(self):
        # Each occurrence gets a deterministic shape variation.  The test seeds
        # are chosen so that width and height both differ; a pure shear/slant
        # would keep the height unchanged.
        font = engine.Font(FONT)
        cfg = engine.Config()
        s = 1.0 / font.x_height_units
        first = font.place("а", 0, 0, s, 0, cfg, variation=0)
        again = font.place("а", 0, 0, s, 0, cfg, variation=0)
        second = font.place("а", 0, 0, s, 0, cfg, variation=2)
        self.assertEqual(first, again)
        self.assertNotEqual(first, second)

        def size(strokes):
            pts = [p for stroke in strokes for p in stroke]
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            return max(xs) - min(xs), max(ys) - min(ys)

        self.assertNotAlmostEqual(size(first)[0], size(second)[0], places=2)
        self.assertNotAlmostEqual(size(first)[1], size(second)[1], places=2)
        self.assertNotEqual(
            font.anchor_mm("а", 0, 0, s, False, cfg, variant=0, variation=0),
            font.anchor_mm("а", 0, 0, s, False, cfg, variant=0, variation=2),
        )

    def test_layout_assigns_unique_variation_seeds(self):
        font = engine.Font(FONT)
        layout = engine.Layout(font, engine.Config())
        layout.add_block(engine.Block(text="ааа"))
        pages = layout.finish()
        runs = pages[0][0]["runs"]
        self.assertEqual([r["variation"] for r in runs], [0, 1, 2])

    def test_variant_mode_classic_vs_vivid(self):
        # Classic mode uses only .variants.json (no procedural per-occurrence
        # shape warp), while vivid mode adds deterministic shape variation.
        font = engine.Font(FONT)
        cfg_classic = engine.Config.from_dict({
            "variants": True, "variant_mode": "classic",
            "connect": False, "jitter": 0, "frame": False,
        })
        cfg_vivid = engine.Config.from_dict({
            "variants": True, "variant_mode": "vivid",
            "connect": False, "jitter": 0, "frame": False,
        })
        lay_c = engine.Layout(font, cfg_classic)
        lay_c.add_block(engine.Block(text="а " * 6))
        pages_c = lay_c.finish()
        paths_c = engine.page_text_paths(font, cfg_classic, lay_c.s, pages_c[0], cfg_classic.x_height)

        lay_v = engine.Layout(font, cfg_vivid)
        lay_v.add_block(engine.Block(text="а " * 6))
        pages_v = lay_v.finish()
        paths_v = engine.page_text_paths(font, cfg_vivid, lay_v.s, pages_v[0], cfg_vivid.x_height)

        # Group strokes per occurrence (glyph 'а' can have multiple strokes).
        # In classic mode, the (n_var + 1)-th occurrence wraps around the
        # .variants.json pool and matches the 1st; in vivid mode it differs.
        def norm_glyph(strokes):
            pts = [p for st in strokes for p in st]
            x0 = min(p[0] for p in pts)
            y0 = min(p[1] for p in pts)
            return [[(round(p[0] - x0, 4), round(p[1] - y0, 4)) for p in st] for st in strokes]

        n_var = len(font.variants.get("а") or []) or 1
        per_c = len(paths_c) // 6
        per_v = len(paths_v) // 6
        self.assertGreater(per_c, 0)
        self.assertEqual(
            norm_glyph(paths_c[0:per_c]),
            norm_glyph(paths_c[n_var * per_c:(n_var + 1) * per_c]),
        )
        self.assertNotEqual(
            norm_glyph(paths_v[0:per_v]),
            norm_glyph(paths_v[n_var * per_v:(n_var + 1) * per_v]),
        )

    def test_overlong_token_is_wrapped_inside_sheet(self):
        font = engine.Font(FONT)
        cfg = engine.Config.from_dict({"frame": False, "jitter": 0})
        lay = engine.Layout(font, cfg)
        url = "https://github.com/Gobun66/Handwrite-plot/releases/download/v1.0.1/Handwrite-plot-1.0.1-portable.zip"
        lay.add_block(engine.Block("p", url))
        pages = lay.finish()
        self.assertGreaterEqual(len(pages[0]), 2)
        paths = engine.page_text_paths(font, cfg, lay.s, pages[0], cfg.x_height)
        xs = [p[0] for stroke in paths for p in stroke]
        self.assertGreaterEqual(min(xs), 0)
        self.assertLessEqual(max(xs), cfg.page_w)

    def test_ruled_lines_cover_full_grid_on_partial_page(self):
        # Page 2 of demo.docx is only partially filled, yet ruled_lines must
        # draw all cfg.lines lines on the sheet.
        cfg = engine.Config.from_dict({"ruled_lines": True, "frame": False, "lines": 28})
        prepared = engine.prepare(DOC, FONT, cfg)
        decor = engine.decoration_paths(cfg, prepared.pages[-1])
        self.assertEqual(len(decor), 28)

    def test_multiline_and_empty_specimen(self):
        svg = engine.render_specimen(FONT, "Аа\nБб")
        self.assertEqual(svg.count("<line "), 2)
        empty_svg = engine.render_specimen(FONT, "   ")
        self.assertIn("<svg ", empty_svg)

    def test_variants_preserve_dots_and_server_guards(self):
        import json
        import tempfile
        import server

        validated = server.validate_variants_payload({
            "chars": {".": {"paths": ["M 100 0"]}}
        })
        self.assertIn(".", validated["chars"])

        with tempfile.TemporaryDirectory() as td:
            fid = "a" * 32
            shutil = __import__("shutil")
            svg_dst = os.path.join(td, fid + ".svg")
            shutil.copyfile(FONT, svg_dst)
            with open(os.path.join(td, fid + ".variants.json"), "w", encoding="utf-8") as vf:
                json.dump({"chars": {"ё": {"paths": ["M 50 0 L 150 0 M 80 520"]}}}, vf)
            f = engine.Font(svg_dst)
            placed = f.place("ё", 10.0, 20.0, 0.01, variant=0)
            # 1 line stroke + 1 spiral dot loop
            self.assertEqual(len(placed), 2)

    def test_archive_and_page_axis_inversion_filenames(self):
        import server

        self.assertEqual(
            server.archive_filename("Лекция №1 (итог).docx"),
            "handwrite-Лекция №1 (итог)-archive.zip",
        )
        self.assertEqual(
            server.archive_filename('bad:name*with?chars.pdf'),
            "handwrite-bad name with chars-archive.zip",
        )
        self.assertEqual(
            server.archive_filename(r"C:\folder\sub/report.docx"),
            "handwrite-report-archive.zip",
        )
        self.assertEqual(server.archive_filename(""), "handwrite-document-archive.zip")

        self.assertEqual(server.page_filename_base(1, {"flip_x": False, "flip_y": False}), "page-01")
        self.assertEqual(server.page_filename_base(2, {"flip_x": True, "flip_y": False}), "page-02-inv-X")
        self.assertEqual(server.page_filename_base(3, {"flip_x": False, "flip_y": True}), "page-03-inv-Y")
        self.assertEqual(server.page_filename_base(4, {"flip_x": True, "flip_y": True}), "page-04-inv-X-Y")
        for fn in ("page_01.svg", "page-01.gcode", "page-01-inv-X.gcode",
                   "page-02-inv-Y.pdf", "page-03-inv-X-Y.gcode"):
            self.assertTrue(server.PAGE_FILE_RE.match(fn), fn)

    def test_job_buffer_pruning_and_deletion(self):
        import json
        import tempfile
        import time
        import server

        old_jobs = server.JOBS
        try:
            with tempfile.TemporaryDirectory() as td:
                server.JOBS = td
                jids = []
                for idx in range(7):
                    jid = f"{idx + 1:032x}"
                    jids.append(jid)
                    d = os.path.join(td, jid)
                    os.makedirs(d, exist_ok=True)
                    with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as f:
                        json.dump({"id": jid, "status": "done", "doc": {"filename": f"doc{idx}.docx"}, "pages": []}, f)
                    ts = time.time() - (10 - idx) * 10
                    os.utime(d, (ts, ts))

                removed = server.prune_job_buffer(max_jobs=5)
                self.assertEqual(removed, 2)
                remaining = [j["id"] for j in server.list_jobs()]
                self.assertEqual(len(remaining), 5)
                self.assertNotIn(jids[0], remaining)
                self.assertNotIn(jids[1], remaining)
                self.assertIn(jids[-1], remaining)

                server.delete_job(jids[-1])
                self.assertEqual(len(server.list_jobs()), 4)

                cleared = server.clear_jobs()
                self.assertEqual(cleared, 4)
                self.assertEqual(server.list_jobs(), [])
        finally:
            server.JOBS = old_jobs

    def test_version_comparison_edition_and_update_check(self):
        import io
        import json
        import tempfile
        from unittest import mock
        import server

        self.assertEqual(server.parse_version("v1.0.3"), (1, 0, 3))
        self.assertTrue(server.is_newer_version("v1.0.4", "1.0.3"))
        self.assertTrue(server.is_newer_version("1.1.0", "1.0.9"))
        self.assertFalse(server.is_newer_version("v1.0.3", "1.0.3"))
        self.assertFalse(server.is_newer_version("1.0.2", "1.0.3"))

        old_data, old_app, old_fonts = server.DATA, server.APP_DIR, server.CUSTOM_FONTS
        try:
            with tempfile.TemporaryDirectory() as td:
                server.DATA = td
                server.APP_DIR = td
                server.CUSTOM_FONTS = os.path.join(td, "fonts")
                os.makedirs(server.CUSTOM_FONTS, exist_ok=True)
                self.assertEqual(server.detect_edition(), "public")

                # Detected via seeded personal font tag
                with open(os.path.join(server.CUSTOM_FONTS, "abc.json"), "w", encoding="utf-8") as f:
                    json.dump({"name": "Никита 4", "tag": "личный"}, f, ensure_ascii=False)
                self.assertEqual(server.detect_edition(), "personal")
                os.remove(os.path.join(server.CUSTOM_FONTS, "abc.json"))
                self.assertEqual(server.detect_edition(), "public")

                # Detected via edition.json marker
                with open(os.path.join(td, "edition.json"), "w", encoding="utf-8") as f:
                    json.dump({"edition": "personal"}, f)
                self.assertEqual(server.detect_edition(), "personal")

                # Mock GitHub latest release response
                fake_body = json.dumps({
                    "tag_name": "v9.9.9",
                    "html_url": "https://github.com/Teker325/Handwrite-plot/releases/tag/v9.9.9",
                }).encode("utf-8")

                class _Resp(io.BytesIO):
                    def __enter__(self):
                        return self
                    def __exit__(self, *a):
                        return False

                with mock.patch("urllib.request.urlopen", return_value=_Resp(fake_body)):
                    res = server.check_for_update(force=True)
                self.assertTrue(res["checked"])
                self.assertTrue(res["update_available"])
                self.assertEqual(res["latest"], "9.9.9")
                self.assertEqual(res["edition"], "personal")

                with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")):
                    offline = server.check_for_update(force=True)
                self.assertFalse(offline["checked"])
                self.assertFalse(offline["update_available"])
        finally:
            server.DATA, server.APP_DIR, server.CUSTOM_FONTS = old_data, old_app, old_fonts
            server._UPDATE_CACHE["ts"] = 0.0
            server._UPDATE_CACHE["data"] = None

    def test_direct_text_input_store_and_prepare(self):
        import tempfile
        import server

        old_uploads = server.UPLOADS
        try:
            with tempfile.TemporaryDirectory() as td:
                server.UPLOADS = td
                meta = server.store_text_document(
                    "# Конспект\n\nПервая строка текста.\n- пункт списка",
                    title="Мой конспект",
                )
                self.assertEqual(meta["kind"], "TXT")
                self.assertEqual(meta["filename"], "Мой конспект.txt")
                self.assertEqual(meta["source_mode"], "text")

                src = os.path.join(td, meta["id"], "source.txt")
                blocks = engine.read_document(src, engine.Config())
                self.assertEqual(blocks[0].kind, "h")
                self.assertEqual(blocks[0].level, 1)
                self.assertEqual(blocks[1].kind, "p")
                self.assertEqual(blocks[2].kind, "li")

                # Re-updating in place reuses the same doc_id
                meta2 = server.store_text_document("Обновлённый текст", title="Новый", doc_id=meta["id"])
                self.assertEqual(meta2["id"], meta["id"])
                self.assertEqual(meta2["filename"], "Новый.txt")

                prepared = engine.prepare(src, FONT, engine.Config())
                self.assertGreaterEqual(prepared.page_count, 1)
        finally:
            server.UPLOADS = old_uploads

    def test_tabs_and_multiple_spaces_collapse_after_numbers(self):
        font = engine.Font(FONT)
        text, missing, _repl = font.canonicalize("1.\tМагдебургское право. 2.\t\tВеликое   княжество")
        self.assertEqual(text, "1. Магдебургское право. 2. Великое княжество")
        self.assertNotIn("  ", text)
        self.assertEqual(missing, [])

        # Degree sign after N (e.g. "N° 1") should not leave a missing-glyph hole
        text2, missing2, _repl2 = font.canonicalize("Семинар N\u00b0 1.")
        self.assertNotIn("\u00b0", missing2)
        self.assertNotIn("  ", text2)

    def test_markdown_and_odt_document_support(self):
        import tempfile
        import zipfile
        import server

        md_text = (
            "---\ntitle: Тест\n---\n\n"
            "# Заголовок лекции\n\n"
            "Обычный **жирный** текст со [ссылкой](https://example.com) и `кодом`.\n\n"
            "## Подзаголовок\n"
            "- Первый пункт\n"
            "2. Второй пункт\n\n"
            "| Поле | Значение |\n"
            "|------|----------|\n"
            "| Год  | 1569     |\n"
        )

        odt_xml = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content
    xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
    xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
    xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
    xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"
    xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0">
  <office:automatic-styles>
    <style:style style:name="T1" style:family="text">
      <style:text-properties fo:font-weight="bold"/>
    </style:style>
  </office:automatic-styles>
  <office:body>
    <office:text>
      <text:h text:outline-level="1">Тема из LibreOffice</text:h>
      <text:p>Обычный<text:s text:c="2"/>абзац с <text:span text:style-name="T1">выделением</text:span>.</text:p>
      <text:list>
        <text:list-item><text:p>Пункт списка ODT</text:p></text:list-item>
      </text:list>
      <table:table>
        <table:table-row>
          <table:table-cell><text:p>Колонка 1</text:p></table:table-cell>
          <table:table-cell><text:p>Колонка 2</text:p></table:table-cell>
        </table:table-row>
      </table:table>
    </office:text>
  </office:body>
</office:document-content>
"""
        old_uploads = server.UPLOADS
        try:
            with tempfile.TemporaryDirectory() as td:
                server.UPLOADS = td
                # Markdown via store_document + engine.prepare
                md_meta = server.store_document("notes.md", md_text.encode("utf-8"))
                self.assertEqual(md_meta["kind"], "MD")
                md_src = os.path.join(td, md_meta["id"], "source.md")
                md_blocks = engine.read_document(md_src, engine.Config())
                self.assertEqual(md_blocks[0].kind, "h")
                self.assertEqual(md_blocks[0].text, "Заголовок лекции")
                self.assertIn("ссылкой", md_blocks[1].text)
                self.assertNotIn("https://", md_blocks[1].text)
                self.assertTrue(any(b.kind == "li" and b.bullet == "—" for b in md_blocks))
                self.assertTrue(any("Год — 1569" in b.text for b in md_blocks))
                self.assertGreaterEqual(engine.prepare(md_src, FONT, engine.Config()).page_count, 1)

                # ODT via store_document + engine.prepare
                odt_tmp = os.path.join(td, "sample.odt")
                with zipfile.ZipFile(odt_tmp, "w", zipfile.ZIP_DEFLATED) as zf:
                    zf.writestr("mimetype", "application/vnd.oasis.opendocument.text")
                    zf.writestr("content.xml", odt_xml.encode("utf-8"))
                with open(odt_tmp, "rb") as f:
                    odt_bytes = f.read()
                odt_meta = server.store_document("lecture.odt", odt_bytes)
                self.assertEqual(odt_meta["kind"], "ODT")
                odt_src = os.path.join(td, odt_meta["id"], "source.odt")
                odt_blocks = engine.read_document(odt_src, engine.Config())
                self.assertEqual(odt_blocks[0].kind, "h")
                self.assertEqual(odt_blocks[0].text, "Тема из LibreOffice")
                self.assertTrue(odt_blocks[1].bold)
                self.assertIn("выделением", odt_blocks[1].text)
                self.assertEqual(odt_blocks[2].kind, "li")
                self.assertIn("Колонка 1 — Колонка 2", odt_blocks[3].text)
                self.assertGreaterEqual(engine.prepare(odt_src, FONT, engine.Config()).page_count, 1)
        finally:
            server.UPLOADS = old_uploads


if __name__ == "__main__":
    unittest.main()
