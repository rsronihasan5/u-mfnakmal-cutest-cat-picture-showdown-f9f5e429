#!/usr/bin/env python3
"""Cutest Cat Picture Showdown — entry program (program/v1).

Draws one AI-generated-style picture of a cat, from scratch, with a tiny
software rasterizer written in pure Python stdlib. No network, no fonts on
disk, no external files: every pixel is computed here, deterministically,
and written to /output/entry.png as a PNG (<= 1 MiB, 1024x1024).

Scene: a tiny ginger kitten sitting in a cardboard box, front paws draped
over the rim, looking up at the viewer. A small story in one frame: the
box is labelled FRAGILE - 1 CAT INSIDE.
"""

import math
import os
import struct
import zlib

W = 1024
H = 1024
SS = 2            # supersampling factor (rendered at 2048, downsampled to 1024)
SW = W * SS
OUT_PATH = os.environ.get("ENTRY_OUTPUT", "/output/entry.png")

# Scene selector: "box", "teacup" or "laptop". The submitted entry uses "box".
SCENE = "box"


# ---------------------------------------------------------------- rasterizer

def _lerp(a, b, t):
    return int(round(a + (b - a) * t))


def mix(c1, c2, t):
    """Blend two RGB colours, t=0 -> c1, t=1 -> c2."""
    return (_lerp(c1[0], c2[0], t), _lerp(c1[1], c2[1], t), _lerp(c1[2], c2[2], t))


class Canvas:
    def __init__(self):
        self.buf = bytearray(SW * SW * 3)

    # -- low level ------------------------------------------------------
    def _span(self, y, x0, x1, col):
        """Fill one supersampled row span [x0, x1) with an RGB colour."""
        if y < 0 or y >= SW:
            return
        if x0 < 0:
            x0 = 0
        if x1 > SW:
            x1 = SW
        if x1 <= x0:
            return
        n = x1 - x0
        base = (y * SW + x0) * 3
        self.buf[base:base + n * 3] = bytes(col) * n

    # -- primitives (coords in 1024 output space) ----------------------
    def rect(self, x0, y0, x1, y1, col):
        ya = max(0, int(math.floor(y0 * SS)))
        yb = min(SW, int(math.ceil(y1 * SS)))
        xa = int(round(x0 * SS))
        xb = int(round(x1 * SS))
        for y in range(ya, yb):
            self._span(y, xa, xb, col)

    def vgrad(self, x0, y0, x1, y1, c_top, c_bot):
        """Vertical linear gradient rectangle."""
        ya = max(0, int(math.floor(y0 * SS)))
        yb = min(SW, int(math.ceil(y1 * SS)))
        xa = int(round(x0 * SS))
        xb = int(round(x1 * SS))
        span = max(1, (y1 - y0))
        for y in range(ya, yb):
            t = (y / SS - y0) / span
            if t < 0.0:
                t = 0.0
            elif t > 1.0:
                t = 1.0
            self._span(y, xa, xb, mix(c_top, c_bot, t))

    def ellipse(self, cx, cy, rx, ry, col):
        cx_s, cy_s = cx * SS, cy * SS
        rx_s, ry_s = rx * SS, ry * SS
        ya = max(0, int(math.floor(cy_s - ry_s)))
        yb = min(SW, int(math.ceil(cy_s + ry_s)))
        for y in range(ya, yb):
            dy = (y + 0.5 - cy_s) / ry_s
            if dy < -1.0 or dy > 1.0:
                continue
            dx = rx_s * math.sqrt(max(0.0, 1.0 - dy * dy))
            self._span(y, int(round(cx_s - dx)), int(round(cx_s + dx)), col)

    def circle(self, cx, cy, r, col):
        self.ellipse(cx, cy, r, r, col)

    def soft_ellipse(self, cx, cy, rx, ry, col_in, col_out, steps=14):
        """A soft-edged ellipse: concentric ellipses fading to the outer colour."""
        for i in range(steps, 0, -1):
            t = i / steps
            self.ellipse(cx, cy, rx * t, ry * t, mix(col_in, col_out, t))

    def poly(self, pts, col):
        """Scanline polygon fill. pts: list of (x, y) in output space."""
        pts = [(x * SS, y * SS) for (x, y) in pts]
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        ya = max(0, int(math.floor(min(ys))))
        yb = min(SW, int(math.ceil(max(ys))))
        n = len(pts)
        for y in range(ya, yb):
            yc = y + 0.5
            xs = []
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= yc < y1) or (y1 <= yc < y0):
                    if y1 != y0:
                        xs.append(x0 + (yc - y0) * (x1 - x0) / (y1 - y0))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                self._span(y, int(round(xs[k])), int(round(xs[k + 1])), col)

    def rrect(self, x0, y0, x1, y1, r, col):
        """Rounded rectangle."""
        self.rect(x0 + r, y0, x1 - r, y1, col)
        self.rect(x0, y0 + r, x1, y1 - r, col)
        self.ellipse(x0 + r, y0 + r, r, r, col)
        self.ellipse(x1 - r, y0 + r, r, r, col)
        self.ellipse(x0 + r, y1 - r, r, r, col)
        self.ellipse(x1 - r, y1 - r, r, r, col)

    def thick_line(self, x0, y0, x1, y1, w, col):
        """A thick line drawn as a rotated rectangle (w = full width)."""
        dx, dy = x1 - x0, y1 - y0
        ln = math.hypot(dx, dy)
        if ln == 0:
            self.circle(x0, y0, w / 2.0, col)
            return
        nx, ny = -dy / ln * w / 2.0, dx / ln * w / 2.0
        self.poly([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                   (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], col)
        self.circle(x0, y0, w / 2.0, col)
        self.circle(x1, y1, w / 2.0, col)

    def bezier(self, p0, p1, p2, w, col, steps=20):
        """A thick quadratic bezier curve (smooth tail, steam, thread)."""
        prev = None
        for i in range(steps + 1):
            t = i / steps
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
            if prev is not None:
                self.thick_line(prev[0], prev[1], x, y, w, col)
            prev = (x, y)

    def arc_dots(self, cx, cy, r, a0, a1, dot_r, col, steps=24):
        """A dotted arc (used for smiles and steam)."""
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            self.circle(cx + r * math.cos(a), cy + r * math.sin(a), dot_r, col)

    # -- text (built-in 5x7 bitmap font) -------------------------------
    def text(self, x, y, s, scale, col):
        """Draw text; (x, y) is the top-left, scale is pixels per font pixel."""
        cx = x
        for ch in s.upper():
            g = FONT.get(ch)
            if g is None:
                cx += 6 * scale
                continue
            for row_i, row in enumerate(g):
                for col_i, bit in enumerate(row):
                    if bit == '1':
                        self.rect(cx + col_i * scale, y + row_i * scale,
                                  cx + (col_i + 1) * scale, y + (row_i + 1) * scale, col)
            cx += 6 * scale

    def text_w(self, s, scale):
        return len(s) * 6 * scale - scale

    # -- output ----------------------------------------------------------
    def png_bytes(self):
        """Downsample 2x2 and encode as a deterministic PNG."""
        raw = bytearray()
        stride = SW * 3
        buf = self.buf
        for oy in range(H):
            raw.append(0)  # filter: none
            y0 = (oy * 2) * stride
            y1 = y0 + stride
            row = bytearray(W * 3)
            for ox in range(W):
                i = oy * 2 * stride + ox * 6
                j = i + stride
                for c in range(3):
                    row[ox * 3 + c] = (buf[i + c] + buf[i + 3 + c] +
                                       buf[j + c] + buf[j + 3 + c] + 2) // 4
            raw += row
        data = zlib.compress(bytes(raw), 6)
        png = bytearray()
        png += b"\x89PNG\r\n\x1a\n"

        def chunk(kind, payload):
            png.extend(struct.pack(">I", len(payload)))
            png.extend(kind)
            png.extend(payload)
            png.extend(struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))

        chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
        chunk(b"IDAT", data)
        chunk(b"IEND", b"")
        return bytes(png)


# 5x7 bitmap font: '#' = on. Only the glyphs the captions need, plus a heart.
FONT = {
    'A': ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    'B': ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    'C': ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    'D': ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    'E': ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    'F': ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    'G': ("01110", "10001", "10000", "10111", "10001", "10001", "01111"),
    'H': ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    'I': ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    'J': ("00111", "00010", "00010", "00010", "00010", "10010", "01100"),
    'K': ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    'L': ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    'M': ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    'N': ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    'O': ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    'P': ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    'Q': ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    'R': ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    'S': ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    'T': ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    'U': ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    'V': ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    'W': ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    'X': ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    'Y': ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    'Z': ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    '0': ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    '1': ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    '2': ("01110", "10001", "00001", "00110", "01000", "10000", "11111"),
    '3': ("11111", "00010", "00100", "00010", "00001", "10001", "01110"),
    '4': ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    '5': ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    '6': ("01110", "10000", "10000", "11110", "10001", "10001", "01110"),
    '7': ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    '8': ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    '9': ("01110", "10001", "10001", "01111", "00001", "00001", "01110"),
    ' ': ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
    '-': ("00000", "00000", "00000", "01110", "00000", "00000", "00000"),
    '!': ("00100", "00100", "00100", "00100", "00100", "00000", "00100"),
    '.': ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    "'": ("00100", "00100", "01000", "00000", "00000", "00000", "00000"),
    ':': ("00000", "01100", "01100", "00000", "01100", "01100", "00000"),
    '♥': ("01010", "11111", "11111", "11111", "01110", "00100", "00000"),
}


# ---------------------------------------------------------------- palette

CREAM = (253, 238, 214)     # warm wall cream
CREAM_D = (247, 222, 190)
PEACH = (250, 214, 176)
WOOD = (222, 178, 128)      # floor
WOOD_D = (205, 158, 104)
BOX = (198, 141, 74)        # cardboard
BOX_D = (176, 120, 56)
BOX_L = (214, 160, 94)
FUR = (240, 166, 90)        # ginger kitten
FUR_D = (214, 132, 58)      # ginger stripes
FUR_L = (248, 190, 128)
BELLY = (251, 235, 205)     # cream chest
PINK = (244, 150, 158)      # nose / inner ear / blush
PINK_D = (232, 120, 130)
DARK = (74, 50, 38)         # eyes / outline brown
WHITE = (255, 252, 246)
INK = (90, 62, 44)          # text brown
YARN = (231, 111, 122)
TEAL = (126, 178, 168)


# ---------------------------------------------------------------- cat parts

def draw_ear(cv, x, y, tilt, fur, pink):
    """One triangular ear, tip at (x, y), leaning by tilt (radians)."""
    s = 74
    dx = math.sin(tilt) * s
    dy = -math.cos(tilt) * s
    # outer ear
    cv.poly([(x - 52, y + 46), (x + dx, y + dy), (x + 56, y + 40)], fur)
    # inner ear
    cv.poly([(x - 26, y + 34), (x + dx * 0.55, y + dy * 0.55 + 6), (x + 30, y + 30)], pink)


def draw_eye(cv, cx, cy, r, look_dx=0, look_dy=0):
    """One big round kitten eye with highlight."""
    cv.ellipse(cx, cy, r, r * 1.12, WHITE)
    cv.ellipse(cx + look_dx, cy + look_dy, r * 0.62, r * 0.72, DARK)
    cv.circle(cx + look_dx - r * 0.22, cy + look_dy - r * 0.28, r * 0.20, WHITE)
    cv.circle(cx + look_dx + r * 0.26, cy + look_dy + r * 0.30, r * 0.09, WHITE)


def draw_face(cv, cx, cy, s, look_dx=0, look_dy=0):
    """A kitten head centred at (cx, cy); s scales the head (1.0 ~ 300 wide)."""
    u = s  # unit
    # ears
    draw_ear(cv, cx - 118 * u, cy - 96 * u, -0.38, FUR, PINK)
    draw_ear(cv, cx + 118 * u, cy - 96 * u, 0.38, FUR, PINK)
    # head
    cv.ellipse(cx, cy, 168 * u, 148 * u, FUR)
    # forehead stripes
    for dx, w in ((-58, 16), (0, 18), (58, 16)):
        cv.poly([(cx + dx * u - w * u / 2, cy - 128 * u),
                 (cx + dx * u + w * u / 2, cy - 128 * u),
                 (cx + dx * u + w * u * 0.30, cy - 78 * u),
                 (cx + dx * u - w * u * 0.30, cy - 78 * u)], FUR_D)
    # cream muzzle patch
    cv.ellipse(cx, cy + 62 * u, 108 * u, 66 * u, BELLY)
    # eyes
    draw_eye(cv, cx - 66 * u, cy - 18 * u, 34 * u, look_dx, look_dy)
    draw_eye(cv, cx + 66 * u, cy - 18 * u, 34 * u, look_dx, look_dy)
    # blush
    cv.soft_ellipse(cx - 118 * u, cy + 52 * u, 30 * u, 18 * u, PINK, FUR, steps=8)
    cv.soft_ellipse(cx + 118 * u, cy + 52 * u, 30 * u, 18 * u, PINK, FUR, steps=8)
    # nose: tiny pink heart-triangle
    cv.poly([(cx - 20 * u, cy + 38 * u), (cx + 20 * u, cy + 38 * u),
             (cx, cy + 62 * u)], PINK_D)
    # mouth: two little curves under the nose
    cv.arc_dots(cx - 15 * u, cy + 58 * u, 20 * u, 0.15 * math.pi, 0.85 * math.pi, 3.2 * u, DARK, steps=10)
    cv.arc_dots(cx + 15 * u, cy + 58 * u, 20 * u, 0.15 * math.pi, 0.85 * math.pi, 3.2 * u, DARK, steps=10)
    # whiskers
    for side in (-1, 1):
        for k, (dy, tilt) in enumerate(((6, -0.16), (20, 0.02), (34, 0.20))):
            x0 = cx + side * 96 * u
            y0 = cy + (44 + dy) * u
            cv.thick_line(x0, y0, x0 + side * (86 - k * 8) * u,
                          y0 + tilt * 90 * u, 3.0 * u, (255, 255, 255))


def draw_paw(cv, cx, cy, rx, ry, tilt=0.0):
    """A little front paw draped over an edge, with toe lines."""
    cv.ellipse(cx, cy, rx, ry, FUR)
    cv.ellipse(cx, cy + ry * 0.28, rx * 0.78, ry * 0.55, BELLY)
    for dx in (-0.42, 0.0, 0.42):
        cv.thick_line(cx + dx * rx, cy + ry * 0.45, cx + dx * rx * 0.9,
                      cy + ry * 0.95, 2.6, FUR_D)


def draw_heart(cv, cx, cy, s, col):
    """A small heart centred at (cx, cy), s = half-width."""
    cv.circle(cx - s * 0.42, cy - s * 0.18, s * 0.52, col)
    cv.circle(cx + s * 0.42, cy - s * 0.18, s * 0.52, col)
    cv.poly([(cx - s * 0.94, cy - s * 0.05), (cx + s * 0.94, cy - s * 0.05),
             (cx, cy + s * 0.95)], col)


# ---------------------------------------------------------------- scenes

def scene_box(cv):
    # warm wall + soft sun glow, wooden floor
    cv.vgrad(0, 0, W, 780, (253, 240, 218), (250, 216, 178))
    cv.soft_ellipse(240, 140, 380, 300, (255, 246, 214), (251, 227, 196), steps=16)
    cv.rect(0, 780, W, H, WOOD)
    cv.rect(0, 780, W, 792, WOOD_D)
    for x in (300, 640, 900):
        cv.rect(x, 792, x + 5, H, WOOD_D)
    # soft floor shadow under the box
    cv.soft_ellipse(512, 930, 330, 42, (196, 148, 96), WOOD, steps=12)

    # yarn ball, bottom left: wound threads as partial arcs, not rings
    cv.circle(196, 884, 58, YARN)
    for r, a0, a1 in ((20, 0.1, 1.2), (34, 0.6, 1.7), (48, 0.0, 1.0),
                      (48, 1.3, 2.4), (30, 1.5, 2.6), (14, 0.9, 2.0)):
        cv.arc_dots(196, 884, r, a0 * math.pi, a1 * math.pi, 3.0, (196, 82, 94), steps=22)
    cv.thick_line(250, 900, 330, 936, 5, YARN)
    cv.thick_line(330, 936, 400, 918, 5, YARN)

    # ---- cardboard box ----
    # back flaps (open, sticking up behind the kitten)
    cv.poly([(300, 640), (392, 560), (470, 640)], BOX_L)
    cv.poly([(724, 640), (632, 560), (554, 640)], BOX_L)
    # side flaps
    cv.poly([(262, 640), (176, 606), (176, 700), (262, 706)], BOX_D)
    cv.poly([(762, 640), (848, 606), (848, 700), (762, 706)], BOX_D)
    # box body
    cv.rect(262, 640, 762, 936, BOX)
    cv.rect(262, 640, 762, 668, BOX_L)          # rim highlight
    cv.rect(262, 640, 292, 936, BOX_D)          # left shade
    cv.rect(732, 640, 762, 936, BOX_D)          # right shade
    # tape seam down the middle of the front
    cv.rect(500, 668, 524, 936, BOX_L)
    # corner creases
    cv.thick_line(292, 668, 292, 936, 3, BOX_D)
    cv.thick_line(732, 668, 732, 936, 3, BOX_D)

    # ---- kitten sitting in the box ----
    # chest fluff rising above the rim
    cv.ellipse(512, 660, 150, 96, BELLY)
    cv.ellipse(512, 640, 118, 74, FUR)
    draw_face(cv, 512, 470, 1.0, look_dx=4, look_dy=2)
    # tail curling out over the right edge, smooth curve, dark tip
    cv.bezier((738, 690), (812, 726), (798, 822), 34, FUR)
    cv.circle(798, 822, 15, FUR_D)
    # paws draped over the front rim
    draw_paw(cv, 400, 668, 46, 34, tilt=-0.15)
    draw_paw(cv, 624, 668, 46, 34, tilt=0.15)

    # ---- label sticker on the box ----
    cv.rrect(392, 748, 632, 830, 10, WHITE)
    cv.rect(392, 748, 632, 752, (240, 226, 198))
    cv.text(512 - cv.text_w("FRAGILE", 4) / 2, 758, "FRAGILE", 4, INK)
    cv.text(512 - cv.text_w("1 CAT INSIDE", 3) / 2, 792, "1 CAT INSIDE", 3, (150, 104, 70))
    # little hearts floating top-right
    draw_heart(cv, 872, 300, 16, PINK)
    draw_heart(cv, 912, 240, 11, PINK_D)
    draw_heart(cv, 830, 224, 9, (244, 170, 176))


def scene_teacup(cv):
    # soft mint-cream wall, wooden table
    cv.vgrad(0, 0, W, 760, (238, 246, 232), (214, 230, 214))
    cv.soft_ellipse(700, 200, 380, 300, (246, 250, 240), (222, 235, 221), steps=16)
    cv.rect(0, 760, W, H, WOOD)
    cv.rect(0, 760, W, 772, WOOD_D)
    cv.soft_ellipse(512, 900, 330, 40, (196, 148, 96), WOOD, steps=12)

    # steam curls rising from the cup, one ending in a heart
    for bx, ph in ((430, 0.0), (512, 1.1), (594, 2.2)):
        for i in range(26):
            t = i / 25.0
            y = 470 - t * 260
            x = bx + math.sin(t * 5.2 + ph) * 26 * (1 - t * 0.4)
            cv.circle(x, y, 9 - t * 4, (255, 255, 255))
    draw_heart(cv, 512, 168, 18, PINK)

    # saucer
    cv.ellipse(512, 872, 330, 52, WHITE)
    cv.ellipse(512, 866, 330, 52, (232, 226, 214))
    cv.ellipse(512, 860, 300, 44, WHITE)
    # teacup body
    cv.poly([(330, 560), (694, 560), (650, 850), (374, 850)], (176, 208, 198))
    cv.poly([(330, 560), (694, 560), (686, 640), (338, 640)], (196, 222, 212))
    # cup pattern: soft band + dots
    cv.poly([(352, 690), (672, 690), (662, 742), (362, 742)], (240, 214, 190))
    for dx in (-120, -40, 40, 120):
        cv.circle(512 + dx, 716, 10, WHITE)
    # handle
    cv.arc_dots(712, 700, 62, -1.1, 1.1, 16, (176, 208, 198), steps=30)
    cv.arc_dots(712, 700, 40, -1.1, 1.1, 16, (238, 246, 232), steps=30)

    # kitten curled inside the cup
    cv.ellipse(512, 560, 150, 78, FUR)          # curled body
    cv.ellipse(512, 540, 96, 52, BELLY)
    draw_face(cv, 512, 430, 0.92, look_dx=3, look_dy=6)
    # paws on the rim
    draw_paw(cv, 396, 566, 40, 28, tilt=-0.2)
    draw_paw(cv, 628, 566, 40, 28, tilt=0.2)
    # tail draped over the cup edge
    cv.thick_line(660, 600, 716, 660, 30, FUR)
    cv.circle(716, 660, 15, FUR_D)

    # spoon on the saucer
    cv.thick_line(800, 830, 880, 900, 8, (210, 206, 196))
    cv.ellipse(892, 908, 22, 30, (210, 206, 196))

    # caption
    cv.text(512 - cv.text_w("PURR-FECT", 4) / 2, 952, "PURR-FECT", 4, INK)


def scene_laptop(cv):
    # cosy evening desk
    cv.vgrad(0, 0, W, 760, (250, 226, 196), (238, 200, 164))
    cv.soft_ellipse(512, 300, 460, 330, (255, 240, 204), (240, 205, 169), steps=16)
    cv.rect(0, 760, W, H, WOOD)
    cv.rect(0, 760, W, 772, WOOD_D)
    cv.soft_ellipse(512, 900, 340, 40, (196, 148, 96), WOOD, steps=12)

    # laptop screen (glowing, warm)
    cv.rrect(300, 180, 724, 560, 18, (70, 76, 92))
    cv.rrect(316, 196, 708, 544, 10, (255, 214, 150))
    cv.vgrad(316, 196, 708, 544, (255, 226, 168), (255, 196, 130))
    draw_heart(cv, 512, 330, 46, (244, 150, 158))
    cv.text(512 - cv.text_w("MEOW", 6) / 2, 420, "MEOW", 6, (150, 90, 60))
    # laptop base
    cv.poly([(260, 560), (764, 560), (820, 700), (204, 700)], (96, 102, 120))
    cv.poly([(260, 560), (764, 560), (800, 660), (224, 660)], (120, 126, 146))
    # keyboard keys peeking around the kitten
    for x in range(280, 760, 52):
        cv.rrect(x, 600, x + 40, 632, 6, (210, 214, 224))
    for x in range(306, 740, 52):
        cv.rrect(x, 644, x + 40, 676, 6, (210, 214, 224))

    # kitten asleep, curled on the keyboard
    cv.ellipse(512, 640, 190, 96, FUR)
    cv.ellipse(512, 660, 130, 62, BELLY)
    cv.ellipse(512, 620, 150, 60, FUR)
    # sleeping face: closed eyes (curved lines), ears, nose
    draw_ear(cv, 512 - 110, 560 - 96, -0.38, FUR, PINK)
    draw_ear(cv, 512 + 110, 560 - 96, 0.38, FUR, PINK)
    cv.ellipse(512, 580, 150, 118, FUR)
    cv.ellipse(512, 632, 96, 56, BELLY)
    cv.arc_dots(512 - 58, 566, 26, 0.15 * math.pi, 0.85 * math.pi, 3.4, DARK, steps=10)
    cv.arc_dots(512 + 58, 566, 26, 0.15 * math.pi, 0.85 * math.pi, 3.4, DARK, steps=10)
    cv.poly([(512 - 18, 606), (512 + 18, 606), (512, 626)], PINK_D)
    cv.arc_dots(512 - 14, 624, 18, 0.15 * math.pi, 0.85 * math.pi, 3.0, DARK, steps=9)
    cv.arc_dots(512 + 14, 624, 18, 0.15 * math.pi, 0.85 * math.pi, 3.0, DARK, steps=9)
    cv.soft_ellipse(512 - 104, 616, 26, 15, PINK, FUR, steps=8)
    cv.soft_ellipse(512 + 104, 616, 26, 15, PINK, FUR, steps=8)
    # tail curled around the body
    cv.thick_line(690, 660, 740, 700, 28, FUR)
    cv.circle(740, 700, 14, FUR_D)
    # "Z z z" floating up
    cv.text(700, 380, "Z", 7, INK)
    cv.text(748, 320, "Z", 5, (150, 104, 70))
    cv.text(788, 272, "Z", 4, (180, 140, 110))


SCENES = {"box": scene_box, "teacup": scene_teacup, "laptop": scene_laptop}


def main():
    cv = Canvas()
    SCENES[SCENE](cv)
    data = cv.png_bytes()
    out_dir = os.path.dirname(OUT_PATH)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    # Write only the entry file; never remove the output directory itself.
    with open(OUT_PATH, "wb") as f:
        f.write(data)


if __name__ == "__main__":
    main()
