#!/usr/bin/env python3
"""Cutest Kitten Picture Showdown — make.fun entry.

Draws an original fluffy kitten portrait procedurally (no image files,
no libraries, pure Python stdlib) and writes it to /output/entry.png.

A software scanline rasterizer: every shape is filled row by row with
C-speed bytearray slice assignments, so the whole 1024x1024 picture
renders in a couple of seconds. The PNG is encoded by hand with zlib.
"""

import math
import os
import struct
import zlib

W = H = 1024


# ---------------------------------------------------------------- rasterizer

class Canvas:
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 3)

    def _span(self, y, x0, x1, color):
        """Fill pixels [x0, x1) on row y with one solid color (clipped)."""
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w, x1)
        if x1 <= x0:
            return
        i = (y * self.w + x0) * 3
        self.px[i:i + (x1 - x0) * 3] = bytes(color) * (x1 - x0)

    def vgrad(self, c_top, c_bot):
        """Vertical gradient over the whole canvas."""
        for y in range(self.h):
            t = y / (self.h - 1)
            c = tuple(round(c_top[i] + (c_bot[i] - c_top[i]) * t)
                      for i in range(3))
            self._span(y, 0, self.w, c)

    def ellipse(self, cx, cy, rx, ry, color):
        for y in range(max(0, cy - ry), min(self.h, cy + ry + 1)):
            dy = (y - cy) / ry
            dx = rx * math.sqrt(max(0.0, 1.0 - dy * dy))
            self._span(y, int(cx - dx), int(cx + dx) + 1, color)

    def circle(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def ring(self, cx, cy, r0, r1, color):
        """Soft disc: several concentric circles fading toward the edge."""
        steps = 6
        for i in range(steps, 0, -1):
            self.circle(cx, cy, int(r0 + (r1 - r0) * i / steps), color)

    def glow(self, cx, cy, rx, ry, color, steps=24):
        """Big soft glow: concentric ellipses shrinking to the centre."""
        for i in range(steps, 0, -1):
            t = i / steps
            self.ellipse(cx, cy, int(rx * t), int(ry * t), color)

    def polygon(self, pts, color):
        ys = [p[1] for p in pts]
        y0 = max(0, min(ys))
        y1 = min(self.h - 1, max(ys))
        n = len(pts)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, y1p = pts[i]
                x2, y2p = pts[(i + 1) % n]
                if (y1p <= y < y2p) or (y2p <= y < y1p):
                    xs.append(x1 + (y - y1p) * (x2 - x1) / (y2p - y1p))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(y, int(xs[i]), int(xs[i + 1]) + 1, color)

    def rrect(self, x0, y0, x1, y1, r, color):
        # body rows
        for y in range(y0 + r, y1 - r + 1):
            self._span(y, x0, x1, color)
        # top / bottom caps
        for y in range(y0, y0 + r):
            t = (y - y0) / max(1, r)
            dx = r * math.sqrt(max(0.0, 1.0 - (1 - t) ** 2))
            self._span(y, int(x0 + r - dx), int(x1 - r + dx) + 1, color)
        for y in range(y1 - r + 1, y1 + 1):
            t = (y1 - y) / max(1, r)
            dx = r * math.sqrt(max(0.0, 1.0 - (1 - t) ** 2))
            self._span(y, int(x0 + r - dx), int(x1 - r + dx) + 1, color)
        # corner discs
        self.circle(x0 + r, y0 + r, r, color)
        self.circle(x1 - r, y0 + r, r, color)
        self.circle(x0 + r, y1 - r, r, color)
        self.circle(x1 - r, y1 - r, r, color)

    def dot(self, x, y, r, color):
        self.circle(int(x), int(y), int(r), color)

    def thick_line(self, x0, y0, x1, y1, w, color):
        n = int(math.hypot(x1 - x0, y1 - y0)) + 1
        r = max(1, w // 2)
        for i in range(n + 1):
            t = i / max(1, n)
            self.circle(round(x0 + (x1 - x0) * t),
                        round(y0 + (y1 - y0) * t), r, color)

    def curve(self, pts, w, color):
        for a, b in zip(pts, pts[1:]):
            self.thick_line(a[0], a[1], b[0], b[1], w, color)

    def bezier(self, p0, p1, p2, w, color, steps=24):
        pts = []
        for i in range(steps + 1):
            t = i / steps
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
            pts.append((x, y))
        self.curve(pts, w, color)


# ---------------------------------------------------------------- PNG writer

def write_png(path, w, h, px):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)  # filter: None
        raw += px[y * stride:(y + 1) * stride]
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", ihdr))
        f.write(chunk(b"IDAT", zlib.compress(bytes(raw), 6)))
        f.write(chunk(b"IEND", b""))


# ---------------------------------------------------------------- the kitten

CREAM = (255, 241, 220)
CREAM_D = (251, 227, 200)
ORANGE = (240, 163, 94)
ORANGE_D = (217, 123, 46)
PINK = (242, 125, 141)
PINK_SOFT = (255, 179, 167)
BROWN = (122, 74, 43)
DARK = (38, 34, 31)
AMBER = (232, 150, 60)
CORAL = (242, 112, 92)
CORAL_D = (206, 74, 56)


def draw(c):
    # --- warm background ---
    c.vgrad((255, 238, 214), (255, 211, 172))
    # soft pastel bokeh dots
    for (x, y, r, col) in [(120, 700, 26, (255, 227, 194)),
                           (920, 470, 20, (255, 217, 232)),
                           (180, 300, 16, (216, 240, 228)),
                           (880, 760, 24, (230, 222, 255)),
                           (90, 180, 14, (255, 217, 232)),
                           (940, 220, 15, (216, 240, 228))]:
        c.circle(x, y, r, col)
    # rug
    c.ellipse(512, 935, 430, 82, (243, 191, 169))
    c.ellipse(512, 935, 360, 62, (248, 210, 192))

    # --- body ---
    c.ellipse(512, 885, 285, 130, CREAM)

    # --- ears (behind the face): cream, orange tip, pink inner ---
    c.polygon([(330, 265), (398, 100), (482, 252)], CREAM)
    c.polygon([(694, 265), (626, 100), (542, 252)], CREAM)
    c.polygon([(382, 145), (398, 100), (414, 145)], ORANGE)
    c.polygon([(642, 145), (626, 100), (610, 145)], ORANGE)
    c.polygon([(368, 235), (400, 150), (452, 232)], (255, 183, 192))
    c.polygon([(656, 235), (624, 150), (572, 232)], (255, 183, 192))

    # --- face ---
    c.circle(512, 470, 300, CREAM)
    # cheek tufts
    c.polygon([(222, 455), (272, 440), (258, 505)], ORANGE)
    c.polygon([(802, 455), (752, 440), (766, 505)], ORANGE)
    # forehead tabby stripes
    c.rrect(498, 232, 526, 296, 12, ORANGE)
    c.rrect(438, 240, 462, 296, 11, ORANGE)
    c.rrect(562, 240, 586, 296, 11, ORANGE)

    # --- pink bow on the left ear ---
    c.polygon([(412, 200), (356, 172), (356, 232)], PINK)
    c.polygon([(412, 200), (468, 172), (468, 232)], PINK)
    c.circle(412, 201, 13, (226, 92, 110))

    # --- big glossy eyes ---
    for (ex, mx) in [(395, 1), (629, -1)]:
        c.circle(ex, 445, 57, BROWN)
        c.circle(ex, 445, 50, AMBER)
        c.circle(ex, 448, 28, DARK)
        c.circle(ex - 15 * mx, 426, 13, (255, 255, 255))
        c.circle(ex + 13 * mx, 462, 5, (255, 255, 255))
        # lashes
        for k, (dx, dy) in enumerate([(-30, -42), (-8, -52), (16, -48)]):
            c.thick_line(ex + dx * mx, 445 + dy, ex + (dx + 10 * mx) * mx,
                         445 + dy - 16, 5, BROWN)

    # --- nose + mouth ---
    c.polygon([(488, 532), (536, 532), (512, 562)], PINK)
    c.circle(512, 556, 8, PINK)
    c.circle(505, 540, 4, (255, 214, 218))
    c.bezier((512, 564), (500, 582), (472, 592), 5, BROWN)
    c.bezier((512, 564), (524, 582), (552, 592), 5, BROWN)

    # --- whiskers ---
    for (x0, y0, x1, y1) in [(330, 520, 178, 498), (322, 556, 168, 552),
                             (336, 592, 186, 612)]:
        c.thick_line(x0, y0, x1, y1, 3, (196, 154, 132))
    for (x0, y0, x1, y1) in [(694, 520, 846, 498), (702, 556, 856, 552),
                             (688, 592, 838, 612)]:
        c.thick_line(x0, y0, x1, y1, 3, (196, 154, 132))

    # --- blush ---
    c.ellipse(338, 578, 44, 26, PINK_SOFT)
    c.ellipse(686, 578, 44, 26, PINK_SOFT)

    # --- yarn ball + loose thread to the paw ---
    c.circle(800, 862, 88, CORAL)
    c.bezier((722, 830), (770, 798), (830, 812), 4, CORAL_D)
    c.bezier((716, 880), (780, 858), (872, 884), 4, CORAL_D)
    c.bezier((740, 930), (800, 904), (868, 920), 4, CORAL_D)
    c.bezier((722, 828), (688, 800), (662, 822), 4, CORAL_D)
    c.bezier((662, 822), (650, 832), (642, 840), 4, CORAL_D)

    # --- front paws with toe beans ---
    for px in (420, 604):
        c.ellipse(px, 884, 72, 46, CREAM_D)
        for (bx, by) in [(px - 30, 852), (px, 844), (px + 30, 852)]:
            c.ellipse(bx, by, 11, 14, PINK_SOFT)
        c.ellipse(px, 884, 20, 13, PINK_SOFT)

    # --- little flowers ---
    for (fx, fy, petal) in [(140, 140, (255, 158, 187)),
                            (884, 150, (201, 184, 255))]:
        for k in range(5):
            a = -math.pi / 2 + k * 2 * math.pi / 5
            c.circle(int(fx + 20 * math.cos(a)), int(fy + 20 * math.sin(a)),
                     15, petal)
        c.circle(fx, fy, 11, (255, 209, 102))


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    c = Canvas(W, H)
    draw(c)
    path = os.path.join(out_dir, "entry.png")
    write_png(path, W, H, c.px)
    print("wrote", path, os.path.getsize(path), "bytes")


if __name__ == "__main__":
    main()
