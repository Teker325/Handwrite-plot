"""PERO engine - DOCX/PDF -> handwritten pages -> SVG / G-code.

The layout core follows the handwriting-plotter skill (doc2pen / doc2plot):
single-line SVG fonts, x-height based scaling, notebook-line grid, pyphen
hyphenation, pen-ordered strokes and deterministic jitter.  Unlike the original
scripts, every sheet dimension and line parameter is configurable at runtime,
so the same engine can drive a small web application.

No third-party code is copied verbatim; the algorithms are reimplemented around
the same font format and the same plotter conventions.
"""

from __future__ import annotations

import math
import os
import random
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Iterable

from lxml import etree

SVG_NS = "http://www.w3.org/2000/svg"
NS = {"s": SVG_NS}

LOWER = set("абвгдежзийклмнопрстуфхцчшщъыьэюяё")
XHEIGHT_CHARS = "аоеинустшщьыъэюягклмпхчцз"
# Latin-only fonts (Hershey Sans) have no Cyrillic: measure x-height on the
# Latin lowercase letters without ascenders/descenders instead of guessing.
XHEIGHT_CHARS_LATIN = "acemnorsuvwxz"
DOT_RADIUS_MM = 0.23


class EngineError(Exception):
    """Base class for human-readable engine errors."""


class NoTextError(EngineError):
    """The source file has no extractable text layer."""


# --------------------------------------------------------------------- config


def _num(value, default, lo=None, hi=None):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(out):
        return default
    if lo is not None:
        out = max(lo, out)
    if hi is not None:
        out = min(hi, out)
    return out


def _int(value, default, lo=None, hi=None):
    try:
        out = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    if lo is not None:
        out = max(lo, out)
    if hi is not None:
        out = min(hi, out)
    return out


def _bool(value, default=False):
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() not in {"", "0", "false", "no", "off"}
    return bool(value)


@dataclass
class Config:
    # sheet
    page_w: float = 210.0
    page_h: float = 297.0
    margin_l: float = 20.0
    margin_r: float = 20.0
    margin_t: float = 20.0
    margin_b: float = 20.0
    frame: bool = True
    frame_margin: float = 10.0
    frame_width: float = 0.35
    ruled_lines: bool = False
    # ruled grid
    lines: int = 28
    pitch: float = 8.5
    first_baseline: float = 0.0       # 0 = auto
    first_page_line: int = 1          # 1-based start line on sheet 1
    x_height: float = 4.0
    # writing
    char_spacing: float = 0.0         # percent
    word_spacing: float = 0.8         # extra mm per space
    jitter: float = 0.10              # mm
    slant: float = 0.0                # degrees, positive = to the right
    indent: float = 0.0               # first-line indent, mm
    para_gap: int = 0                 # empty lines between paragraphs
    heading_scale: float = 1.0
    heading_bold: bool = True
    bold_text: bool = False           # honour bold runs from the source document
    h1_before: int = 0
    h1_after: int = 0
    h2_before: int = 0
    h2_after: int = 0
    bold_strength: float = 0.18       # mm, double stroke offset
    connect: bool = True
    connect_capitals: bool = False
    variants: bool = True
    variant_mode: str = "vivid"       # vivid (new, more varied) or classic (old, more similar)
    smart_spacing: bool = True
    hyphenate: bool = True
    language: str = "auto"
    align: str = "left"
    fill_lines: bool = True           # telescope body lines to the right margin
    # plotter
    feed_xy: int = 5000
    feed_z: int = 8000
    pen_down: float = 5.0
    pen_up: float = 0.0
    y_flip: bool = False
    flip_x: bool = False
    invert_mode: str = "mirror"    # mirror or direction (negative coordinates)
    rotate: int = 0                  # 0, 90 (CW), -90 (CCW)
    transform_scope: str = "all"     # all, odd, even, custom
    transform_pages: str = ""        # "1-3,5" for custom
    origin_x: float = 0.0
    origin_y: float = 0.0
    origin_g92: bool = False        # optional: make the current pen position zero
    axis_command: str = ""           # firmware command, e.g. GRBL $3=3
    return_home: bool = True        # G0 X0 Y0 after each sheet
    optimize: bool = True
    bridge: float = 0.45
    line_width: float = 0.35
    simplify_mm: float = 0.06
    # document
    skip_title: bool = False
    title_marker: str = r"^\s*1\.\s"
    indent_numbered: bool = False
    include_tables: bool = True

    @classmethod
    def from_dict(cls, data: dict | None) -> "Config":
        d = data or {}
        cfg = cls()
        cfg.page_w = _num(d.get("page_w"), 210, 40, 2000)
        cfg.page_h = _num(d.get("page_h"), 297, 40, 2000)
        cfg.margin_l = _num(d.get("margin_l"), 20, 0, cfg.page_w / 2 - 1)
        cfg.margin_r = _num(d.get("margin_r"), 20, 0, cfg.page_w / 2 - 1)
        cfg.margin_t = _num(d.get("margin_t"), 20, 0, cfg.page_h / 2 - 1)
        cfg.margin_b = _num(d.get("margin_b"), 20, 0, cfg.page_h / 2 - 1)
        cfg.frame = _bool(d.get("frame"), True)
        cfg.frame_margin = _num(d.get("frame_margin"), 10, 0,
                                min(cfg.page_w, cfg.page_h) / 2 - 1)
        cfg.frame_width = _num(d.get("frame_width"), 0.35, 0.05, 3)
        cfg.ruled_lines = _bool(d.get("ruled_lines"), False)
        cfg.lines = _int(d.get("lines"), 28, 1, 120)
        cfg.pitch = _num(d.get("pitch"), 8.5, 2, 40)
        cfg.first_baseline = _num(d.get("first_baseline"), 0, 0, cfg.page_h)
        cfg.first_page_line = _int(d.get("first_page_line"), 1, 1, 120)
        cfg.x_height = _num(d.get("x_height"), 4.0, 1, 15)
        cfg.char_spacing = _num(d.get("char_spacing"), 0, -25, 60)
        cfg.word_spacing = _num(d.get("word_spacing"), 0.8, -2, 20)
        cfg.jitter = _num(d.get("jitter"), 0.10, 0, 1.5)
        cfg.slant = _num(d.get("slant"), 0, -15, 15)
        cfg.indent = _num(d.get("indent"), 0, 0, 50)
        cfg.para_gap = _int(d.get("para_gap"), 0, 0, 5)
        cfg.heading_scale = _num(d.get("heading_scale"), 1.0, 0.7, 2.2)
        cfg.heading_bold = _bool(d.get("heading_bold"), True)
        cfg.bold_text = _bool(d.get("bold_text"), False)
        cfg.h1_before = _int(d.get("h1_before"), 0, 0, 10)
        cfg.h1_after = _int(d.get("h1_after"), 0, 0, 10)
        cfg.h2_before = _int(d.get("h2_before"), 0, 0, 10)
        cfg.h2_after = _int(d.get("h2_after"), 0, 0, 10)
        cfg.bold_strength = _num(d.get("bold_strength"), 0.18, 0, 1.2)
        cfg.connect = _bool(d.get("connect"), True)
        cfg.connect_capitals = _bool(d.get("connect_capitals"), False)
        cfg.variants = _bool(d.get("variants"), True)
        vmode = str(d.get("variant_mode") or "vivid")
        cfg.variant_mode = vmode if vmode in ("vivid", "classic") else "vivid"
        cfg.smart_spacing = _bool(d.get("smart_spacing"), True)
        cfg.hyphenate = _bool(d.get("hyphenate"), True)
        cfg.language = d.get("language") if d.get("language") in ("ru", "en", "auto") else "auto"
        cfg.align = d.get("align") if d.get("align") in ("left", "center", "right") else "left"
        cfg.fill_lines = _bool(d.get("fill_lines"), True)
        cfg.feed_xy = _int(d.get("feed_xy"), 5000, 100, 30000)
        cfg.feed_z = _int(d.get("feed_z"), 8000, 100, 30000)
        cfg.pen_down = _num(d.get("pen_down"), 5, -50, 50)
        cfg.pen_up = _num(d.get("pen_up"), 0, -50, 50)
        cfg.y_flip = _bool(d.get("y_flip"), False)
        cfg.flip_x = _bool(d.get("flip_x"), False)
        mode = str(d.get("invert_mode") or "mirror")
        cfg.invert_mode = mode if mode in ("mirror", "direction") else "mirror"
        rot = _int(d.get("rotate"), 0, -90, 90)
        cfg.rotate = rot if rot in (-90, 0, 90) else 0
        scope = str(d.get("transform_scope") or "all")
        cfg.transform_scope = scope if scope in ("all", "odd", "even", "custom") else "all"
        cfg.transform_pages = str(d.get("transform_pages") or "")[:200]
        cfg.origin_x = _num(d.get("origin_x"), 0, -500, 500)
        cfg.origin_y = _num(d.get("origin_y"), 0, -500, 500)
        cfg.origin_g92 = _bool(d.get("origin_g92"), False)
        command = str(d.get("axis_command") or "").replace("\r", " ").replace("\n", " ")
        cfg.axis_command = command.strip()[:200]
        cfg.return_home = _bool(d.get("return_home"), True)
        cfg.optimize = _bool(d.get("optimize"), True)
        cfg.bridge = _num(d.get("bridge"), 0.45, 0, 2)
        cfg.line_width = _num(d.get("line_width"), 0.35, 0.05, 3)
        cfg.simplify_mm = _num(d.get("simplify_mm"), 0.06, 0, 0.6)
        cfg.skip_title = _bool(d.get("skip_title"), False)
        marker = str(d.get("title_marker") or r"^\s*1\.\s")[:200]
        cfg.title_marker = marker
        cfg.indent_numbered = _bool(d.get("indent_numbered"), False)
        cfg.include_tables = _bool(d.get("include_tables"), True)
        return cfg


# ------------------------------------------------------------------ transforms


@dataclass(frozen=True)
class PageTransform:
    """Per-page orientation mapping.

    Axis inversion is a plotter-coordinate compensation: it is applied to
    G-code only, while the SVG/PDF keeps the page upright on paper.  Rotation
    changes the actual sheet orientation (and therefore SVG, PDF and G-code).
    Order: rotate clockwise/counter-clockwise, then invert the plotter axes.
    """

    page_w: float
    page_h: float
    rotate: int = 0
    flip_x: bool = False
    flip_y: bool = False
    invert_mode: str = "mirror"
    in_scope: bool = True

    @property
    def effective_rotate(self):
        return self.rotate if self.in_scope else 0

    @property
    def active(self):
        return bool(self.in_scope and (self.effective_rotate or self.flip_x or self.flip_y))

    @property
    def rotated(self):
        return self.effective_rotate in (90, -90)

    @property
    def canvas_w(self):
        return self.page_h if self.rotated else self.page_w

    @property
    def canvas_h(self):
        return self.page_w if self.rotated else self.page_h

    def art_point(self, x, y):
        """Rotation only - the visible sheet / PDF."""
        r = self.effective_rotate
        if r == 90:
            return (self.page_h - y, x)
        if r == -90:
            return (y, self.page_w - x)
        return (x, y)

    def plot_point(self, x, y):
        """Rotation, then plotter-axis compensation - the G-code coordinates.

        The inversion compensates the *machine* axes, so it must be applied
        to the already rotated sheet (canvas_w x canvas_h).  Doing it before
        the rotation swapped the axes and, in direction mode, produced large
        positive coordinates (297 + y) far outside the plotter field.
        """
        x, y = self.art_point(x, y)
        if self.in_scope:
            if self.flip_x:
                x = -x if self.invert_mode == "direction" else self.canvas_w - x
            if self.flip_y:
                y = -y if self.invert_mode == "direction" else self.canvas_h - y
        return (x, y)

    def map_art(self, paths):
        return [[self.art_point(x, y) for x, y in p] for p in paths]

    def map_plot(self, paths):
        return [[self.plot_point(x, y) for x, y in p] for p in paths]

    @property
    def label(self):
        if not self.active:
            return "без преобразования"
        parts = []
        if self.flip_x:
            parts.append("X−" if self.invert_mode == "direction" else "X↔")
        if self.flip_y:
            parts.append("Y−" if self.invert_mode == "direction" else "Y↕")
        r = self.effective_rotate
        if r == 90:
            parts.append("90° ↻")
        elif r == -90:
            parts.append("−90° ↺")
        text = " · ".join(parts)
        if (self.flip_x or self.flip_y) and not r:
            text += " · G-code"
        return text

    @property
    def label_ascii(self):
        """ASCII-only header for controllers that dislike UTF-8 comments."""
        if not self.active:
            return "none"
        parts = []
        if self.flip_x:
            parts.append("x-neg" if self.invert_mode == "direction" else "x-mirror")
        if self.flip_y:
            parts.append("y-neg" if self.invert_mode == "direction" else "y-mirror")
        r = self.effective_rotate
        if r == 90:
            parts.append("rot90cw")
        elif r == -90:
            parts.append("rot-90ccw")
        return " ".join(parts)

    def as_dict(self):
        return {
            "in_scope": bool(self.in_scope),
            "active": bool(self.active),
            "rotate": self.effective_rotate,
            "flip_x": bool(self.flip_x and self.in_scope),
            "flip_y": bool(self.flip_y and self.in_scope),
            "invert_mode": self.invert_mode,
            "canvas_w": self.canvas_w,
            "canvas_h": self.canvas_h,
            "label": self.label,
        }


def parse_page_spec(spec: str, max_page: int | None = None):
    """Parse "1-3,5" into an ordered unique page list."""
    wanted = []
    for part in str(spec or "").split(","):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a > b:
                a, b = b, a
            wanted.extend(range(a, b + 1))
        elif part.isdigit():
            wanted.append(int(part))
    out, seen = [], set()
    for p in wanted:
        if p in seen or p < 1:
            continue
        if max_page is not None and p > max_page:
            continue
        seen.add(p)
        out.append(p)
    return out


def page_transform(cfg: Config, page_no: int) -> PageTransform:
    scope = cfg.transform_scope
    if scope == "odd":
        in_scope = page_no % 2 == 1
    elif scope == "even":
        in_scope = page_no % 2 == 0
    elif scope == "custom":
        in_scope = page_no in set(parse_page_spec(cfg.transform_pages))
    else:
        in_scope = True
    return PageTransform(
        page_w=cfg.page_w,
        page_h=cfg.page_h,
        rotate=cfg.rotate,
        flip_x=cfg.flip_x and not cfg.axis_command,
        flip_y=cfg.y_flip and not cfg.axis_command,
        invert_mode=cfg.invert_mode,
        in_scope=in_scope,
    )


# ----------------------------------------------------------------------- font


TOKEN_RE = re.compile(
    r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
)


def _cubic(p0, p1, p2, p3, steps=10):
    out = []
    for j in range(1, steps + 1):
        t = j / steps
        mt = 1.0 - t
        out.append((
            mt ** 3 * p0[0] + 3 * mt ** 2 * t * p1[0] + 3 * mt * t ** 2 * p2[0] + t ** 3 * p3[0],
            mt ** 3 * p0[1] + 3 * mt ** 2 * t * p1[1] + 3 * mt * t ** 2 * p2[1] + t ** 3 * p3[1],
        ))
    return out


def _quad(p0, p1, p2, steps=8):
    out = []
    for j in range(1, steps + 1):
        t = j / steps
        mt = 1.0 - t
        out.append((
            mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
            mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1],
        ))
    return out


def parse_svg_path(d: str):
    """Parse an SVG path into (strokes, dots).

    Supports M/L/H/V/C/S/Q/T/A/Z, absolute and relative.  Curves are flattened
    because a plotter can only draw polylines.  Arc segments degrade to a line
    to their end point - single-line fonts almost never use them.
    """
    tokens = TOKEN_RE.findall(d or "")
    strokes: list[list[tuple[float, float]]] = []
    dots: list[tuple[float, float]] = []
    stroke: list[tuple[float, float]] = []
    cur = (0.0, 0.0)
    start = (0.0, 0.0)
    cmd = None
    last_cmd = None
    last_ctrl = None
    i = 0
    n = len(tokens)

    def flush():
        nonlocal stroke
        if len(stroke) > 1:
            strokes.append(stroke[:])
        elif len(stroke) == 1:
            dots.append(stroke[0])
        stroke = []

    def nums(count):
        nonlocal i
        if i + count > n:
            return None
        chunk = tokens[i:i + count]
        if any(not re.match(r"^[-+]?(?:\d|\.)", t) for t in chunk):
            return None
        i += count
        return [float(t) for t in chunk]

    while i < n:
        t = tokens[i]
        if t and t[0].isalpha():
            if t in "Zz":
                if stroke:
                    # Z closes the current subpath to its M point.  The old
                    # check compared start with stroke[0] (always equal), so a
                    # path that relied on Z was left open by one segment.
                    if start != stroke[-1]:
                        stroke.append(start)
                    flush()
                cur = start
                cmd = "Z"
                last_cmd = "Z"
                i += 1
                continue
            if t in "Mm":
                # A new subpath starts here.  Do not flush just because the
                # command letter changes: M followed by L belongs to the same
                # stroke, and flushing there used to create a ghost dot at the
                # beginning of every glyph.
                if stroke:
                    flush()
                cmd = t
                i += 1
                vals = nums(2)
                if vals is None:
                    break
                x, y = vals
                if cmd == "m":
                    x += cur[0]
                    y += cur[1]
                cur = (x, y)
                start = cur
                stroke = [cur]
                cmd = "l" if cmd == "m" else "L"
                last_cmd = "M"
                continue
            cmd = t
            i += 1
            continue

        if cmd is None:
            i += 1
            continue
        rel = cmd.islower()
        up = cmd.upper()

        if up == "L":
            vals = nums(2)
            if vals is None:
                break
            x, y = vals
            if rel:
                x += cur[0]
                y += cur[1]
            if not stroke:
                stroke = [cur]
            cur = (x, y)
            stroke.append(cur)
            last_cmd = "L"
        elif up == "H":
            vals = nums(1)
            if vals is None:
                break
            x = vals[0] + (cur[0] if rel else 0)
            if not stroke:
                stroke = [cur]
            cur = (x, cur[1])
            stroke.append(cur)
            last_cmd = "L"
        elif up == "V":
            vals = nums(1)
            if vals is None:
                break
            y = vals[0] + (cur[1] if rel else 0)
            if not stroke:
                stroke = [cur]
            cur = (cur[0], y)
            stroke.append(cur)
            last_cmd = "L"
        elif up == "C":
            vals = nums(6)
            if vals is None:
                break
            c1 = (vals[0] + (cur[0] if rel else 0), vals[1] + (cur[1] if rel else 0))
            c2 = (vals[2] + (cur[0] if rel else 0), vals[3] + (cur[1] if rel else 0))
            end = (vals[4] + (cur[0] if rel else 0), vals[5] + (cur[1] if rel else 0))
            if not stroke:
                stroke = [cur]
            stroke.extend(_cubic(cur, c1, c2, end))
            last_ctrl = c2
            cur = end
            last_cmd = "C"
        elif up == "S":
            vals = nums(4)
            if vals is None:
                break
            if last_cmd == "C" and last_ctrl is not None:
                c1 = (2 * cur[0] - last_ctrl[0], 2 * cur[1] - last_ctrl[1])
            else:
                c1 = cur
            c2 = (vals[0] + (cur[0] if rel else 0), vals[1] + (cur[1] if rel else 0))
            end = (vals[2] + (cur[0] if rel else 0), vals[3] + (cur[1] if rel else 0))
            if not stroke:
                stroke = [cur]
            stroke.extend(_cubic(cur, c1, c2, end))
            last_ctrl = c2
            cur = end
            last_cmd = "C"
        elif up == "Q":
            vals = nums(4)
            if vals is None:
                break
            c1 = (vals[0] + (cur[0] if rel else 0), vals[1] + (cur[1] if rel else 0))
            end = (vals[2] + (cur[0] if rel else 0), vals[3] + (cur[1] if rel else 0))
            if not stroke:
                stroke = [cur]
            stroke.extend(_quad(cur, c1, end))
            last_ctrl = c1
            cur = end
            last_cmd = "Q"
        elif up == "T":
            vals = nums(2)
            if vals is None:
                break
            if last_cmd == "Q" and last_ctrl is not None:
                c1 = (2 * cur[0] - last_ctrl[0], 2 * cur[1] - last_ctrl[1])
            else:
                c1 = cur
            end = (vals[0] + (cur[0] if rel else 0), vals[1] + (cur[1] if rel else 0))
            if not stroke:
                stroke = [cur]
            stroke.extend(_quad(cur, c1, end))
            last_ctrl = c1
            cur = end
            last_cmd = "Q"
        elif up == "A":
            vals = nums(7)
            if vals is None:
                break
            end = (vals[5] + (cur[0] if rel else 0), vals[6] + (cur[1] if rel else 0))
            if not stroke:
                stroke = [cur]
            stroke.append(end)
            cur = end
            last_cmd = "L"
        else:
            i += 1

    flush()
    return strokes, dots


class Glyph:
    __slots__ = ("ch", "strokes", "dots", "adv", "bbox", "entry", "exit")

    def __init__(self, ch, strokes, dots, adv):
        self.ch = ch
        self.strokes = strokes
        self.dots = dots
        self.adv = adv
        pts = [p for s in strokes for p in s] + dots
        self.bbox = None
        if pts:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            self.bbox = (min(xs), min(ys), max(xs), max(ys))
        self.entry = None
        self.exit = None


class Font:
    def __init__(self, path: str, tighten: bool = True, fallback: str | None = None):
        self.path = path
        self.smart_spacing = tighten
        try:
            parser = etree.XMLParser(resolve_entities=False, no_network=True)
            root = etree.parse(path, parser=parser).getroot()
        except Exception as exc:  # noqa: BLE001
            raise EngineError(f"Не удалось прочитать SVG-шрифт: {exc}") from exc
        font = root.find(".//s:font", NS)
        if font is None:
            raise EngineError("В файле нет элемента <font> - это не SVG-шрифт.")
        face = font.find("s:font-face", NS)
        self.family = (face.get("font-family") if face is not None else None) or "Handwriting"
        self.upem = float(face.get("units-per-em") or 1000) if face is not None else 1000.0
        self.face_x_height = 0.0
        if face is not None and face.get("x-height"):
            try:
                self.face_x_height = float(face.get("x-height"))
            except ValueError:
                pass
        self.glyphs: dict[str, Glyph] = {}
        self.default_adv = float(font.get("horiz-adv-x") or 500)
        for el in font:
            if etree.QName(el).localname != "glyph":
                continue
            u = el.get("unicode")
            if not u or len(u) != 1:
                continue
            adv = float(el.get("horiz-adv-x") or self.default_adv)
            strokes, dots = parse_svg_path(el.get("d") or "")
            if not strokes and not dots:
                continue
            self.glyphs[u] = Glyph(u, strokes, dots, adv)
        if not self.glyphs:
            raise EngineError("SVG-шрифт не содержит глифов с атрибутом unicode.")

        # A fallback font can be supplied explicitly by a caller. There is no
        # implicit fallback: HersheySans must stay Latin-only in the release.
        if fallback and os.path.abspath(fallback) != os.path.abspath(path) and os.path.isfile(fallback):
            try:
                extra = Font(fallback, tighten=False, fallback="")
                for ch, glyph in extra.glyphs.items():
                    if ch not in self.glyphs:
                        self.glyphs[ch] = glyph
            except Exception:
                pass

        self._x_units = self._measure_x_height()
        self.max_top = max((g.bbox[3] for g in self.glyphs.values() if g.bbox), default=self.upem * 0.7)
        self.max_bottom = min((g.bbox[1] for g in self.glyphs.values() if g.bbox), default=-self.upem * 0.2)
        self._set_anchors()
        if tighten:
            self._tighten()
        self.variants: dict[str, list[list[list[tuple[float, float]]]]] = {}
        # Dots of each variant (parallel to self.variants); an empty list
        # means "use the base glyph dots" for variant files without dots.
        self.variant_dots: dict[str, list[list[tuple[float, float]]]] = {}
        self.variant_anchors: dict[str, list[tuple[tuple[float, float] | None, tuple[float, float] | None]]] = {}
        self._load_variants()
        self.pair_band: dict[str, tuple[float, float]] = {}
        if tighten:
            self._init_pair_band()

    def _init_pair_band(self):
        """Measure the inked width of each lowercase glyph near the baseline.

        Tall ascenders and deep descenders are deliberately ignored here: in
        connected handwriting they may lean over/under the neighbouring letter.
        Pair spacing uses these body extents, while glyph drawing still uses the
        complete outlines.
        """
        xh = self._x_units
        for ch, g in self.glyphs.items():
            if ch not in LOWER or not g.strokes:
                continue
            pts = self._resample_strokes(g.strokes, 6.0)
            band = [p for p in pts if 0.0 <= p[1] <= xh]
            if band:
                self.pair_band[ch] = (
                    min(p[0] for p in band),
                    max(p[0] for p in band),
                )

    def _pair_spacing_delta(self, ch: str, next_ch: str | None) -> float:
        """Return a negative advance adjustment (in font units) for ``ch``.

        The old smart spacing only considered the previous glyph's advance.
        With scanned fonts that left a big gap before glyphs with a large left
        bearing (for example Cyrillic "д"), and a large visual gap after tall
        ascenders/loops (for example "б").  Anchoring the pair to the inked body
        fixes both without disturbing tightly spaced pairs: the correction is
        only applied when it makes the pair closer.
        """
        if not self.smart_spacing or not next_ch:
            return 0.0
        if ch not in LOWER or next_ch not in LOWER:
            return 0.0
        a = self.pair_band.get(ch)
        b = self.pair_band.get(next_ch)
        if not a or not b:
            return 0.0
        gap = 30.0
        wanted = a[1] + gap - b[0]
        current = self.glyphs[ch].adv
        return min(0.0, wanted - current)

    def _tighten(self):
        for c, g in self.glyphs.items():
            if c in LOWER and g.bbox:
                # Use the actual right edge, not only the ink width: scanned
                # glyphs can have a large positive left bearing (for example
                # Cyrillic "д"), and the width-only formula would then place
                # the next letter on top of this glyph's ink.  Keep the old
                # width-based target for glyphs with negative left overhang.
                target = max(g.bbox[2] + 30.0,
                             (g.bbox[2] - g.bbox[0]) + 30.0)
                if c == "р" and g.exit is not None:
                    # Keep clean clearance after the right exit tail of 'р' so
                    # neither its tail nor its outgoing join overlaps the next glyph.
                    target = max(target, g.exit[0] + 45.0)
                g.adv = min(g.adv, target)
            elif c.isupper() and c.isalpha() and g.bbox:
                # Scanned capitals often carry a very wide right side bearing.
                # Keep the visible ink gap the same as between lowercase
                # letters: this closes the chasm in "Русское".
                g.adv = min(g.adv, g.bbox[2] - 20.0)
            elif c in (" ", "\u00a0"):
                g.adv = 250.0

    def _measure_x_height(self):
        for chars in (XHEIGHT_CHARS, XHEIGHT_CHARS_LATIN):
            tops = sorted(g.bbox[3] for g in (self.glyphs.get(c) for c in chars)
                          if g and g.bbox and g.bbox[3] > 0)
            if tops:
                return tops[len(tops) // 2]
        return self.face_x_height or self.upem * 0.3

    @property
    def x_height_units(self):
        return self._x_units

    @staticmethod
    def _resample_strokes(strokes, step: float = 12.0):
        pts: list[tuple[float, float]] = []
        for st in strokes:
            if not st:
                continue
            pts.append(st[0])
            for a, b in zip(st, st[1:]):
                d = math.hypot(b[0] - a[0], b[1] - a[1])
                n = max(1, int(math.ceil(d / step)))
                for k in range(1, n + 1):
                    t = k / n
                    pts.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
        return pts

    @classmethod
    def _compute_anchors(cls, ch: str, strokes, xh: float):
        if not strokes:
            return None, None
        if ch == "р":
            # Cursive 'р' connects from the bottom of the previous letter up-right
            # into the upper-left top of its stem, and exits from its right tail.
            pts = cls._resample_strokes(strokes, 12.0)
            if not pts:
                return None, None
            top_y = max(p[1] for p in pts)
            upper = [p for p in pts if p[1] >= 0.72 * top_y]
            entry = min(upper or pts, key=lambda p: p[0] - 0.85 * p[1])
            tail_band = [p for p in pts if -0.05 * xh <= p[1] <= 0.44 * xh]
            exit_pt = max(tail_band or pts, key=lambda p: p[0])
            return entry, exit_pt

        pts = [p for s in strokes for p in s]
        if not pts:
            return None, None
        xs = [p[0] for p in pts]
        x0, x1 = min(xs), max(xs)
        w = max(x1 - x0, 1e-6)

        def pick(left):
            for source in (pts, None):
                cur_pts = source if source is not None else cls._resample_strokes(strokes, 12.0)
                anchor = None
                for frac in (0.55, 0.90):
                    band = [p for p in cur_pts if -0.12 * xh <= p[1] <= frac * xh]
                    if not band:
                        continue
                    anchor = min(band, key=lambda p: p[0]) if left else max(band, key=lambda p: p[0])
                    cov = (x1 - anchor[0]) / w if left else (anchor[0] - x0) / w
                    if cov >= 0.55:
                        return anchor
                if anchor is not None:
                    return anchor
            return None

        entry = pick(True)
        exit_pt = pick(False)
        if ch == "Р" and pts:
            # Capital Cyrillic Er must leave from the bottom of its leg, not
            # from the upper loop/bowl.  Use the lowest point of the glyph.
            exit_pt = min(pts, key=lambda p: (p[1], p[0]))
        return entry, exit_pt

    def _set_anchors(self):
        xh = self._x_units
        for ch, g in self.glyphs.items():
            if not g.strokes:
                continue
            g.entry, g.exit = self._compute_anchors(ch, g.strokes, xh)

    def _load_variants(self):
        vp = os.path.splitext(self.path)[0] + ".variants.json"
        if not os.path.exists(vp):
            return
        try:
            import json
            xh = self._x_units
            with open(vp, encoding="utf-8") as f:
                data = json.load(f)
            for ch, info in (data.get("chars") or {}).items():
                paths = []
                dots_list = []
                anchors_list = []
                for d in info.get("paths", []):
                    strokes, dots = parse_svg_path(d)
                    if strokes or dots:
                        paths.append(strokes)
                        dots_list.append(dots)
                        anchors_list.append(self._compute_anchors(ch, strokes, xh))
                if paths and ch in self.glyphs:
                    self.variants[ch] = paths
                    self.variant_dots[ch] = dots_list
                    self.variant_anchors[ch] = anchors_list
        except Exception:
            self.variants = {}
            self.variant_dots = {}
            self.variant_anchors = {}

    @property
    def has_cyrillic(self):
        return any("А" <= c <= "я" or c in ("ё", "Ё") for c in self.glyphs)

    @property
    def has_latin(self):
        return any("A" <= c <= "Z" or "a" <= c <= "z" for c in self.glyphs)

    def stats(self):
        return {
            "family": self.family,
            "glyphs": len(self.glyphs),
            "x_height_units": round(self.x_height_units, 1),
            "has_cyrillic": self.has_cyrillic,
            "has_latin": self.has_latin,
            "variants": len(self.variants),
        }

    def canonicalize(self, text: str) -> tuple[str, list[str], dict[str, str]]:
        """Normalise whitespace and substitute characters absent from the font.

        Returns (text, missing_chars, replacements).  Missing characters keep
        their advance during layout, so the line does not collapse around them;
        the UI shows them as a warning.
        """
        replacements: dict[str, str] = {}
        text = (text.replace("\u00a0", " ").replace("\u2009", " ")
                .replace("\u202f", " ").replace("\t", " ")
                .replace("\r", " ").replace("\n", " "))
        # A soft hyphen inside a word is a real hyphen in many PDFs; at a line
        # break it is just a hyphenation mark and must disappear.
        text = re.sub("\u00ad(?=[0-9A-Za-zА-Яа-яЁё])", "-", text)
        text = text.replace("\u00ad", "")
        # Replace "N°" / "Nº" cleanly when the degree/ordinal glyph is missing.
        for deg in ("\u00b0", "\u00ba"):
            if ("N" + deg) in text and deg not in self.glyphs:
                for repl in ("No", "Nо", "N"):
                    if all(c in self.glyphs for c in repl):
                        text = text.replace("N" + deg, repl)
                        replacements["N" + deg] = repl
                        break
        rules = [
            ("\u2212", "-"), ("\u2011", "-"), ("\u2010", "-"),
            ("\u2012", "-"), ("\u2013", "-"), ("\u2014", "-"),
            ("\u2026", "..."), ("\u00d7", "x"), ("\u00ab", '"'), ("\u00bb", '"'),
            ("\u2018", "'"), ("\u2019", "'"), ("\u201c", '"'), ("\u201d", '"'),
            ("\u201e", '"'), ("\u2116", "No"), ("\u2116", "Nо"), ("\u2116", "N"),
        ]
        for src, dst in rules:
            if src in text and src not in self.glyphs:
                if all(c in self.glyphs or c.isspace() for c in dst):
                    text = text.replace(src, dst)
                    replacements[src] = dst
        if "ё" in text and "ё" not in self.glyphs and "е" in self.glyphs:
            text = text.replace("ё", "е")
            replacements["ё"] = "е"
        if "Ё" in text and "Ё" not in self.glyphs and "Е" in self.glyphs:
            text = text.replace("Ё", "Е")
            replacements["Ё"] = "Е"
        # Collapse runs of spaces (e.g. tabs after "1.", "2.") inside the line
        # into a single word space while preserving any intentional leading spaces.
        text = re.sub(r"(?<=\S)[ ]{2,}", " ", text)
        missing = sorted({c for c in text if not c.isspace() and c not in self.glyphs})
        return text, missing, replacements

    def advance(self, ch: str, s: float, size: float = 1.0, cfg: Config | None = None,
                next_ch: str | None = None) -> float:
        g = self.glyphs.get(ch)
        if ch == " ":
            base = g.adv if g else 250.0
            out = base * s * size
            if cfg is not None:
                out += cfg.word_spacing
            return out
        base = g.adv if g else self.default_adv
        out = base * s * size
        if cfg is not None:
            out *= 1.0 + cfg.char_spacing / 100.0
        delta = self._pair_spacing_delta(ch, next_ch)
        if delta:
            out += delta * s * size
        return out

    def measure(self, text: str, s: float, size: float = 1.0, cfg: Config | None = None) -> float:
        out = 0.0
        for i, ch in enumerate(text):
            nxt = text[i + 1] if i + 1 < len(text) else None
            out += self.advance(ch, s, size, cfg, next_ch=nxt)
        return out

    def _map(self, p, x, baseline, gs, cfg: Config | None):
        px, py = p
        sheer = math.tan(math.radians(cfg.slant)) if cfg and cfg.slant else 0.0
        return (x + px * gs + py * gs * sheer, baseline - py * gs)

    def _variation_params(self, ch: str, variant: int | None, variation: int | None):
        """Deterministic per-occurrence deformation, not just an italic slant.

        Each occurrence gets a different mix of width/height, small rotation,
        shear and a low-frequency bend of vertical and horizontal strokes.
        The parameters depend on the occurrence and the selected font variant,
        so preview and final generation are reproducible.
        """
        if variation is None:
            return None
        g = self.glyphs.get(ch)
        if g is None or not g.bbox:
            return None
        x0, y0, x1, y1 = g.bbox
        w = max(x1 - x0, 1e-6)
        h = max(y1 - y0, 1e-6)
        cx = (x0 + x1) * 0.5
        cy = (y0 + y1) * 0.5
        xh = max(self._x_units, 1e-6)
        idx = 0 if variant is None else int(variant)
        seed = (
            ((int(variation) + 1) * 0x9E3779B1)
            ^ ((ord(ch) & 0xFFFF) * 0x85EBCA77)
            ^ ((idx + 1) * 0xC2B2AE3D)
        ) & 0xFFFFFFFF
        rng = random.Random(seed)
        sx = 1.0 + rng.uniform(-0.045, 0.045)
        sy = 1.0 + rng.uniform(-0.060, 0.060)
        shear = rng.uniform(-0.025, 0.025)
        angle = math.radians(rng.uniform(-1.6, 1.6))
        asc_extra = rng.uniform(-0.090, 0.120)
        desc_extra = rng.uniform(-0.100, 0.090)
        amp_x = rng.uniform(0.025, 0.050) * xh * (-1.0 if rng.random() < 0.5 else 1.0)
        amp_y = rng.uniform(0.050, 0.090) * xh * (-1.0 if rng.random() < 0.5 else 1.0)
        phase_x = rng.uniform(0.0, math.tau)
        phase_y = rng.uniform(0.0, math.tau)
        return (
            cx, cy, w, h, sx, sy, shear, math.cos(angle), math.sin(angle),
            amp_x, phase_x, amp_y, phase_y, asc_extra, desc_extra, xh,
        )

    @staticmethod
    def _apply_variation(p, params):
        if params is None:
            return p
        (cx, cy, w, h, sx, sy, shear, ca, sa,
         amp_x, phase_x, amp_y, phase_y, asc_extra, desc_extra, xh) = params
        px, py = p
        u = (px - cx) / max(w * 0.5, 1e-6)
        t = (py - (cy - h * 0.5)) / max(h, 1e-6)
        # Bend vertical strokes as a function of height and horizontal strokes as
        # a function of width.  This is the part that changes the letterform
        # itself; the affine part only adds a small width/height/tilt change.
        qx = px + amp_x * math.sin(math.pi * t + phase_x)
        qy = py + amp_y * math.sin(math.pi * u + phase_y)
        # Make ascenders/descenders vary independently from the body.  This
        # changes letter proportions (and is not an italic angle).
        if qy > xh:
            qy += (qy - xh) * asc_extra
        elif qy < 0.0:
            qy *= 1.0 + desc_extra
        x = (qx - cx) * sx
        y = (qy - cy) * sy
        x += y * shear
        return (cx + x * ca - y * sa, cy + x * sa + y * ca)

    def place(self, ch: str, x: float, baseline: float, gs: float,
              variant: int | None = None, cfg: Config | None = None,
              variation: int | None = None):
        g = self.glyphs.get(ch)
        if g is None:
            return []
        strokes = g.strokes
        dots = g.dots
        vs = self.variants.get(ch)
        if vs and variant is not None:
            idx = variant % len(vs)
            strokes = vs[idx]
            vdots = self.variant_dots.get(ch) or []
            if idx < len(vdots) and vdots[idx]:
                dots = vdots[idx]
        params = self._variation_params(ch, variant, variation)
        out = []
        for stroke in strokes:
            if len(stroke) < 2:
                continue
            out.append([self._map(self._apply_variation(p, params),
                                  x, baseline, gs, cfg) for p in stroke])
        for dot in dots:
            cx, cy = self._map(self._apply_variation(dot, params),
                               x, baseline, gs, cfg)
            loop = []
            turns = 2.6
            steps = 18
            for i in range(steps + 1):
                a = turns * 2 * math.pi * i / steps
                r = DOT_RADIUS_MM * (0.15 + 0.85 * i / steps)
                loop.append((cx + r * math.cos(a), cy + r * math.sin(a)))
            out.append(loop)
        return out

    def anchor_mm(self, ch: str, x: float, baseline: float, gs: float,
                  left: bool, cfg: Config | None = None,
                  variant: int | None = None, variation: int | None = None):
        g = self.glyphs.get(ch)
        if g is None:
            return None
        a = g.entry if left else g.exit
        if variant is not None:
            va = self.variant_anchors.get(ch)
            if va:
                pair = va[variant % len(va)]
                cand = pair[0] if left else pair[1]
                if cand is not None:
                    a = cand
        if a is None:
            return None
        a = self._apply_variation(a, self._variation_params(ch, variant, variation))
        return self._map(a, x, baseline, gs, cfg)


# ------------------------------------------------------------------ documents


@dataclass
class Block:
    kind: str = "p"          # p, h, li
    text: str = ""
    bold: bool = False
    size: float = 1.0
    bullet: str = ""
    align: str | None = None
    level: int = 0           # 1 = heading, 2+ = subheading


def _paragraph_block(p) -> Block | None:
    text = (p.text or "").replace("\u00a0", " ").strip()
    if not text:
        return None
    style = (getattr(p.style, "name", "") or "").lower()
    bold = any(bool(r.bold) for r in p.runs if (r.text or "").strip())
    align = None
    try:
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        if p.alignment == WD_ALIGN_PARAGRAPH.CENTER:
            align = "center"
        elif p.alignment == WD_ALIGN_PARAGRAPH.RIGHT:
            align = "right"
    except Exception:
        pass
    if style.startswith("title"):
        return Block("h", text, bold=True, size=1.28, align=align or "center", level=1)
    if style.startswith("heading"):
        m = re.search(r"(\d+)", style)
        lvl = int(m.group(1)) if m else 1
        size = {1: 1.20, 2: 1.12, 3: 1.07}.get(lvl, 1.05)
        return Block("h", text, bold=True, size=size, align=align, level=lvl)
    if "list number" in style:
        return Block("li", text, bold=bold, size=1.0, bullet="1.", align=align)
    if "list" in style:
        return Block("li", text, bold=bold, size=1.0, bullet="—", align=align)
    if style in ("quote", "intense quote"):
        return Block("p", text, bold=bold, size=1.0, align=align)
    return Block("p", text, bold=bold, size=1.0, align=align)


def _iter_docx_items(doc):
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    body = doc.element.body
    for child in body.iterchildren():
        tag = etree.QName(child).localname
        if tag == "p":
            yield Paragraph(child, doc)
        elif tag == "tbl":
            yield Table(child, doc)


def read_docx(path: str, include_tables: bool = True) -> list[Block]:
    try:
        import docx
    except ImportError as exc:
        raise EngineError("Для DOCX нужен пакет python-docx.") from exc
    try:
        doc = docx.Document(path)
    except Exception as exc:  # noqa: BLE001
        raise EngineError(f"Не удалось открыть DOCX: {exc}") from exc
    blocks: list[Block] = []
    list_no = 0
    prev_kind = None
    for item in _iter_docx_items(doc):
        if item.__class__.__name__ == "Table":
            if not include_tables:
                continue
            # A one-column table is often a callout box with several real
            # paragraphs (e.g. the lecture questions).  Keep those paragraphs
            # as separate lines instead of joining the whole cell into one.
            if len(item.columns) == 1:
                for row in item.rows:
                    for cell in row.cells:
                        for para in cell.paragraphs:
                            b = _paragraph_block(para)
                            if b is not None:
                                blocks.append(b)
            else:
                for row in item.rows:
                    cells = []
                    for cell in row.cells:
                        t = " ".join((p.text or "").strip() for p in cell.paragraphs).strip()
                        if t:
                            cells.append(t)
                    if cells:
                        blocks.append(Block("p", " — ".join(cells), size=0.98))
            prev_kind = "table"
            continue
        b = _paragraph_block(item)
        if b is None:
            continue
        if b.kind == "li" and b.bullet == "1.":
            if prev_kind != "li":
                list_no = 0
            list_no += 1
            b = Block(b.kind, b.text, b.bold, b.size, f"{list_no}.", b.align)
        if b.kind != "li":
            list_no = 0
        blocks.append(b)
        prev_kind = b.kind
    return blocks


def read_pdf(path: str) -> list[Block]:
    try:
        import pymupdf
    except ImportError as exc:
        raise EngineError("Для PDF нужен PyMuPDF.") from exc
    try:
        doc = pymupdf.open(path)
    except Exception as exc:  # noqa: BLE001
        raise EngineError(f"Не удалось открыть PDF: {exc}") from exc
    raw = []
    for page in doc:
        data = page.get_text("dict")
        pw = float(page.rect.width or 1)
        for b in data.get("blocks", []):
            if b.get("type") != 0:
                continue
            lines, sizes, bold = [], [], False
            for line in b.get("lines", []):
                txt = "".join(span.get("text", "") for span in line.get("spans", []))
                if not txt.strip():
                    continue
                lines.append(txt.strip())
                for span in line.get("spans", []):
                    sizes.append(float(span.get("size") or 0))
                    if span.get("flags", 0) & 16:
                        bold = True
            if not lines:
                continue
            text = " ".join(lines)
            text = re.sub("\u00ad(?=[0-9A-Za-zА-Яа-яЁё])", "-", text)
            text = text.replace("\u00ad", "")
            # Join a hyphenated word broken across PDF lines, but keep real
            # compounds such as "G-code" (uppercase before the dash).
            text = re.sub(r"(?<=[а-яёa-z])-\s+(?=[а-яёa-z])", "", text)
            text = re.sub(r"\s+", " ", text).strip()
            if not text:
                continue
            x0, _y0, x1, _y1 = b.get("bbox", (0, 0, 0, 0))
            med = sorted(sizes)[len(sizes) // 2] if sizes else 10.0
            align = None
            if x1 - x0 < pw * 0.72 and abs((x0 + x1) / 2 - pw / 2) < pw * 0.08:
                align = "center"
            raw.append({"text": text, "size": med, "bold": bold, "align": align})
    doc.close()
    if not raw:
        raise NoTextError(
            "В PDF нет текстового слоя - похоже, это скан или фотография. "
            "Распознайте текст (OCR) и сохраните PDF с текстом."
        )
    med_all = sorted(r["size"] for r in raw)[len(raw) // 2]
    blocks = []
    for r in raw:
        ratio = r["size"] / med_all if med_all else 1.0
        if ratio >= 1.55:
            blocks.append(Block("h", r["text"], True, 1.20, align=r["align"] or "center", level=1))
        elif ratio >= 1.22:
            blocks.append(Block("h", r["text"], True, 1.10, align=r["align"], level=2))
        else:
            blocks.append(Block("p", r["text"], r["bold"], 1.0, align=r["align"]))
    return blocks


def read_text(path: str) -> list[Block]:
    try:
        with open(path, "rb") as f:
            raw_bytes = f.read()
    except OSError as exc:
        raise EngineError(f"Не удалось прочитать текст: {exc}") from exc
    try:
        content = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = raw_bytes.decode("cp1251", errors="replace")
    blocks: list[Block] = []
    for raw_line in content.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw_line.replace("\u00a0", " ").strip()
        if not line:
            continue
        m_head = re.match(r"^(#{1,3})\s+(.+)$", line)
        if m_head:
            lvl = len(m_head.group(1))
            size = {1: 1.20, 2: 1.12, 3: 1.07}.get(lvl, 1.05)
            blocks.append(Block("h", m_head.group(2).strip(), bold=True, size=size, level=lvl))
            continue
        m_li = re.match(r"^[-•—]\s+(.+)$", line)
        if m_li:
            blocks.append(Block("li", m_li.group(1).strip(), bullet="—"))
            continue
        blocks.append(Block("p", line))
    if not blocks:
        raise NoTextError("Введите текст.")
    return blocks


def _strip_md_inline(text: str) -> tuple[str, bool]:
    s = text.strip()
    whole_bold = False
    m_bold = re.fullmatch(r"(\*\*|__)(.+?)\1", s)
    if m_bold:
        whole_bold = True
        s = m_bold.group(2).strip()
    # Images ![alt](url) -> alt, links [label](url) -> label
    s = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    # Inline code, emphasis, strikethrough
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"(\*\*|__|~~)(.+?)\1", r"\2", s)
    s = re.sub(r"(?<!\w)(\*|_)(.+?)\1(?!\w)", r"\2", s)
    # Simple inline HTML tags
    s = re.sub(r"</?[a-zA-Z][^>]*>", "", s)
    # Unescape backslash-escaped punctuation
    s = re.sub(r"\\([\\`*_{}\[\]()#+\-.!|>~])", r"\1", s)
    return s.strip(), whole_bold


def read_markdown(path: str, include_tables: bool = True) -> list[Block]:
    try:
        with open(path, "rb") as f:
            raw_bytes = f.read()
    except OSError as exc:
        raise EngineError(f"Не удалось прочитать Markdown: {exc}") from exc
    try:
        content = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = raw_bytes.decode("cp1251", errors="replace")

    lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    # Strip optional YAML frontmatter at top of file
    if lines and lines[0].strip() == "---":
        for idx in range(1, len(lines)):
            if lines[idx].strip() in ("---", "..."):
                lines = lines[idx + 1:]
                break

    blocks: list[Block] = []
    in_code = False
    for raw_line in lines:
        stripped = raw_line.replace("\u00a0", " ").strip()
        if re.match(r"^(```|~~~)", stripped):
            in_code = not in_code
            continue
        if not stripped:
            continue
        if in_code:
            blocks.append(Block("p", stripped))
            continue
        # Horizontal rule
        if re.fullmatch(r"([-*_])\s*\1\s*\1[\s\-*_]*", stripped):
            continue
        # Table row
        if stripped.startswith("|") and stripped.endswith("|"):
            if not include_tables:
                continue
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) or not c for c in cells):
                continue
            cleaned = [_strip_md_inline(c)[0] for c in cells]
            cleaned = [c for c in cleaned if c]
            if cleaned:
                blocks.append(Block("p", " — ".join(cleaned), size=0.98))
            continue
        # Blockquote prefix
        stripped = re.sub(r"^(?:>\s*)+", "", stripped).strip()
        if not stripped:
            continue
        # Headings # .. ######
        m_head = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", stripped)
        if m_head:
            lvl = min(3, len(m_head.group(1)))
            size = {1: 1.20, 2: 1.12, 3: 1.07}.get(lvl, 1.05)
            txt, _ = _strip_md_inline(m_head.group(2))
            if txt:
                blocks.append(Block("h", txt, bold=True, size=size, level=lvl))
            continue
        # Unordered list
        m_ul = re.match(r"^[-*+•—]\s+(.+)$", stripped)
        if m_ul:
            txt, bold = _strip_md_inline(m_ul.group(1))
            if txt:
                blocks.append(Block("li", txt, bold=bold, bullet="—"))
            continue
        # Ordered list
        m_ol = re.match(r"^(\d+)[.)]\s+(.+)$", stripped)
        if m_ol:
            txt, bold = _strip_md_inline(m_ol.group(2))
            if txt:
                blocks.append(Block("li", txt, bold=bold, bullet=f"{m_ol.group(1)}."))
            continue
        txt, bold = _strip_md_inline(stripped)
        if txt:
            blocks.append(Block("p", txt, bold=bold))
    if not blocks:
        raise NoTextError("В Markdown-файле нет текста.")
    return blocks


def _odt_collect_bold_styles(root) -> set[str]:
    ns = {
        "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
        "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
    }
    bold_styles: set[str] = set()
    for st in root.findall(".//style:style", ns):
        name = st.get(f"{{{ns['style']}}}name")
        if not name:
            continue
        tprop = st.find("style:text-properties", ns)
        if tprop is not None:
            fw = (tprop.get(f"{{{ns['fo']}}}font-weight") or "").lower()
            if fw in ("bold", "700", "800", "900"):
                bold_styles.add(name)
    return bold_styles


def _odt_element_text(el, bold_styles: set[str]) -> tuple[str, bool]:
    text_ns = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
    parts: list[str] = []
    has_bold = (el.get(f"{{{text_ns}}}style-name") or "") in bold_styles

    def walk(node, inherited_bold: bool):
        nonlocal has_bold
        if node.text:
            parts.append(node.text)
            if inherited_bold and node.text.strip():
                has_bold = True
        for child in node:
            local = etree.QName(child).localname
            if local == "s":
                try:
                    cnt = max(1, int(child.get(f"{{{text_ns}}}c") or "1"))
                except ValueError:
                    cnt = 1
                parts.append(" " * min(cnt, 4))
            elif local in ("tab", "line-break"):
                parts.append(" ")
            elif local in ("note", "annotation"):
                pass
            else:
                child_bold = inherited_bold or ((child.get(f"{{{text_ns}}}style-name") or "") in bold_styles)
                walk(child, child_bold)
            if child.tail:
                parts.append(child.tail)
                if inherited_bold and child.tail.strip():
                    has_bold = True

    walk(el, has_bold)
    txt = re.sub(r"[ \t\r\n]+", " ", "".join(parts).replace("\u00a0", " ")).strip()
    return txt, has_bold


def read_odt(path: str, include_tables: bool = True) -> list[Block]:
    import zipfile
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "content.xml" not in zf.namelist():
                raise EngineError("В ODT-файле отсутствует content.xml.")
            xml_bytes = zf.read("content.xml")
    except EngineError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise EngineError(f"Не удалось открыть ODT: {exc}") from exc

    try:
        parser = etree.XMLParser(resolve_entities=False, no_network=True)
        root = etree.fromstring(xml_bytes, parser=parser)
    except Exception as exc:  # noqa: BLE001
        raise EngineError(f"Не удалось разобрать content.xml в ODT: {exc}") from exc

    office_ns = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
    text_ns = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
    body = root.find(f".//{{{office_ns}}}body/{{{office_ns}}}text")
    if body is None:
        raise NoTextError("В ODT-документе нет текста.")

    bold_styles = _odt_collect_bold_styles(root)
    blocks: list[Block] = []

    def handle_node(node, in_list: bool = False):
        local = etree.QName(node).localname
        if local == "h":
            txt, _ = _odt_element_text(node, bold_styles)
            if txt:
                try:
                    lvl = max(1, int(node.get(f"{{{text_ns}}}outline-level") or "1"))
                except ValueError:
                    lvl = 1
                size = {1: 1.20, 2: 1.12, 3: 1.07}.get(lvl, 1.05)
                blocks.append(Block("h", txt, bold=True, size=size, level=lvl))
        elif local == "p":
            txt, bold = _odt_element_text(node, bold_styles)
            if txt:
                if in_list:
                    blocks.append(Block("li", txt, bold=bold, bullet="—"))
                else:
                    blocks.append(Block("p", txt, bold=bold))
        elif local == "list":
            for item in node:
                if etree.QName(item).localname in ("list-item", "list-header"):
                    for child in item:
                        handle_node(child, in_list=True)
        elif local == "section":
            for child in node:
                handle_node(child, in_list=in_list)
        elif local == "table":
            if not include_tables:
                return
            rows = [r for r in node if etree.QName(r).localname == "table-row"]
            max_cols = 0
            parsed_rows = []
            for r in rows:
                cells = [c for c in r if etree.QName(c).localname == "table-cell"]
                max_cols = max(max_cols, len(cells))
                parsed_rows.append(cells)
            if max_cols <= 1:
                for cells in parsed_rows:
                    for c in cells:
                        for child in c:
                            handle_node(child, in_list=False)
            else:
                for cells in parsed_rows:
                    row_texts = []
                    for c in cells:
                        ps = []
                        for child in c:
                            if etree.QName(child).localname in ("p", "h"):
                                t, _ = _odt_element_text(child, bold_styles)
                                if t:
                                    ps.append(t)
                        if ps:
                            row_texts.append(" ".join(ps))
                    if row_texts:
                        blocks.append(Block("p", " — ".join(row_texts), size=0.98))

    for child in body:
        handle_node(child, in_list=False)
    if not blocks:
        raise NoTextError("В ODT-документе нет текста.")
    return blocks


def read_document(path: str, cfg: Config) -> list[Block]:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        return read_docx(path, include_tables=cfg.include_tables)
    if ext == ".pdf":
        return read_pdf(path)
    if ext == ".txt":
        return read_text(path)
    if ext == ".md":
        return read_markdown(path, include_tables=cfg.include_tables)
    if ext == ".odt":
        return read_odt(path, include_tables=cfg.include_tables)
    raise EngineError("Поддерживаются файлы DOCX, PDF, ODT, MD и TXT.")


def apply_document_options(blocks: list[Block], cfg: Config) -> list[Block]:
    if cfg.skip_title and cfg.title_marker:
        try:
            rx = re.compile(cfg.title_marker, re.IGNORECASE)
        except re.error:
            rx = None
        if rx is not None:
            for i, b in enumerate(blocks):
                if rx.search(b.text):
                    blocks = blocks[i:]
                    break
    if cfg.indent_numbered:
        out = []
        for b in blocks:
            if re.match(r"^\d+[.)]\s", b.text):
                out.append(Block(b.kind, "  " + b.text, b.bold, b.size, b.bullet, b.align, b.level))
            else:
                out.append(b)
        blocks = out
    return blocks


# --------------------------------------------------------------------- layout


class Hyphenator:
    def __init__(self, lang="ru"):
        self.lang = lang
        self.dic = None
        self.dics: dict[str, object] = {}
        self.error = None
        if lang not in ("ru", "en", "auto"):
            return
        try:
            import pyphen
            for code in (("ru", "en") if lang == "auto" else (lang,)):
                try:
                    self.dics[code] = pyphen.Pyphen(
                        lang="ru_RU" if code == "ru" else "en_US"
                    )
                except Exception as exc:  # noqa: BLE001
                    self.error = str(exc)
            self.dic = self.dics.get(lang) or next(iter(self.dics.values()), None)
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc)
            self.dic = None

    def _dic_for(self, core: str):
        if not self.dics:
            return None
        if self.lang in ("ru", "en"):
            return self.dics.get(self.lang)
        if re.search(r"[А-Яа-яЁё]", core):
            return self.dics.get("ru")
        if re.search(r"[A-Za-z]", core):
            return self.dics.get("en")
        return None

    def split(self, word: str):
        variants = self.splits(word)
        return variants[0] if variants else None

    def splits(self, word: str):
        """All valid hyphenation points, most balanced first.

        Leading/trailing punctuation stays attached to the word: the caller
        only inserts the hyphen before the tail, so ``слово,`` becomes
        ``сло-`` / ``во,`` and not ``сло-,`` / ``во``.
        """
        if len(word) < 6:
            return []
        m = re.fullmatch(
            r"([^0-9A-Za-zА-Яа-яЁё]*)([0-9A-Za-zА-Яа-яЁё]+)([^0-9A-Za-zА-Яа-яЁё]*)",
            word,
        )
        if not m:
            return []
        prefix, core, suffix = m.groups()
        if not re.fullmatch(r"[A-Za-zА-Яа-яЁё]+", core) or len(core) < 6:
            return []
        dic = self._dic_for(core)
        if dic is None:
            return []
        parts = dic.inserted(core).split("-")
        variants = []
        for i in range(1, len(parts)):
            head, tail = "".join(parts[:i]), "".join(parts[i:])
            if len(head) >= 3 and len(tail) >= 3:
                variants.append((prefix + head, tail + suffix))
        variants.sort(key=lambda pair: abs(len(pair[0]) - len(pair[1])))
        return variants


class Layout:
    def __init__(self, font: Font, cfg: Config, max_scale: float = 1.0):
        self.font = font
        self.cfg = cfg
        self.s = cfg.x_height / font.x_height_units
        self.max_scale = max(1.0, max_scale)
        self.ascender = max(0.1, font.max_top * self.s * self.max_scale)
        self.descender = max(0.1, -font.max_bottom * self.s * self.max_scale)
        self.text_w = cfg.page_w - cfg.margin_l - cfg.margin_r
        self.text_h = cfg.page_h - cfg.margin_t - cfg.margin_b
        self.first = self._first_baseline()
        self.pages: list[list[dict]] = []
        self.lines: list[dict] = []
        self.pending_gap = 0
        self.hyphen = Hyphenator(cfg.language if cfg.hyphenate else "")
        self.overflow_lines = 0
        self.jitter_i = 0
        self.variation_i = 0

    def _first_baseline(self):
        cfg = self.cfg
        if cfg.first_baseline and cfg.first_baseline > 0:
            return cfg.first_baseline
        first = cfg.margin_t + self.ascender + 0.6
        last = first + (cfg.lines - 1) * cfg.pitch
        bottom_limit = cfg.page_h - cfg.margin_b
        if last + self.descender > bottom_limit:
            first = bottom_limit - self.descender - (cfg.lines - 1) * cfg.pitch
        return max(0.5, first)

    @property
    def last_baseline(self):
        return self.first + (self.cfg.lines - 1) * self.cfg.pitch

    def _next_line(self):
        if len(self.lines) >= self.cfg.lines:
            self.pages.append(self.lines)
            self.lines = []
        y = self.first + len(self.lines) * self.cfg.pitch
        line = {"y": y, "runs": []}
        self.lines.append(line)
        return line

    def add_gap(self, count: int):
        for _ in range(max(0, count)):
            self._next_line()

    @staticmethod
    def _noise(i, salt):
        x = (i * 1103515245 + 12345 + salt * 7919) & 0x7FFFFFFF
        return (x / 0x7FFFFFFF) * 2.0 - 1.0

    def _split_long(self, token: str, limit: float, size: float):
        """Hard-break a token wider than the text field (URLs, long numbers).

        Without this the token ran past the right margin and could leave the
        sheet and the plotter field.
        """
        parts, cur = [], ""
        for ch in token:
            if cur and self.font.measure(cur + ch, self.s, size, self.cfg) > limit:
                parts.append(cur)
                cur = ch
            else:
                cur += ch
        if cur:
            parts.append(cur)
        return parts

    def _wrap(self, text: str, width: float, first_width: float, size: float):
        tokens = []
        for t in re.split(r"(\s+)", text):
            if not t:
                continue
            if not t.isspace() and self.font.measure(t, self.s, size, self.cfg) > width + 0.01 \
                    and not (self.cfg.hyphenate and self.hyphen.splits(t)):
                self.overflow_lines += 1
                pieces = self._split_long(t, min(width, first_width), size)
                for i, piece in enumerate(pieces):
                    if i:
                        tokens.append("\n")   # forced break, see below
                    tokens.append(piece)
            else:
                tokens.append(t)
        lines = []
        line = ""
        line_w = 0.0
        pending = ""
        first = True
        for token in tokens:
            if token == "\n":
                lines.append(line.rstrip())
                line = ""
                line_w = 0.0
                pending = ""
                first = False
                continue
            if token.isspace():
                pending += token
                continue
            sw = self.font.measure(pending, self.s, size, self.cfg) if line else 0.0
            ww = self.font.measure(token, self.s, size, self.cfg)
            limit = first_width if first else width
            if line and line_w + sw + ww > limit + 0.01:
                variants = self.hyphen.splits(token) if self.cfg.hyphenate else []
                done = False
                # Prefer the longest syllable that still fits, not the most
                # balanced one: a balanced split can leave half a word of empty
                # paper at the right edge. A tiny tolerance lets the line be
                # condensed by a fraction of a millimetre instead of leaving a
                # visible hole.
                slack = max(0.35, min(1.5, limit * 0.012))
                for head, tail in sorted(variants, key=lambda pair: len(pair[0]), reverse=True):
                    head += "-"
                    hw = self.font.measure(head, self.s, size, self.cfg)
                    if line_w + sw + hw <= limit + slack:
                        lines.append((line + pending + head).rstrip())
                        line = tail
                        line_w = self.font.measure(tail, self.s, size, self.cfg)
                        pending = ""
                        first = False
                        done = True
                        break
                if not done:
                    lines.append(line.rstrip())
                    line = token
                    line_w = ww
                    pending = ""
                    first = False
            else:
                line += pending + token
                line_w += sw + ww
                pending = ""
        if line or not lines:
            lines.append(line.rstrip())
        return lines

    def _emit_line(self, text: str, y: float, size: float, bold: bool,
                   align: str, first_line: bool, fill: bool = False):
        cfg = self.cfg
        width = self.font.measure(text, self.s, size, cfg)
        target = self.text_w - (cfg.indent if first_line and cfg.indent else 0)
        tracking = 0.0
        if align == "left" and len(text) > 1:
            residual = target - width
            # Stretch/condense the whole line, not only word spaces: a few
            # hundredths of a millimetre per letter are invisible, while a
            # 10 mm hole at the right edge is not. Do not justify a genuinely
            # short line (manual break, short paragraph fragment): spreading
            # its few letters across the full width looks like a mistake.
            justify = (fill or text.endswith("-")) and width >= target * 0.90
            if justify or residual < 0:
                tracking = residual / (len(text) - 1)
                # A safety cap for unusually short lines; normal body lines
                # need far less than this.
                if tracking > 0.55:
                    tracking = 0.55
                # Never condense so much that letters run backwards over
                # each other: at most ~12 % of an average letter.
                floor = -0.12 * width / len(text)
                if tracking < floor:
                    tracking = floor
        if align == "center":
            x = cfg.margin_l + (self.text_w - width) / 2
        elif align == "right":
            x = cfg.page_w - cfg.margin_r - width
        else:
            x = cfg.margin_l + (cfg.indent if first_line and cfg.indent else 0)
        prev = None
        prev_x = prev_y = None
        prev_size = None
        for idx, ch in enumerate(text):
            nxt = text[idx + 1] if idx + 1 < len(text) else None
            if ch == " ":
                x += self.font.advance(ch, self.s, size, cfg) + tracking
                prev = " "
                prev_x = prev_y = None
                continue
            jx = jy = 0.0
            if cfg.jitter:
                self.jitter_i += 1
                jx = cfg.jitter * self._noise(self.jitter_i, 3)
                jy = cfg.jitter * 0.65 * self._noise(self.jitter_i, 11)
            variation = self.variation_i
            self.variation_i += 1
            run = {
                "ch": ch, "x": x + jx, "y": y + jy, "prev": prev,
                "prev_x": prev_x, "prev_y": prev_y, "prev_size": prev_size,
                "size": size, "bold": bold, "variation": variation,
            }
            self.lines[len(self.lines) - 1]["runs"].append(run)
            prev = ch
            prev_x = run["x"]
            prev_y = run["y"]
            prev_size = size
            grow = 1.0 + (0.05 * self._noise(self.jitter_i, 23) if cfg.jitter else 0.0)
            x += self.font.advance(ch, self.s, size, cfg, next_ch=nxt) * grow + tracking

    def add_block(self, block: Block):
        if self.pending_gap and self.lines:
            self.add_gap(self.pending_gap)
        self.pending_gap = 0
        text = ((block.bullet + " ") if block.bullet else "") + block.text
        text = re.sub(r"[ \t]+", " ", text).strip()
        if not text:
            return
        size = block.size * (self.cfg.heading_scale if block.kind == "h" else 1.0)
        align = block.align or self.cfg.align
        width = self.text_w
        indent = self.cfg.indent if block.kind == "p" else 0.0
        first_width = max(10.0, width - indent)
        lines = self._wrap(text, width, first_width, size)
        for n, line in enumerate(lines):
            self._next_line()
            if line:
                self.lines[-1]["text"] = line
                fill = (self.cfg.fill_lines and block.kind == "p"
                        and align == "left" and n < len(lines) - 1)
                self._emit_line(line, self.lines[-1]["y"], size, block.bold,
                                align, n == 0, fill)

    def finish(self):
        if self.lines:
            self.pages.append(self.lines)
            self.lines = []
        while self.pages and not any(line["runs"] for line in self.pages[-1]):
            self.pages.pop()
        return self.pages

    def info(self):
        cfg = self.cfg
        used = sum(len(line["runs"]) for page in self.pages for line in page)
        lines_with_text = sum(1 for page in self.pages for line in page if line["runs"])
        slots = len(self.pages) * cfg.lines
        last = self.last_baseline
        needed = (cfg.lines - 1) * cfg.pitch + self.ascender + self.descender
        max_lines = int(math.floor(
            (self.text_h - self.ascender - self.descender - 0.6) / cfg.pitch
        )) + 1 if cfg.pitch else 1
        suggested = ((self.text_h - self.ascender - self.descender - 0.6) /
                     max(1, cfg.lines - 1)) if cfg.lines > 1 else cfg.pitch
        return {
            "scale": self.s,
            "ascender": self.ascender,
            "descender": self.descender,
            "text_width": self.text_w,
            "text_height": self.text_h,
            "needed_height": needed,
            "first_baseline": self.first,
            "last_baseline": last,
            "top_ink": self.first - self.ascender,
            "bottom_ink": last + self.descender,
            "max_lines": max(0, max_lines),
            "suggested_pitch": max(1.0, suggested),
            "fill_pct": min(999.0, needed / max(1.0, self.text_h) * 100.0),
            "lines_with_text": lines_with_text,
            "slots": slots,
            "used_runs": used,
            "overflow_lines": self.overflow_lines,
        }


# -------------------------------------------------------------------- drawing


def connector(a, b, xh_mm, steps=6):
    if a is None or b is None:
        return []
    ax, ay = a
    bx, by = b
    dx = bx - ax
    if dx > max(4.0, 1.5 * xh_mm) or dx < -1.5 * xh_mm:
        return []
    if abs(dx) < 1e-9:
        return []
    base = min(0.65 * xh_mm, max(0.28 * xh_mm, 0.22 * abs(dx)))
    seed = int(round(ax * 17)) * 7 + int(round(ay * 31)) * 3 + int(round(bx * 13))
    side = 1 if (seed & 1) else -1
    k = 0.80 + 0.40 * ((seed >> 3) % 5) / 4.0
    lift = base * k * side
    p1 = (ax + dx * 0.40, ay - lift)
    p2 = (bx - dx * 0.32, by - lift * 0.72)
    pts = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        pts.append((
            mt ** 3 * ax + 3 * mt ** 2 * t * p1[0] + 3 * mt * t ** 2 * p2[0] + t ** 3 * bx,
            mt ** 3 * ay + 3 * mt ** 2 * t * p1[1] + 3 * mt * t ** 2 * p2[1] + t ** 3 * by,
        ))
    return pts


def _dist(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def order_strokes(strokes, start_pt):
    remaining = [s for s in strokes if len(s) > 1]
    ordered = []
    cur = start_pt
    while remaining:
        best = None
        for i, p in enumerate(remaining):
            d0 = _dist(cur, p[0])
            d1 = _dist(cur, p[-1])
            cand = (min(d0, d1), i, d0 <= d1)
            if best is None or cand[0] < best[0]:
                best = cand
        _d, i, forward = best
        p = remaining.pop(i)
        pl = list(p) if forward else list(reversed(p))
        ordered.append(pl)
        cur = pl[-1]
    return ordered


def chain(paths, bridge_mm=0.45):
    out = []
    cur = None
    for p in paths:
        if len(p) < 2:
            continue
        if cur is None:
            cur = list(p)
            continue
        gap = _dist(cur[-1], p[0])
        if gap <= bridge_mm:
            if gap < 1e-6:
                cur.extend(p[1:])
            else:
                cur.extend(p)
        else:
            out.append(cur)
            cur = list(p)
    if cur:
        out.append(cur)
    return out


def joinable(prev, ch, connect_capitals=False):
    if not (prev and ch and prev.isalpha() and ch.isalpha()):
        return False
    if not connect_capitals and prev.isupper() and ch.isupper():
        return False
    return True


def _seg_hit(a1, a2, b1, b2):
    x1, y1 = a1
    x2, y2 = a2
    x3, y3 = b1
    x4, y4 = b2
    den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(den) < 1e-12:
        return None
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
    u = -((x1 - x2) * (y1 - y3) - (y1 - y2) * (x1 - x3)) / den
    if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
        return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))
    return None


def _link_overlaps(link, strokes, anchor_pt, tol=0.20):
    if not strokes:
        return False
    for la, lb in zip(link, link[1:]):
        for st in strokes:
            for sa, sb in zip(st, st[1:]):
                pt = _seg_hit(la, lb, sa, sb)
                if pt is not None:
                    if anchor_pt is None or _dist(pt, anchor_pt) > tol:
                        return True
    return False


def er_connector(a, b, xh_mm, to_er: bool, prev_strokes=None, cur_strokes=None, steps=8):
    """Non-overlapping join into the top-left stem of 'р' or out of its right tail."""
    if a is None or b is None:
        return []
    ax, ay = a
    bx, by = b
    dx = bx - ax
    dy = by - ay
    if dx <= 0.06 or dx > max(4.5, 1.6 * xh_mm):
        return []
    if to_er:
        # Rise smoothly from the bottom exit of the previous glyph into the top
        # of 'р' without arching above 'by' or sagging right into 'р's stem.
        cands = [
            ((ax + dx * 0.30, ay + dy * 0.32), (bx - dx * 0.34, by - dy * 0.16)),
            ((ax + dx * 0.25, ay + dy * 0.45), (bx - dx * 0.35, by - dy * 0.08)),
            ((ax + dx * 0.33, ay + dy * 0.33), (bx - dx * 0.33, by - dy * 0.33)),
        ]
    else:
        # Leave the right tail of 'р' with a gentle under-scoop toward the
        # baseline so the join never cuts across the left wall of the next glyph.
        sag = min(0.28 * xh_mm, max(0.06 * xh_mm, 0.14 * dx))
        cands = [
            ((ax + dx * 0.35, ay + dy * 0.32 + sag * 0.60), (bx - dx * 0.35, by - dy * 0.18 + sag * 0.40)),
            ((ax + dx * 0.33, ay + dy * 0.33 + sag * 0.25), (bx - dx * 0.33, by - dy * 0.33 + sag * 0.20)),
            ((ax + dx * 0.33, ay + dy * 0.33), (bx - dx * 0.33, by - dy * 0.33)),
        ]
    for p1, p2 in cands:
        pts = []
        for i in range(steps + 1):
            t = i / steps
            mt = 1.0 - t
            pts.append((
                mt ** 3 * ax + 3 * mt ** 2 * t * p1[0] + 3 * mt * t ** 2 * p2[0] + t ** 3 * bx,
                mt ** 3 * ay + 3 * mt ** 2 * t * p1[1] + 3 * mt * t ** 2 * p2[1] + t ** 3 * by,
            ))
        if not _link_overlaps(pts, prev_strokes, a) and not _link_overlaps(pts, cur_strokes, b):
            return pts
    return []


def capital_er_connector(a, b, xh_mm, prev_strokes=None, cur_strokes=None, steps=12):
    """Long, low join from the bottom leg of capital Cyrillic Er to the next glyph."""
    if a is None or b is None:
        return []
    ax, ay = a
    bx, by = b
    dx = bx - ax
    if dx <= 0.06:
        return []
    bow = min(0.35 * xh_mm, 0.08 * dx)
    cands = [
        ((ax + dx * 0.35, ay - bow), (bx - dx * 0.35, by - bow * 0.55)),
        ((ax + dx * 0.45, ay - bow * 0.45), (bx - dx * 0.35, by)),
        ((ax + dx * 0.35, ay), (bx - dx * 0.35, by)),
    ]
    for p1, p2 in cands:
        pts = []
        for i in range(steps + 1):
            t = i / steps
            mt = 1.0 - t
            pts.append((
                mt ** 3 * ax + 3 * mt ** 2 * t * p1[0] + 3 * mt * t ** 2 * p2[0] + t ** 3 * bx,
                mt ** 3 * ay + 3 * mt ** 2 * t * p1[1] + 3 * mt * t ** 2 * p2[1] + t ** 3 * by,
            ))
        if not _link_overlaps(pts, prev_strokes, a) and not _link_overlaps(pts, cur_strokes, b):
            return pts
    return []


def page_text_paths(font: Font, cfg: Config, s: float, page: list[dict], xh_mm: float):
    paths = []
    occ: dict[str, int] = {}
    fallback_variation = 0
    for line in page:
        prev_strokes = None
        prev_vidx = None
        prev_variation = None
        for run in line["runs"]:
            ch = run["ch"]
            x, y, size = run["x"], run["y"], run["size"]
            gs = s * size
            prev = run.get("prev")
            if not prev or prev == " ":
                prev_strokes = None
                prev_vidx = None
                prev_variation = None
            can_join = bool(cfg.connect and prev and prev != " "
                            and joinable(prev, ch, cfg.connect_capitals))
            vidx = None
            if cfg.variants and font.variants and ch in font.variants:
                n = occ.get(ch, 0)
                occ[ch] = n + 1
                vidx = (n + (ord(ch) % 5)) % len(font.variants[ch])
            variation = run.get("variation")
            if variation is None:
                variation = fallback_variation
                fallback_variation += 1
            if not cfg.variants or cfg.variant_mode == "classic":
                variation = None
            gp_raw = font.place(ch, x, y, gs, vidx, cfg, variation=variation)
            gp = gp_raw
            if run["bold"] and cfg.bold_strength > 0:
                gp = gp + [[(px + cfg.bold_strength, py) for px, py in stroke] for stroke in gp]
            if not gp:
                prev_strokes = None
                prev_vidx = None
                prev_variation = None
                continue

            link = None
            if can_join:
                a = font.anchor_mm(prev, run["prev_x"], run["prev_y"],
                                   s * (run.get("prev_size") or size), False, cfg,
                                   variant=prev_vidx, variation=prev_variation)
                b = font.anchor_mm(ch, x, y, gs, True, cfg, variant=vidx,
                                   variation=variation)
                if ch == "р" or prev == "р":
                    link = er_connector(a, b, xh_mm, to_er=(ch == "р"),
                                        prev_strokes=prev_strokes,
                                        cur_strokes=gp_raw) or None
                elif prev == "Р":
                    link = capital_er_connector(a, b, xh_mm,
                                                prev_strokes=prev_strokes,
                                                cur_strokes=gp_raw) or None
                else:
                    link = connector(a, b, xh_mm, 6) or None
            start_ref = link[-1] if link else (x, y)
            if ch == "р" and len(gp_raw) == 1 and gp_raw[0][-1][0] > gp_raw[0][0][0]:
                # Keep single-stroke cursive 'р' ending at its right exit tail
                # so the pen flows directly into the outgoing join without lifting.
                ordered = [list(st) for st in gp]
            else:
                ordered = order_strokes(gp, start_ref)
            if not ordered:
                prev_strokes = None
                prev_vidx = None
                prev_variation = None
                continue

            if link:
                paths.append(link)
            paths.extend(ordered)
            prev_strokes = gp_raw
            prev_vidx = vidx
            prev_variation = variation
    return paths


def page_line_ys(cfg: Config, page: list[dict]):
    """Baselines of the whole ruled grid, not only the lines used by text.

    The last page is usually only partly filled; ruled lines and preview
    guides must still cover all cfg.lines lines of the sheet.
    """
    if not page:
        return []
    first = page[0]["y"]
    return [first + i * cfg.pitch for i in range(max(cfg.lines, len(page)))]


def decoration_paths(cfg: Config, page: list[dict]):
    out = []
    if cfg.frame:
        m = min(cfg.frame_margin, cfg.page_w / 2 - 0.1, cfg.page_h / 2 - 0.1)
        x0, y0 = m, m
        x1, y1 = cfg.page_w - m, cfg.page_h - m
        out.append([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)])
    if cfg.ruled_lines:
        for y in page_line_ys(cfg, page):
            out.append([(cfg.margin_l, y),
                        (cfg.page_w - cfg.margin_r, y)])
    return out


def stats(paths):
    strokes = len(paths)
    points = sum(len(p) for p in paths)
    ink = sum(sum(_dist(p[i], p[i + 1]) for i in range(len(p) - 1)) for p in paths)
    return strokes, points, ink


def _point_segment(p, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    if abs(dx) < 1e-12 and abs(dy) < 1e-12:
        return _dist(p, a)
    t = ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))


def _rdp(points, eps):
    if len(points) < 3 or eps <= 0:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        best = -1.0
        idx = -1
        for i in range(a + 1, b):
            d = _point_segment(points[i], points[a], points[b])
            if d > best:
                best = d
                idx = i
        if best > eps:
            keep[idx] = True
            stack.append((a, idx))
            stack.append((idx, b))
    return [p for p, k in zip(points, keep) if k]


def simplify_paths(paths, eps):
    if not eps:
        return paths
    return [_rdp(p, eps) for p in paths if len(p) > 1]


def svg_page(paths, page, cfg: Config, guides=True, transform: PageTransform | None = None):
    tf = transform or PageTransform(cfg.page_w, cfg.page_h)
    cw, ch = tf.canvas_w, tf.canvas_h
    d = []
    for p in paths:
        if len(p) < 2:
            continue
        seg = [f"M {p[0][0]:.3f} {p[0][1]:.3f}"]
        seg += [f"L {x:.3f} {y:.3f}" for x, y in p[1:]]
        d.append(" ".join(seg))
    parts = [
        f'<svg xmlns="{SVG_NS}" width="{cw:.2f}mm" height="{ch:.2f}mm" '
        f'viewBox="0 0 {cw:.2f} {ch:.2f}" '
        f'preserveAspectRatio="xMidYMid meet">',
        f'<title>PERO page {cw:.0f}x{ch:.0f} mm</title>',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
    ]
    if guides:
        g = ['<g id="guides" fill="none" stroke="#8fb4d9" stroke-width="0.16" '
             'stroke-dasharray="1.1 1.2" opacity="0.75">']
        corners = [
            (cfg.margin_l, cfg.margin_t),
            (cfg.page_w - cfg.margin_r, cfg.margin_t),
            (cfg.page_w - cfg.margin_r, cfg.page_h - cfg.margin_b),
            (cfg.margin_l, cfg.page_h - cfg.margin_b),
        ]
        poly = " ".join("%.2f,%.2f" % tf.art_point(x, y) for x, y in corners)
        g.append(f'<polygon points="{poly}" stroke="#b9cce0" '
                 f'stroke-dasharray="2 2" opacity="0.65"/>')
        for y in page_line_ys(cfg, page):
            a = tf.art_point(cfg.margin_l, y)
            b = tf.art_point(cfg.page_w - cfg.margin_r, y)
            g.append(f'<line x1="{a[0]:.2f}" y1="{a[1]:.2f}" '
                     f'x2="{b[0]:.2f}" y2="{b[1]:.2f}"/>')
        g.append('</g>')
        parts.append("".join(g))
    parts.append(f'<path d="{" ".join(d)}" fill="none" stroke="#141820" '
                 f'stroke-width="{cfg.line_width:.3f}" stroke-linecap="round" '
                 f'stroke-linejoin="round"/>')
    parts.append('</svg>')
    return "".join(parts)


def gcode_page(paths, cfg: Config, page_no=1, transform: PageTransform | None = None):
    tf = transform or PageTransform(cfg.page_w, cfg.page_h)

    def tx(x):
        return x if cfg.origin_g92 else x + cfg.origin_x

    def ty(y):
        return y if cfg.origin_g92 else y + cfg.origin_y

    out = [
        "; PERO - handwritten plotter page",
        f"; page {page_no}; canvas {tf.canvas_w:.1f} x {tf.canvas_h:.1f} mm",
        f"; orientation: {tf.label_ascii}; origin={cfg.origin_x:.2f},{cfg.origin_y:.2f}",
        f"; origin_mode={'g92' if cfg.origin_g92 else 'offset'}",
        f"; invert_mode={tf.invert_mode}",
        f"; return_home={'yes' if cfg.return_home else 'no'}",
    ]
    if cfg.axis_command:
        # Direction inversion is done by the controller, not by mirroring
        # coordinates. The user supplies the command (GRBL $3, Marlin M92, ...).
        out.append(f"{cfg.axis_command} ; axis direction")
    out.extend([
        "G21 ; mm",
        "G90 ; absolute",
    ])
    if cfg.origin_g92:
        # The current pen position becomes the page origin; coordinates are
        # emitted unchanged instead of adding origin_x/origin_y to every point.
        out.append("G92 X%.3f Y%.3f ; set work origin" % (
            0.0 - cfg.origin_x, 0.0 - cfg.origin_y))
    out.append("G0 Z%.2f F%d ; pen up" % (cfg.pen_up, cfg.feed_z))
    for p in paths:
        if len(p) < 2:
            continue
        out.append("G0 X%.3f Y%.3f F%d" % (tx(p[0][0]), ty(p[0][1]), cfg.feed_xy))
        out.append("G1 Z%.2f F%d ; pen down" % (cfg.pen_down, cfg.feed_z))
        for x, y in p[1:]:
            out.append("G1 X%.3f Y%.3f F%d" % (tx(x), ty(y), cfg.feed_xy))
        out.append("G0 Z%.2f F%d ; pen up" % (cfg.pen_up, cfg.feed_z))
    out.append("G0 Z%.2f F%d" % (cfg.pen_up, cfg.feed_z))
    if cfg.return_home:
        if cfg.origin_g92:
            out.append("G0 X%.3f Y%.3f F%d ; return to origin" % (
                0.0 - cfg.origin_x, 0.0 - cfg.origin_y, cfg.feed_xy))
        else:
            out.append("G0 X0.000 Y0.000 F%d ; return to origin" % cfg.feed_xy)
    out.append("M2")
    return "\n".join(out) + "\n"


# ----------------------------------------------------------------- prepared


@dataclass
class Prepared:
    font: Font
    cfg: Config
    blocks: list[Block]
    layout: Layout
    pages: list[list[dict]]
    warnings: list[dict] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    replacements: dict[str, str] = field(default_factory=dict)
    doc_stats: dict = field(default_factory=dict)
    info: dict = field(default_factory=dict)

    @property
    def page_count(self):
        return len(self.pages)


def _warn(level: str, text: str):
    return {"level": level, "text": text}


def heading_spacing(cfg: Config, block: Block):
    """Blank lines before/after a heading; H2+ uses the subheading settings."""
    if block.kind != "h":
        return 0, 0
    if (block.level or 1) >= 2:
        return cfg.h2_before, cfg.h2_after
    return cfg.h1_before, cfg.h1_after


def prepare(doc_path: str, font_path: str, cfg: Config) -> Prepared:
    font = Font(font_path, tighten=cfg.smart_spacing)
    blocks = apply_document_options(read_document(doc_path, cfg), cfg)
    if not blocks:
        raise NoTextError("В документе не найден текст для раскладки.")
    missing_all: set[str] = set()
    replacements: dict[str, str] = {}
    clean: list[Block] = []
    for b in blocks:
        text, missing, repl = font.canonicalize(b.text)
        b.text = text
        missing_all.update(missing)
        replacements.update(repl)
        if b.kind == "h":
            b.bold = bool(cfg.heading_bold)
        elif not cfg.bold_text:
            # Word documents often mark every body run as bold by accident.
            # Do not turn that into a double plotter stroke unless asked.
            b.bold = False
        if b.text.strip() or b.bullet:
            clean.append(b)
    blocks = clean
    if not blocks:
        raise NoTextError("После очистки текста не осталось символов.")
    max_scale = 1.0
    for b in blocks:
        scale = b.size * (cfg.heading_scale if b.kind == "h" else 1.0)
        max_scale = max(max_scale, scale)
    lay = Layout(font, cfg, max_scale=max_scale)
    first_skip = max(0, min(cfg.lines - 1, cfg.first_page_line - 1))
    if first_skip:
        lay.add_gap(first_skip)
    prev_kind = None
    pending_after = 0
    for b in blocks:
        first_block = prev_kind is None
        gap = 0 if first_block else cfg.para_gap
        if b.kind == "li" and prev_kind == "li":
            gap = 0
        before, after = heading_spacing(cfg, b)
        if b.kind == "h" and not first_block:
            gap = max(gap, before)
        gap = max(gap, pending_after)
        if lay.lines and gap:
            lay.add_gap(gap)
        lay.add_block(b)
        pending_after = after
        prev_kind = b.kind
    pages = lay.finish()
    if not pages:
        raise NoTextError("Не удалось разложить текст по строкам.")
    info = lay.info()
    text_all = " ".join(b.text for b in blocks)
    doc_stats = {
        "blocks": len(blocks),
        "chars": len(text_all.replace(" ", "")),
        "words": len(re.findall(r"[^\s]+", text_all)),
        "pages": len(pages),
        "title": next((b.text for b in blocks if b.kind == "h"), blocks[0].text)[:120],
    }
    warnings: list[dict] = []
    if cfg.hyphenate and lay.hyphen.dic is None:
        warnings.append(_warn(
            "warn",
            "Переносы по слогам недоступны: не найден словарь pyphen. "
            "Проверьте папку vendor в приложении."
        ))
    if cfg.first_page_line > cfg.lines:
        warnings.append(_warn(
            "warn",
            f"Стартовая строка {cfg.first_page_line} больше числа строк {cfg.lines}; "
            f"на первой странице оставлено {cfg.lines - 1} пустых строк."
        ))
    if missing_all:
        sample = "".join(sorted(missing_all)[:18])
        warnings.append(_warn("error", f"В шрифте нет {len(missing_all)} симв.: {sample}"))
    if cfg.x_height > cfg.pitch * 0.75:
        warnings.append(_warn("warn", "Высота букв больше 0,75 шага строк - строки могут слипаться."))
    if cfg.frame and cfg.frame_margin >= min(cfg.margin_l, cfg.margin_r, cfg.margin_t, cfg.margin_b) - 0.5:
        warnings.append(_warn("warn", "Рамка заходит в текстовое поле: уменьшите отступ рамки или увеличьте поля."))
    if info["top_ink"] < 0.1:
        warnings.append(_warn("error", f"Верх первой строки выше листа на {abs(info['top_ink']):.1f} мм."))
    elif info["top_ink"] < cfg.margin_t - 0.5:
        warnings.append(_warn("warn", f"Верх первой строки выходит за верхнее поле на {cfg.margin_t - info['top_ink']:.1f} мм."))
    if info["bottom_ink"] > cfg.page_h - 0.1:
        warnings.append(_warn("error", f"Низ последней строки ниже листа на {info['bottom_ink'] - cfg.page_h:.1f} мм."))
    elif info["bottom_ink"] > cfg.page_h - cfg.margin_b + 0.5:
        warnings.append(_warn("warn", f"Низ последней строки выходит за нижнее поле на {info['bottom_ink'] - (cfg.page_h - cfg.margin_b):.1f} мм."))
    if info["overflow_lines"]:
        warnings.append(_warn("warn", f"Слишком длинных слов без переноса: {info['overflow_lines']} - они разбиты по строкам принудительно."))
    if info["fill_pct"] > 100.5:
        warnings.append(_warn("warn", f"Сетка не помещается в поле: нужно {info['fill_pct']:.0f}% высоты."))
    if cfg.page_w <= cfg.margin_l + cfg.margin_r + 20:
        warnings.append(_warn("error", "Слишком узкое текстовое поле: увеличьте ширину листа или уменьшите поля."))
    if (cfg.rotate or cfg.flip_x or cfg.y_flip) and cfg.transform_scope == "custom":
        wanted = parse_page_spec(cfg.transform_pages, len(pages))
        if not wanted:
            warnings.append(_warn(
                "warn",
                "Преобразование страниц: не выбрано ни одной существующей страницы."
            ))
    if replacements:
        pairs = ", ".join(f"{k}->{v}" for k, v in list(replacements.items())[:6])
        warnings.append(_warn("info", f"Заменены отсутствующие символы: {pairs}"))
    return Prepared(font, cfg, blocks, lay, pages, warnings, sorted(missing_all),
                    replacements, doc_stats, info)


def select_pages(prepared: Prepared, spec: str = ""):
    n = prepared.page_count
    if not spec or not str(spec).strip():
        return list(range(1, n + 1))
    out = parse_page_spec(spec, n)
    return out or list(range(1, n + 1))


def render_page(prepared: Prepared, page_no: int, guides=False):
    page_no = max(1, min(int(page_no), prepared.page_count))
    page = prepared.pages[page_no - 1]
    cfg = prepared.cfg
    tf = page_transform(cfg, page_no)
    xh_mm = prepared.font.x_height_units * prepared.layout.s
    text_paths = page_text_paths(prepared.font, cfg, prepared.layout.s, page, xh_mm)
    raw_strokes, raw_nodes, raw_ink = stats(text_paths)
    if cfg.optimize:
        ink_paths = chain(text_paths, cfg.bridge)
    else:
        ink_paths = text_paths
    decor = decoration_paths(cfg, page)
    base_paths = simplify_paths(decor + ink_paths, cfg.simplify_mm)
    art_paths = tf.map_art(base_paths)
    plot_paths = tf.map_plot(base_paths)
    strokes, nodes, ink = stats(plot_paths)
    lifts = len(plot_paths)
    est_sec = ink / max(1, cfg.feed_xy) * 60.0 + lifts * 0.32
    chars = sum(len(line["runs"]) for line in page)
    words = 0
    for line in page:
        words += len(re.findall(r"\S+", line.get("text", "")))
    page_stats = {
        "page": page_no,
        "chars": chars,
        "words": words,
        "lines": sum(1 for line in page if line["runs"]),
        "strokes_raw": raw_strokes,
        "strokes": strokes,
        "nodes": nodes,
        "ink_mm": round(ink, 1),
        "text_ink_mm": round(raw_ink, 1),
        "lifts": lifts,
        "est_sec": round(est_sec, 1),
        "rotate": tf.effective_rotate,
        "flip_x": bool(tf.flip_x and tf.in_scope),
        "flip_y": bool(tf.flip_y and tf.in_scope),
    }
    return {
        "page": page_no,
        "page_w": tf.canvas_w,
        "page_h": tf.canvas_h,
        "transform": tf.as_dict(),
        "svg": svg_page(art_paths, page, cfg, guides=guides, transform=tf),
        "gcode": gcode_page(plot_paths, cfg, page_no, transform=tf),
        "stats": page_stats,
        "paths": plot_paths,
    }


def global_stats(prepared: Prepared, pages: Iterable[int]):
    total = {
        "pages": 0, "chars": 0, "words": 0, "lines": 0,
        "strokes": 0, "nodes": 0, "ink_mm": 0.0, "lifts": 0, "est_sec": 0.0,
    }
    for p in pages:
        r = render_page(prepared, p)
        s = r["stats"]
        total["pages"] += 1
        for k in ("chars", "words", "lines", "strokes", "nodes", "lifts"):
            total[k] += s[k]
        total["ink_mm"] += s["ink_mm"]
        total["est_sec"] += s["est_sec"]
    total["ink_mm"] = round(total["ink_mm"], 1)
    total["est_sec"] = round(total["est_sec"], 1)
    return total


# -------------------------------------------------------------------- specimen


def render_specimen(font_path: str, text: str | None = None, x_height=6.4):
    font = Font(font_path)
    if not text or not text.strip():
        if font.has_cyrillic:
            text = "Аа Бб Вв"
        else:
            text = "Aa Bb Cc"
    s = x_height / font.x_height_units
    # Split before canonicalize(): it turns newlines into spaces.
    lines = [font.canonicalize(ln)[0].strip() for ln in text.split("\n")]
    lines = [ln for ln in lines if ln] or ["Aa"]
    width = max(font.measure(ln, s) for ln in lines) + 10
    top = max(0.1, font.max_top * s)
    bottom = max(0.1, -font.max_bottom * s)
    baseline0 = top + 2.0
    height = baseline0 + bottom + 2.0 + (len(lines) - 1) * 8.5
    paths = []
    for i, ln in enumerate(lines):
        baseline = baseline0 + i * 8.5
        x = 5.0
        for ch in ln:
            if ch == " ":
                x += font.advance(ch, s, 1.0) + 0.6
                continue
            for stroke in font.place(ch, x, baseline, s):
                paths.append(stroke)
            x += font.advance(ch, s, 1.0) + 0.15
    d = []
    for p in paths:
        if len(p) < 2:
            continue
        seg = [f"M {p[0][0]:.2f} {p[0][1]:.2f}"]
        seg += [f"L {x:.2f} {y:.2f}" for x, y in p[1:]]
        d.append(" ".join(seg))
    guides = []
    for i in range(len(lines)):
        y = baseline0 + i * 8.5
        guides.append(f'<line x1="4" y1="{y:.2f}" x2="{width - 4:.2f}" y2="{y:.2f}" '
                      f'stroke="#cfe0ef" stroke-width="0.12" stroke-dasharray="1 1"/>')
    return (
        f'<svg xmlns="{SVG_NS}" width="{width:.1f}mm" height="{height:.1f}mm" '
        f'viewBox="0 0 {width:.1f} {height:.1f}">'
        f'<rect width="100%" height="100%" fill="#fff"/>'
        f'{"".join(guides)}'
        f'<path d="{" ".join(d)}" fill="none" stroke="#11151c" stroke-width="0.42" '
        f'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )


def document_meta(path: str):
    """Cheap metadata without running full layout."""
    ext = os.path.splitext(path)[1].lower()
    info = {"kind": ext.lstrip(".").upper(), "pages": 0}
    if ext == ".pdf":
        try:
            import pymupdf
            with pymupdf.open(path) as doc:
                info["pages"] = doc.page_count
                first = doc[0].get_text("text").strip() if doc.page_count else ""
                info["preview"] = re.sub(r"\s+", " ", first)[:280]
        except Exception:
            pass
    elif ext == ".docx":
        try:
            import docx
            doc = docx.Document(path)
            info["pages"] = 0
            info["paragraphs"] = len(doc.paragraphs)
            info["preview"] = re.sub(r"\s+", " ", " ".join(p.text for p in doc.paragraphs[:4]))[:280]
        except Exception:
            pass
    elif ext in (".txt", ".md"):
        try:
            with open(path, "rb") as f:
                raw = f.read().decode("utf-8-sig", errors="replace")
            lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
            info["pages"] = 0
            info["paragraphs"] = len(lines)
            info["preview"] = re.sub(r"\s+", " ", " ".join(lines[:4]))[:280]
        except Exception:
            pass
    elif ext == ".odt":
        try:
            blocks = read_odt(path, include_tables=True)
            info["pages"] = 0
            info["paragraphs"] = len(blocks)
            info["preview"] = re.sub(r"\s+", " ", " ".join(b.text for b in blocks[:4]))[:280]
        except Exception:
            pass
    return info
