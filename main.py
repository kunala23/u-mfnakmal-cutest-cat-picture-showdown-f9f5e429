#!/usr/bin/env python3
"""Cutest Cat Picture Showdown -- make.fun entry.

Draws a cute cartoon kitten peeking out of a cardboard box (with a ball of
yarn, floating hearts and a "MEOW!" speech bubble) entirely in code, using
only the Python standard library, and writes it to /output/entry.png.

No external images, no network, no dependencies: the picture is rendered
pixel by pixel into an RGB buffer and encoded as PNG with zlib.
Deterministic (fixed seed) so every run produces the same picture.
"""

import math
import os
import random
import shutil
import struct
import zlib

W = 900
H = 900

# ---------------------------------------------------------------- palette ---
CREAM_TOP = (255, 233, 210)
CREAM_BOT = (255, 207, 168)
SUN_HALO = (255, 243, 207)
SUN = (255, 233, 168)
DOT = (255, 224, 192)
RUG_OUTER = (224, 120, 86)
RUG_INNER = (238, 155, 122)
SHADOW = (120, 60, 30)
BOX = (201, 138, 75)
BOX_DARK = (169, 111, 53)
BOX_TAPE = (224, 176, 112)
BOX_INNER = (120, 76, 36)
FUR = (246, 169, 78)
FUR_LIGHT = (251, 217, 168)
FUR_DARK = (224, 138, 46)
EAR_PINK = (255, 158, 187)
EYE_WHITE = (255, 255, 255)
IRIS = (59, 35, 20)
NOSE = (232, 122, 144)
BLUSH = (255, 158, 187)
WHISKER = (138, 109, 75)
YARN = (233, 92, 122)
YARN_DARK = (199, 62, 92)
HEART = (255, 130, 166)
BUBBLE = (255, 255, 255)
BUBBLE_EDGE = (232, 185, 138)
TEXT = (107, 66, 38)


# ------------------------------------------------------------- raster -----
class Canvas:
    """An RGB image held as a list of bytearray rows, with scanline fills."""

    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.rows = [bytearray(w * 3) for _ in range(h)]

    def fill_gradient_vertical(self, top, bottom):
        for y in range(self.h):
            t = y / max(1, self.h - 1)
            c = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
            self.rows[y][:] = bytes(c) * self.w

    def span(self, y, x0, x1, color):
        """Fill pixels x0..x1 (inclusive) on row y with a solid color."""
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        self.rows[y][x0 * 3:(x1 + 1) * 3] = bytes(color) * (x1 - x0 + 1)

    def blend_span(self, y, x0, x1, color, alpha):
        """Fill a span blending `color` over the existing pixels."""
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        row = self.rows[y]
        ia = 1.0 - alpha
        for x in range(x0, x1 + 1):
            i = x * 3
            row[i] = round(color[0] * alpha + row[i] * ia)
            row[i + 1] = round(color[1] * alpha + row[i + 1] * ia)
            row[i + 2] = round(color[2] * alpha + row[i + 2] * ia)

    def circle(self, cx, cy, r, color):
        for dy in range(-r, r + 1):
            dx = int(math.sqrt(max(0, r * r - dy * dy)))
            self.span(cy + dy, cx - dx, cx + dx, color)

    def blend_circle(self, cx, cy, r, color, alpha):
        for dy in range(-r, r + 1):
            dx = int(math.sqrt(max(0, r * r - dy * dy)))
            self.blend_span(cy + dy, cx - dx, cx + dx, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color):
        for dy in range(-ry, ry + 1):
            t = 1.0 - (dy * dy) / float(ry * ry)
            dx = int(rx * math.sqrt(max(0.0, t)))
            self.span(cy + dy, cx - dx, cx + dx, color)

    def blend_ellipse(self, cx, cy, rx, ry, color, alpha):
        for dy in range(-ry, ry + 1):
            t = 1.0 - (dy * dy) / float(ry * ry)
            dx = int(rx * math.sqrt(max(0.0, t)))
            self.blend_span(cy + dy, cx - dx, cx + dx, color, alpha)

    def polygon(self, points, color):
        """Scanline-fill a polygon given as [(x, y), ...]."""
        if len(points) < 3:
            return
        ys = [p[1] for p in points]
        for y in range(max(0, min(ys)), min(self.h - 1, max(ys)) + 1):
            xs = []
            n = len(points)
            for i in range(n):
                x0, y0 = points[i]
                x1, y1 = points[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.span(y, int(math.ceil(xs[i])), int(math.floor(xs[i + 1])), color)

    def thick_line(self, x0, y0, x1, y1, width, color):
        """Draw a thick line as a chain of small circles (Bresenham walk)."""
        dx = x1 - x0
        dy = y1 - y0
        steps = max(abs(dx), abs(dy), 1)
        r = max(1, width // 2)
        for s in range(steps + 1):
            t = s / steps
            self.circle(round(x0 + dx * t), round(y0 + dy * t), r, color)

    def rounded_rect(self, x0, y0, x1, y1, r, color):
        self.polygon([(x0 + r, y0), (x1 - r, y0), (x1, y0 + r), (x1, y1 - r),
                      (x1 - r, y1), (x0 + r, y1), (x0, y1 - r), (x0, y0 + r)],
                     color)
        for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                       (x0 + r, y1 - r), (x1 - r, y1 - r)):
            self.circle(cx, cy, r, color)

    def heart(self, cx, cy, s, color):
        """A small heart: two lobes + a triangle, scaled by s."""
        self.circle(cx - s // 2, cy - s // 3, s // 2, color)
        self.circle(cx + s // 2, cy - s // 3, s // 2, color)
        self.polygon([(cx - s, cy - s // 4), (cx + s, cy - s // 4),
                      (cx, cy + s)], color)


# -------------------------------------------------------------- bitmap font -
# 5x7 pixel font, uppercase only, for the speech bubble.
GLYPHS = {
    "M": ("#...#", "##.##", "#.#.#", "#...#", "#...#", "#...#", "#...#"),
    "E": ("#####", "#....", "#....", "####.", "#....", "#....", "#####"),
    "O": (".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "W": ("#...#", "#...#", "#...#", "#...#", "#.#.#", "##.##", "#...#"),
    "!": ("..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."),
}


def draw_text(cv, text, cx, cy, scale, color):
    """Draw `text` centered on (cx, cy) with the 5x7 font at `scale`."""
    char_w = 6 * scale
    total_w = len(text) * char_w - scale
    x = cx - total_w // 2
    y = cy - (7 * scale) // 2
    for ch in text:
        glyph = GLYPHS.get(ch)
        if glyph:
            for row, line in enumerate(glyph):
                for col, bit in enumerate(line):
                    if bit == "#":
                        for dy in range(scale):
                            cv.span(y + row * scale + dy,
                                    x + col * scale,
                                    x + (col + 1) * scale - 1, color)
        x += char_w


# --------------------------------------------------------------- the scene --
def draw_scene():
    cv = Canvas(W, H)
    rng = random.Random(20261201)

    # --- background: warm cream gradient, soft sun, polka dots ---
    cv.fill_gradient_vertical(CREAM_TOP, CREAM_BOT)
    cv.circle(118, 118, 122, SUN_HALO)
    cv.circle(118, 118, 92, SUN)
    for _ in range(46):
        x = rng.randint(20, W - 20)
        y = rng.randint(20, H - 20)
        r = rng.randint(4, 10)
        cv.blend_circle(x, y, r, DOT, 0.55)

    # --- rug ---
    cv.ellipse(450, 812, 335, 72, RUG_OUTER)
    cv.ellipse(450, 812, 282, 52, RUG_INNER)

    # --- soft shadow under the box ---
    cv.blend_ellipse(450, 812, 175, 24, SHADOW, 0.16)

    # --- yarn ball + loose string (on the rug, right of the box) ---
    cv.circle(712, 768, 54, YARN)
    cv.circle(712, 768, 54, YARN)  # solid base
    # strand arcs across the ball (wound-yarn curves, not straight lines)
    for (ax, ay, bx, by) in ((668, 742, 756, 742), (662, 768, 762, 768),
                             (668, 794, 756, 794)):
        cv.thick_line(ax, ay, bx, by, 5, YARN_DARK)
    cv.thick_line(668, 742, 700, 722, 5, YARN_DARK)
    cv.thick_line(700, 722, 742, 736, 5, YARN_DARK)
    cv.thick_line(676, 724, 712, 742, 4, YARN_DARK)
    cv.thick_line(712, 742, 748, 730, 4, YARN_DARK)
    cv.thick_line(676, 806, 712, 790, 4, YARN_DARK)
    cv.thick_line(712, 790, 748, 802, 4, YARN_DARK)
    # loose string curling from the ball toward the box
    pts = [(668, 790), (640, 806), (612, 798), (596, 812), (580, 800)]
    for i in range(len(pts) - 1):
        cv.thick_line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                      4, YARN_DARK)

    # --- kitten tail curling out of the box's right side ---
    tail_pts = [(598, 700), (640, 690), (668, 660), (676, 624),
                (660, 596), (636, 592), (622, 606)]
    for i in range(len(tail_pts) - 1):
        cv.thick_line(tail_pts[i][0], tail_pts[i][1],
                      tail_pts[i + 1][0], tail_pts[i + 1][1], 26, FUR)
    cv.circle(622, 606, 13, FUR_DARK)  # darker tail tip

    # --- box back panel + open flaps (behind the kitten) ---
    cv.polygon([(318, 596), (582, 596), (582, 640), (318, 640)], BOX_INNER)
    # open flaps, folded outward and down so they read as cardboard
    cv.polygon([(318, 596), (268, 556), (296, 536), (346, 576)], BOX)
    cv.thick_line(268, 556, 296, 536, 4, BOX_DARK)
    cv.polygon([(582, 596), (632, 556), (604, 536), (554, 576)], BOX)
    cv.thick_line(632, 556, 604, 536, 4, BOX_DARK)

    # --- kitten: body (mostly hidden), head, ears ---
    cv.ellipse(450, 640, 130, 96, FUR)          # body, peeking above the rim
    cv.ellipse(450, 660, 88, 60, FUR_LIGHT)     # lighter chest
    # ears
    cv.polygon([(330, 380), (368, 300), (412, 372)], FUR)
    cv.polygon([(570, 380), (532, 300), (488, 372)], FUR)
    cv.polygon([(348, 366), (368, 322), (392, 360)], EAR_PINK)
    cv.polygon([(552, 366), (532, 322), (508, 360)], EAR_PINK)
    # head
    cv.circle(450, 470, 152, FUR)
    # forehead stripes
    cv.thick_line(430, 330, 424, 366, 9, FUR_DARK)
    cv.thick_line(450, 326, 450, 364, 9, FUR_DARK)
    cv.thick_line(470, 330, 476, 366, 9, FUR_DARK)

    # --- box front (covers the kitten's lower body) ---
    cv.polygon([(318, 590), (582, 590), (602, 812), (298, 812)], BOX)
    cv.polygon([(318, 590), (582, 590), (586, 622), (314, 622)], BOX_DARK)
    cv.polygon([(436, 622), (464, 622), (468, 812), (432, 812)], BOX_TAPE)

    # --- paws draped over the front rim ---
    cv.ellipse(382, 606, 46, 30, FUR_LIGHT)
    cv.ellipse(518, 606, 46, 30, FUR_LIGHT)
    for px in (366, 382, 398):
        cv.thick_line(px, 612, px, 628, 3, FUR_DARK)
    for px in (502, 518, 534):
        cv.thick_line(px, 612, px, 628, 3, FUR_DARK)

    # --- face: big eyes, nose, mouth, blush, whiskers ---
    for ex in (392, 508):
        cv.ellipse(ex, 452, 31, 39, EYE_WHITE)
        cv.circle(ex, 458, 17, IRIS)
        cv.circle(ex - 6, 444, 6, EYE_WHITE)
        cv.circle(ex + 6, 466, 3, EYE_WHITE)
    # nose: wide, flat, rounded triangle + philtrum + curved mouth
    cv.polygon([(433, 503), (467, 503), (450, 524)], NOSE)
    cv.circle(441, 505, 6, NOSE)
    cv.circle(459, 505, 6, NOSE)
    cv.circle(450, 520, 6, NOSE)
    cv.thick_line(450, 526, 450, 536, 4, (122, 74, 40))
    cv.thick_line(450, 536, 440, 546, 4, (122, 74, 40))
    cv.thick_line(440, 546, 430, 544, 4, (122, 74, 40))
    cv.thick_line(450, 536, 460, 546, 4, (122, 74, 40))
    cv.thick_line(460, 546, 470, 544, 4, (122, 74, 40))
    # blush
    cv.blend_ellipse(348, 528, 26, 16, BLUSH, 0.5)
    cv.blend_ellipse(552, 528, 26, 16, BLUSH, 0.5)
    # whiskers
    for (sx, sy, tx, ty) in ((352, 500, 268, 478), (352, 516, 266, 516),
                             (352, 532, 272, 554),
                             (548, 500, 632, 478), (548, 516, 634, 516),
                             (548, 532, 628, 554)):
        cv.thick_line(sx, sy, tx, ty, 3, WHISKER)

    # --- floating hearts ---
    cv.heart(700, 300, 16, HEART)
    cv.heart(758, 238, 12, HEART)
    cv.heart(636, 214, 11, HEART)

    # --- speech bubble: "MEOW!" ---
    cv.rounded_rect(612, 78, 848, 188, 26, BUBBLE_EDGE)
    cv.rounded_rect(616, 82, 844, 184, 22, BUBBLE)
    cv.polygon([(700, 184), (664, 248), (736, 184)], BUBBLE_EDGE)
    cv.polygon([(704, 184), (672, 240), (730, 184)], BUBBLE)
    draw_text(cv, "MEOW!", 730, 134, 6, TEXT)

    return cv


# -------------------------------------------------------------- png encode --
def png_bytes(cv):
    raw = b"".join(b"\x00" + bytes(row) for row in cv.rows)

    def chunk(kind, data):
        c = struct.pack(">I", len(data)) + kind + data
        return c + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", cv.w, cv.h, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 6))
            + chunk(b"IEND", b""))


# ------------------------------------------------------------------- main ---
def main():
    outdir = os.environ.get("OUTPUT_DIR", "/output")
    os.makedirs(outdir, exist_ok=True)
    # Empty the output directory's CONTENTS only -- never remove the
    # directory itself (the grader mounts it read-only for uid nobody).
    for name in os.listdir(outdir):
        path = os.path.join(outdir, name)
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.remove(path)

    data = png_bytes(draw_scene())
    out_path = os.path.join(outdir, "entry.png")
    with open(out_path, "wb") as f:
        f.write(data)
    print(f"wrote {out_path}: {len(data)} bytes, {W}x{H}")


if __name__ == "__main__":
    main()
