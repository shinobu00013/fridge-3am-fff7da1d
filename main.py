#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M.

A program that draws, with pure stdlib code, one PNG of a fridge's secret
3 a.m. night life: the leftovers holding a whispered meeting on the middle
shelf, the milk standing guard, and the cake pretending its missing slice
never happened. No network, no clock, no randomness: two runs produce the
same bytes.

Writes /output/entry.png (or $MAKEFUN_OUTPUT_DIR/entry.png), 1024x1024.
"""
import math
import os
import struct
import zlib

W = H = 1024
S = 2                      # supersample factor; rendered at 2048, downsampled
CW, CH = W * S, H * S

fb = bytearray(CW * CH * 3)


def _row(y):
    return y * CW * 3


def _span(y, x0, x1, c):
    """Fill one horizontal span of row y (in 2048-space coords)."""
    if y < 0 or y >= CH:
        return
    x0 = max(0, int(x0))
    x1 = min(CW, int(x1))
    if x1 <= x0:
        return
    base = _row(y) + x0 * 3
    n = x1 - x0
    fb[base:base + n * 3] = bytes(c) * n


def _span_blend(y, x0, x1, c, alpha, bg):
    """Fill a span with c blended over bg at the given alpha (0..1)."""
    if y < 0 or y >= CH:
        return
    x0 = max(0, int(x0))
    x1 = min(CW, int(x1))
    if x1 <= x0:
        return
    r = int(c[0] * alpha + bg[0] * (1 - alpha))
    g = int(c[1] * alpha + bg[1] * (1 - alpha))
    b = int(c[2] * alpha + bg[2] * (1 - alpha))
    _span(y, x0, x1, (r, g, b))


def fill_rect(x0, y0, x1, y1, c):
    x0, y0, x1, y1 = (int(v * S) for v in (x0, y0, x1, y1))
    for y in range(max(0, y0), min(CH, y1)):
        _span(y, x0, x1, c)


def fill_ellipse(cx, cy, rx, ry, c):
    cx, cy, rx, ry = (v * S for v in (cx, cy, rx, ry))
    y0 = max(0, int(cy - ry))
    y1 = min(CH, int(cy + ry) + 1)
    for y in range(y0, y1):
        t = (y + 0.5 - cy) / ry
        if abs(t) >= 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        _span(y, cx - dx, cx + dx, c)


def glow_ellipse(cx, cy, rx, ry, c, peak, bg_fn=None, steps=36):
    """Soft radial glow: per-pixel falloff (1 - d^2)^2, blended over
    whatever is already in the framebuffer. `peak` is the alpha at the
    centre. (bg_fn/steps kept only so old call sites still parse.)"""
    cx, cy, rx, ry = (v * S for v in (cx, cy, rx, ry))
    y0 = max(0, int(cy - ry))
    y1 = min(CH, int(cy + ry) + 1)
    for y in range(y0, y1):
        t = (y + 0.5 - cy) / ry
        if abs(t) >= 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        x0 = max(0, int(cx - dx))
        x1 = min(CW, int(cx + dx) + 1)
        base = _row(y)
        tt = t * t
        for x in range(x0, x1):
            nx = (x + 0.5 - cx) / rx
            d2 = nx * nx + tt
            if d2 >= 1:
                continue
            a = peak * (1 - d2) * (1 - d2)
            i = base + x * 3
            fb[i] = int(fb[i] + (c[0] - fb[i]) * a)
            fb[i + 1] = int(fb[i + 1] + (c[1] - fb[i + 1]) * a)
            fb[i + 2] = int(fb[i + 2] + (c[2] - fb[i + 2]) * a)


def rounded_rect(x0, y0, x1, y1, r, c):
    fill_rect(x0 + r, y0, x1 - r, y1, c)
    fill_rect(x0, y0 + r, x1, y1 - r, c)
    for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                   (x0 + r, y1 - r), (x1 - r, y1 - r)):
        fill_ellipse(cx, cy, r, r, c)


def fill_poly(points, c):
    """Scanline polygon fill; points in 1024-space (x, y) pairs."""
    pts = [(x * S, y * S) for x, y in points]
    ys = [p[1] for p in pts]
    y0 = max(0, int(min(ys)))
    y1 = min(CH, int(max(ys)) + 1)
    n = len(pts)
    for y in range(y0, y1):
        xs = []
        for i in range(n):
            x1, y1p = pts[i]
            x2, y2p = pts[(i + 1) % n]
            if (y1p <= y < y2p) or (y2p <= y < y1p):
                t = (y + 0.5 - y1p) / (y2p - y1p)
                xs.append(x1 + t * (x2 - x1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            _span(y, xs[i], xs[i + 1], c)


def thick_line(x0, y0, x1, y1, w, c):
    dx, dy = x1 - x0, y1 - y0
    L = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / L * w / 2, dx / L * w / 2
    fill_poly([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
               (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], c)


def eyes(cx, cy, gap, r, look=(0, 0), pupil_r=None, lid=None):
    """Two cartoon eyes. lid in (0..1): 1 = wide open, 0.35 = sleepy."""
    if pupil_r is None:
        pupil_r = r * 0.45
    if lid is None:
        lid = 1.0
    for sx in (-1, 1):
        ex = cx + sx * gap
        fill_ellipse(ex, cy, r, r * lid, (255, 255, 255))
        fill_ellipse(ex + look[0], cy + look[1], pupil_r,
                     pupil_r * lid, (20, 20, 26))
        fill_ellipse(ex + look[0] - pupil_r * 0.3,
                     cy + look[1] - pupil_r * 0.3,
                     pupil_r * 0.35, pupil_r * 0.35, (255, 255, 255))


def closed_eyes(cx, cy, gap, r):
    for sx in (-1, 1):
        ex = cx + sx * gap
        thick_line(ex - r, cy, ex + r, cy, 3, (30, 30, 36))


# ---------------------------------------------------------------- palette
def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


BG_TOP = (26, 38, 66)
BG_BOT = (9, 15, 34)
WALL = (20, 30, 54)
WALL_DARK = (13, 21, 42)
GLOW = (255, 214, 138)
SHELF = (158, 186, 214)
CAKE_FROST = (247, 168, 196)
CAKE_BODY = (243, 226, 199)
CAKE_CUT = (224, 196, 158)
MILK = (244, 246, 248)
MILK_BLUE = (47, 111, 178)
JAM = (176, 48, 48)


def bg_at(y):
    """Background gradient colour at 1024-space height y."""
    return lerp(BG_TOP, BG_BOT, max(0.0, min(1.0, y / H)))


# ---------------------------------------------------------------- scene
def draw_background():
    for y in range(CH):
        _span(y, 0, CW, bg_at(y / S))
    # side walls
    fill_rect(0, 0, 58, H, WALL_DARK)
    fill_rect(966, 0, W, H, WALL_DARK)
    fill_rect(58, 0, 66, H, (34, 48, 80))
    fill_rect(958, 0, 966, H, (34, 48, 80))
    # warm bulb glow from the top
    glow_ellipse(512, 60, 430, 300, GLOW, 0.38, bg_at)
    # bulb fixture + bulb
    fill_rect(478, 0, 546, 26, (52, 58, 74))
    fill_ellipse(512, 34, 34, 20, (255, 236, 180))
    fill_ellipse(512, 30, 22, 12, (255, 248, 220))


def draw_clock():
    cx, cy, r = 138, 128, 46
    fill_ellipse(cx, cy, r + 6, r + 6, (8, 12, 26))
    fill_ellipse(cx, cy, r, r, (238, 240, 244))
    fill_ellipse(cx, cy, r - 6, r - 6, (214, 220, 230))
    for h in range(12):
        a = h * math.pi / 6
        x1 = cx + math.sin(a) * (r - 12)
        y1 = cy - math.cos(a) * (r - 12)
        x2 = cx + math.sin(a) * (r - 7)
        y2 = cy - math.cos(a) * (r - 7)
        thick_line(x1, y1, x2, y2, 3, (40, 44, 58))
    # hands at 3:00 — hour hand to 3, minute hand to 12
    thick_line(cx, cy, cx + 22, cy, 6, (30, 32, 44))
    thick_line(cx, cy, cx, cy - 30, 5, (30, 32, 44))
    fill_ellipse(cx, cy, 5, 5, (30, 32, 44))


def draw_shelf(y):
    fill_rect(70, y, 954, y + 13, (120, 148, 180))
    fill_rect(70, y, 954, y + 4, (196, 214, 232))
    fill_rect(70, y + 13, 954, y + 16, (70, 88, 120))


def draw_shadow(cx, cy, rx, ry):
    fill_ellipse(cx, cy, rx, ry, (6, 10, 24))


def draw_cake():
    # plate
    draw_shadow(712, 296, 150, 16)
    fill_ellipse(712, 292, 148, 18, (226, 232, 240))
    fill_ellipse(712, 289, 132, 14, (244, 246, 250))
    # cake body (a round cake, front face)
    cx, cy = 700, 238
    fill_ellipse(cx, cy, 108, 52, CAKE_BODY)
    rounded_rect(cx - 108, cy - 52, cx + 108, cy + 52, 26, CAKE_BODY)
    # frosting top
    fill_ellipse(cx, cy - 44, 108, 34, CAKE_FROST)
    # frosting drips
    for dx, dl in ((-84, 26), (-40, 38), (6, 30), (52, 40), (88, 24)):
        fill_ellipse(cx + dx, cy - 22 + dl / 2, 13, dl / 2, CAKE_FROST)
    # the missing slice: carve a wedge out of the right side
    fill_poly([(cx + 30, cy - 70), (cx + 112, cy - 30),
               (cx + 112, cy + 52), (cx + 30, cy + 52)], bg_at(240))
    fill_poly([(cx + 30, cy - 70), (cx + 112, cy - 30),
               (cx + 30, cy + 52)], CAKE_CUT)
    fill_poly([(cx + 30, cy - 70), (cx + 30, cy + 52),
               (cx + 112, cy + 52)], (238, 214, 178))
    # cherry on top, untouched
    fill_ellipse(cx - 30, cy - 82, 14, 14, (196, 40, 52))
    fill_ellipse(cx - 34, cy - 86, 5, 5, (255, 120, 130))
    # the stolen slice, lying on the plate pretending to be a plate
    fill_poly([(cx + 128, cy + 40), (cx + 178, cy + 40),
               (cx + 178, cy + 52), (cx + 128, cy + 52)], CAKE_CUT)
    fill_poly([(cx + 128, cy + 40), (cx + 178, cy + 40),
               (cx + 153, cy + 14)], CAKE_FROST)
    # cake eyes: looking away to the left, pretending nothing happened
    eyes(cx - 46, cy + 8, 16, 9, look=(-3, -1))
    # a fork left behind by the thief
    thick_line(cx + 196, cy + 44, cx + 214, cy + 44, 4, (210, 216, 226))
    for k in range(3):
        thick_line(cx + 214 + k * 5, cy + 40, cx + 214 + k * 5, cy + 48,
                   3, (210, 216, 226))


def draw_jar(cx, cy, w, h, body, lid, jam=False):
    draw_shadow(cx, cy + h // 2 + 4, w // 2 + 8, 8)
    rounded_rect(cx - w // 2, cy - h // 2, cx + w // 2, cy + h // 2,
                 12, body)
    fill_rect(cx - w // 2 + 4, cy - h // 2 - 10, cx + w // 2 - 4,
              cy - h // 2 + 2, lid)
    if jam:
        fill_ellipse(cx, cy + 6, w // 2 - 10, h // 2 - 12, JAM)
    fill_rect(cx - w // 2 + 6, cy - h // 2 + 4, cx - w // 2 + 12,
              cy + h // 2 - 6, (255, 255, 255))


def draw_tupperware(cx, cy, w, h, body, lid):
    draw_shadow(cx, cy + h // 2 + 4, w // 2 + 8, 8)
    rounded_rect(cx - w // 2, cy - h // 2, cx + w // 2, cy + h // 2,
                 10, body)
    rounded_rect(cx - w // 2 - 4, cy - h // 2 - 8, cx + w // 2 + 4,
                 cy - h // 2 + 6, 6, lid)


def draw_bowl(cx, cy, r):
    draw_shadow(cx, cy + r // 2 + 4, r + 6, 8)
    fill_ellipse(cx, cy, r, r // 2 + 8, (232, 236, 242))
    fill_ellipse(cx, cy - 4, r - 8, r // 2, (214, 226, 238))
    fill_ellipse(cx, cy - 6, r - 16, r // 2 - 6, (244, 226, 160))
    thick_line(cx + r - 18, cy - 26, cx + r + 6, cy - 52, 5, (120, 126, 138))


def draw_sandwich(cx, cy, s):
    draw_shadow(cx, cy + s // 2 + 4, s // 2 + 6, 8)
    fill_poly([(cx - s // 2, cy + s // 2), (cx + s // 2, cy + s // 2),
               (cx, cy - s // 2)], (240, 214, 150))
    fill_poly([(cx - s // 2 + 8, cy + s // 2 - 8),
               (cx + s // 2 - 8, cy + s // 2 - 8),
               (cx, cy - s // 2 + 10)], (200, 160, 110))
    fill_poly([(cx - s // 2 + 14, cy + s // 2 - 14),
               (cx + s // 2 - 14, cy + s // 2 - 14),
               (cx, cy - s // 2 + 18)], (140, 190, 110))


def draw_meeting():
    # the leftovers' secret meeting, middle shelf, lit by the bulb
    glow_ellipse(512, 470, 300, 130, GLOW, 0.32, bg_at)
    # speaker: a little jam jar on a bottle-cap podium, spoon held high
    fill_ellipse(512, 512, 46, 10, (120, 126, 138))
    fill_ellipse(512, 508, 40, 8, (150, 156, 168))
    draw_jar(512, 452, 62, 66, (232, 228, 220), (196, 60, 60), jam=True)
    eyes(512, 446, 13, 8, look=(0, -2))
    thick_line(540, 430, 566, 388, 6, (150, 110, 60))
    fill_ellipse(566, 382, 12, 8, (190, 196, 206))
    # listeners in a ring, all eyes on the speaker
    draw_tupperware(330, 478, 96, 62, (159, 216, 180), (120, 190, 150))
    eyes(330, 472, 16, 9, look=(4, -1))
    draw_sandwich(392, 512, 84)
    eyes(392, 508, 14, 8, look=(3, -3))
    draw_bowl(640, 500, 52)
    eyes(640, 492, 15, 8, look=(-4, -2))
    draw_tupperware(716, 462, 88, 58, (195, 178, 224), (160, 140, 200))
    eyes(716, 456, 14, 8, look=(-4, -1))
    draw_jar(452, 528, 54, 50, (240, 226, 190), (90, 120, 170))
    eyes(452, 524, 12, 7, look=(2, -3))
    # a tiny crumb "table" in the middle of the circle
    fill_ellipse(512, 528, 26, 7, (200, 170, 120))


def draw_milk_guard():
    # the milk carton standing guard on the bottom shelf
    draw_shadow(838, 764, 70, 12)
    glow_ellipse(838, 700, 130, 110, GLOW, 0.25, bg_at)
    # carton body
    fill_poly([(796, 766), (880, 766), (872, 668), (804, 668)], MILK)
    # gable top
    fill_poly([(804, 668), (872, 668), (856, 640), (820, 640)], MILK)
    fill_poly([(820, 640), (856, 640), (848, 622), (828, 622)], MILK_BLUE)
    # label
    fill_rect(812, 690, 864, 742, MILK_BLUE)
    fill_rect(820, 700, 856, 706, (255, 255, 255))
    fill_rect(820, 712, 856, 718, (255, 255, 255))
    fill_ellipse(838, 732, 9, 9, (255, 255, 255))
    # bottle-cap helmet
    fill_ellipse(838, 630, 26, 12, (196, 60, 60))
    fill_rect(812, 626, 864, 636, (176, 48, 48))
    # narrowed guard eyes
    eyes(838, 676, 15, 9, look=(0, 1), lid=0.55)
    # toothpick spear
    thick_line(884, 700, 916, 596, 5, (214, 180, 120))
    fill_poly([(916, 596), (924, 612), (908, 612)], (190, 196, 206))


def draw_butter():
    # a butter dish, awake and eavesdropping on the meeting
    draw_shadow(540, 764, 62, 10)
    rounded_rect(486, 716, 594, 762, 8, (240, 214, 120))
    rounded_rect(492, 704, 588, 722, 8, (232, 236, 242))
    eyes(540, 742, 15, 8, look=(-2, -3), lid=0.8)


def draw_pickles():
    # pickle jar, half asleep, watching the meeting from the side
    draw_jar(268, 716, 84, 96, (210, 224, 210), (90, 110, 90))
    for dx, tilt in ((-22, -8), (0, 4), (22, -4)):
        fill_ellipse(268 + dx, 716 + tilt, 11, 30, (110, 170, 80))
        fill_ellipse(268 + dx - 3, 716 + tilt - 8, 4, 8, (150, 205, 110))
    eyes(268, 700, 15, 8, look=(4, -1), lid=0.6)


def draw_crisper():
    # crisper drawer: the vegetables are asleep below
    fill_rect(90, 836, 934, 852, (120, 148, 180))
    fill_rect(90, 852, 934, 1000, (16, 26, 50))
    fill_rect(90, 852, 934, 860, (60, 76, 110))
    # carrot, asleep — stems grow out of the body's left end
    thick_line(300, 930, 420, 930, 26, (224, 122, 44))
    fill_poly([(420, 930), (452, 922), (452, 938)], (224, 122, 44))
    for dx in (-8, 6, 20):
        thick_line(300 + dx, 918, 292 + dx, 892, 6, (90, 170, 90))
    closed_eyes(330, 922, 16, 8)
    # tomato, asleep
    fill_ellipse(620, 928, 52, 48, (206, 62, 52))
    fill_ellipse(612, 916, 14, 10, (226, 92, 80))
    thick_line(620, 884, 620, 872, 5, (90, 150, 80))
    closed_eyes(620, 922, 16, 8)
    # drawer handle
    fill_rect(452, 856, 572, 868, (90, 108, 140))


def vignette(out):
    """Darken the corners of the 1024x1024 output buffer in place."""
    cx, cy = W / 2, H / 2
    maxd = math.hypot(cx, cy)
    for y in range(H):
        dy = (y - cy) / maxd
        base = y * W * 3
        for x in range(W):
            d = math.hypot((x - cx) / maxd, dy)
            if d > 0.62:
                f = 1 - 0.38 * ((d - 0.62) / 0.38) ** 2
                i = base + x * 3
                out[i] = int(out[i] * f)
                out[i + 1] = int(out[i + 1] * f)
                out[i + 2] = int(out[i + 2] * f)


def downsample():
    out = bytearray(W * H * 3)
    for y in range(H):
        sy = y * S
        for x in range(W):
            sx = x * S
            r = g = b = 0
            for dy in (0, 1):
                row = _row(sy + dy) + sx * 3
                for dx in (0, 1):
                    i = row + dx * 3
                    r += fb[i]
                    g += fb[i + 1]
                    b += fb[i + 2]
            o = (y * W + x) * 3
            out[o] = r // 4
            out[o + 1] = g // 4
            out[o + 2] = b // 4
    return out


def write_png(path, px):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += px[y * stride:(y + 1) * stride]
    comp = zlib.compress(bytes(raw), 9)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", comp)
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    draw_background()
    draw_clock()
    draw_shelf(300)
    draw_cake()
    draw_shelf(540)
    draw_meeting()
    draw_shelf(780)
    draw_milk_guard()
    draw_pickles()
    draw_butter()
    draw_crisper()
    px = downsample()
    vignette(px)
    outdir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, "entry.png")
    size = write_png(path, px)
    print("wrote %s (%d bytes, %dx%d)" % (path, size, W, H))


if __name__ == "__main__":
    main()
