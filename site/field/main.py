import asyncio
import math
import os
import random
import sys
import time
from pathlib import Path

import pygame

WEB = sys.platform == "emscripten"
if WEB:
    import platform

TAU = math.pi * 2
LOOP = 20.0
BEAT = TAU / LOOP
SKY_CYCLE = 22.0
BLUE_MAX = 0.1        # 0 = the sky stays purple the whole time. Raise towards 1.0 to let it drift to dark blue and back.

STARS = [
    (0.0, 0.10, 0.05, 1.0),
    (4.5, 0.03, 0.17, 0.8),
    (8.2, 0.20, 0.03, 0.9),
    (12.0, 0.06, 0.10, 1.0),
    (15.5, 0.74, 0.03, 0.7),
]
T_MOON = (1.0, 3.0)
T_FLIES = (5.5, 18.1)
T_CLOSE = (13.5, 16.5)

DRIFT = 0.28
STRIP = DRIFT * LOOP
EYE = 1.10
FOCAL = 1.05
HORIZON = 0.50
NEAR = 0.8
MOON_AT, MOON_R = (0.68, 0.20), 0.030

# Sky and cloud palettes interpolated smoothly between purple and dark blue
PURPLE_ZENITH, PURPLE_SKYLINE, PURPLE_HAZE = (46, 20, 112), (176, 96, 214), (204, 128, 224)
PURPLE_CLOUD_DARK, PURPLE_CLOUD_LIT = (34, 14, 76), (206, 150, 250)

BLUE_ZENITH, BLUE_SKYLINE, BLUE_HAZE = (8, 18, 56), (22, 54, 122), (36, 78, 152)
BLUE_CLOUD_DARK, BLUE_CLOUD_LIT = (10, 22, 62), (76, 134, 224)

MOON = (236, 244, 255)
TREES = (14, 8, 36)
FIELD_FAR, FIELD_NEAR, FIELD_MOON = (52, 54, 104), (20, 62, 48), (28, 70, 74)
GUST = (70, 150, 120)
BLADE_DARK, BLADE_LIGHT = (16, 70, 44), (70, 170, 110)
PETAL_DUSK, PETAL_MOON, PETAL_FAR = (150, 178, 238), (240, 246, 255), (84, 118, 170)
HEART = (232, 190, 60)
FIREFLY = (214, 255, 120)
DIM, ACCENT, SIGN = (150, 170, 214), (255, 214, 120), (226, 234, 255)

POOLS = ["1il!;:", "rtfjcvxz=+", "aeoun0{}[]<>", "08B$#&%Q"]
SKY_POOL = " .  ' . : .  "
GRASS_POOLS = [".,'` .,' `,.", ",;:'\"!;,:i!'", "il|!/|li/|!/", "vyYwVWvYywWV"]
FLOWER_POOL = "*o*@*0*#*8*&"
TREE_TOP, TREE_BODY = "A", "#"

GROUND = 0.74
INK, INK_CLOUD, INK_GRASS = 0.50, 0.30, 0.36

CLOUD_SCALE = 14.0      # how big the clouds are (smaller number = bigger clouds)
MOTTLE = 5.0            # how fine the patches on the ground are


def clamp01(x):
    if x < 0.0:
        return 0.0
    if x > 1.0:
        return 1.0
    return x


def smooth(x):
    x = clamp01(x)
    return x * x * (3.0 - 2.0 * x)


def lerp(a, b, u):
    return a + (b - a) * u


def lerp_col(c1, c2, u):
    return (
        lerp(c1[0], c2[0], u),
        lerp(c1[1], c2[1], u),
        lerp(c1[2], c2[2], u),
    )


def wind(x, z, t):
    return 0.5 + 0.5 * math.sin(
        0.55 * x
        + 0.35 * z
        - 8.0 * BEAT * t
        + 1.4 * math.sin(0.13 * z + 2.0 * BEAT * t)
        + 0.9 * math.sin(0.21 * x - BEAT * t)
    )


def moonlight(t):
    return float(
        smooth((t - T_MOON[0]) / (T_MOON[1] - T_MOON[0])) * (1.0 - smooth((t - T_CLOSE[0]) / (T_CLOSE[1] - T_CLOSE[0])))
    )


def sky_blue_mix(t):
    # 0 = purple, BLUE_MAX = blue; moves slowly over SKY_CYCLE seconds
    wave = 0.5 - 0.5 * math.cos(TAU * t / SKY_CYCLE)
    return float(smooth(wave)) * BLUE_MAX


def make_noise(n, beta, seed):
    # Tileable periodic wave-sum field mapped uniformly to [0, 1] without numpy
    rng = random.Random(seed)
    freqs = []
    for fy in range(8):
        for fx in range(8):
            if fx == 0 and fy == 0:
                continue
            dist = math.hypot(fx, fy)
            amp = 1.0 / (dist ** beta)
            phase = rng.uniform(0.0, TAU)
            freqs.append((fx, fy, amp, phase))

    vals = []
    for y in range(n):
        vy = TAU * y / n
        for x in range(n):
            ux = TAU * x / n
            s = 0.0
            for fx, fy, amp, phase in freqs:
                s += amp * math.sin(fx * ux + fy * vy + phase)
            vals.append(s)

    order = sorted(range(len(vals)), key=vals.__getitem__)
    grid = [[0.0] * n for _ in range(n)]
    denom = max(1, len(vals) - 1)
    for rank_i, flat_idx in enumerate(order):
        gy, gx = divmod(flat_idx, n)
        grid[gy][gx] = rank_i / denom
    return grid


TILE = 64
MASK = TILE - 1
NOISE_A, NOISE_B = make_noise(TILE, 1.75, 4), make_noise(TILE, 1.55, 9)


def tex_pt(noise, u, v):
    return noise[int(v) & MASK][int(u) & MASK]


N_DAISIES, DAISY_TILES, DAISY_HALF = 550, 6, 20.0
N_BLADES, BLADE_TILES, BLADE_HALF = 1600, 3, 10.0
N_PETALS, N_FACES = 13, 6
DAISY_SIZES = [5.0 * (1.15 ** k) for k in range(27)]


def make_field():
    rng = random.Random(11)
    d = {
        "x": [rng.uniform(-DAISY_HALF, DAISY_HALF) for _ in range(N_DAISIES)],
        "z": [rng.uniform(0.0, STRIP) for _ in range(N_DAISIES)],
        "tall": [rng.uniform(0.38, 0.70) for _ in range(N_DAISIES)],
        "size": [rng.uniform(0.050, 0.085) for _ in range(N_DAISIES)],
        "rank": [rng.random() for _ in range(N_DAISIES)],
        "face": [rng.randrange(N_FACES) for _ in range(N_DAISIES)],
        "seed": [rng.uniform(0.0, TAU) for _ in range(N_DAISIES)],
    }
    b = {
        "x": [rng.uniform(-BLADE_HALF, BLADE_HALF) for _ in range(N_BLADES)],
        "z": [rng.uniform(0.0, STRIP) for _ in range(N_BLADES)],
        "tall": [rng.uniform(0.24, 0.60) for _ in range(N_BLADES)],
        "lean": [rng.gauss(0.0, 0.10) for _ in range(N_BLADES)],
        "rank": [rng.random() for _ in range(N_BLADES)],
        "tone": [rng.random() for _ in range(N_BLADES)],
        "seed": [rng.uniform(0.0, TAU) for _ in range(N_BLADES)],
    }
    return d, b


DAISY, BLADE = make_field()

N_FLIES = 28
frng = random.Random(3)
FLY = [[frng.random() for _ in range(7)] for _ in range(N_FLIES)]

TITLE = "JUSTMISHCHIEF"
CW, CH, FONT_PX = 8, 12, 13
COLS, ROWS = 84, 70
W, H = COLS * CW, ROWS * CH
MONO = "consolas,menlo,dejavusansmono,couriernew,monospace"
FONT_FILE = "mono.ttf"
HINT = "Space/tap pause \u00b7 R restart \u00b7 S screenshot \u00b7 F fullscreen \u00b7 Esc quit"
if WEB:
    HINT = "Space/tap pause \u00b7 R restart"
THIRD = 6
BUDGET = W * H * 0.70


def _glyph_ok(font):
    # Broken fonts draw the same empty box for every character.
    try:
        a = font.render("A", True, (255, 255, 255))
        b = font.render("i", True, (255, 255, 255))
        if a.get_width() < 2 or b.get_width() < 1:
            return False
        same = a.get_size() == b.get_size() and pygame.image.tostring(a, "RGBA") == pygame.image.tostring(b, "RGBA")
        return not same
    except Exception:
        return False


def load_font(px):
    if os.path.exists(FONT_FILE):
        try:
            f = pygame.font.Font(FONT_FILE, px)
            if _glyph_ok(f):
                return f
        except Exception:
            pass
    if not WEB:
        try:
            f = pygame.font.SysFont(MONO, px)
            if _glyph_ok(f):
                return f
        except Exception:
            pass
    return pygame.font.Font(None, px + 2)


def layout(win_w, win_h):
    aspect = win_w / max(win_h, 1)
    budget = BUDGET * (0.55 if (WEB and min(win_w, win_h) < 700) else 1.0)
    h = (budget / aspect) ** 0.5
    return max(30, int(h * aspect // CW)), max(24, int(h // CH))


def daisy_pictures():
    out = []
    for v in range(N_FACES):
        q, r = 0.50 + 0.42 * v / (N_FACES - 1), 96.0
        big = pygame.Surface((int(2 * r) + 8, int(2 * r * q) + 8), pygame.SRCALPHA)
        cx, cy = big.get_width() / 2, big.get_height() / 2
        pygame.draw.ellipse(big, (150, 162, 204, 255), (cx - 0.80 * r, cy - 0.80 * r * q, 1.60 * r, 1.60 * r * q))
        for n in range(N_PETALS):
            a = 0.37 * v + n * TAU / N_PETALS
            pts = [
                (cx + 0.20 * math.cos(a) * r, cy + 0.20 * math.sin(a) * r * q),
                (cx + 0.66 * math.cos(a - 0.19) * r, cy + 0.66 * math.sin(a - 0.19) * r * q),
                (cx + 0.94 * math.cos(a - 0.11) * r, cy + 0.94 * math.sin(a - 0.11) * r * q),
                (cx + 1.02 * math.cos(a) * r, cy + 1.02 * math.sin(a) * r * q),
                (cx + 0.94 * math.cos(a + 0.11) * r, cy + 0.94 * math.sin(a + 0.11) * r * q),
                (cx + 0.66 * math.cos(a + 0.19) * r, cy + 0.66 * math.sin(a + 0.19) * r * q),
            ]
            col = (255, 255, 255, 255) if n % 2 else (232, 236, 248, 255)
            pygame.draw.polygon(big, col, pts)
        pygame.draw.ellipse(big, (236, 190, 56, 255), (cx - 0.30 * r, cy - 0.30 * r * q, 0.60 * r, 0.60 * r * q))
        pygame.draw.ellipse(big, (255, 226, 120, 255), (cx - 0.17 * r, cy - 0.24 * r * q, 0.26 * r, 0.24 * r * q))
        out.append([
            pygame.transform.smoothscale(
                big,
                (max(3, int(big.get_width() * k / r)), max(3, int(big.get_height() * k / r))),
            )
            for k in DAISY_SIZES
        ])
    return out


_DAISIES = None


def get_daisies():
    global _DAISIES
    if _DAISIES is None:
        _DAISIES = daisy_pictures()
    return _DAISIES


class Renderer:
    def __init__(self, cols=COLS, rows=ROWS, cw=CW, ch=CH, font_px=FONT_PX, hud_px=15, hint=True, lite=False):
        self.lite = lite                                # phones: coarser sky, thinner grass, sky repainted less often
        third = 8 if lite else THIRD
        self.bg_every = 3 if lite else 1
        self.frame = 0
        self.bg_ready = False
        self.cols, self.rows, self.cw, self.ch = cols, rows, cw, ch
        self.w, self.h = w, h = cols * cw, rows * ch
        font = load_font(font_px)
        self.glyph_by_char = {}
        for code in range(33, 127):
            s = pygame.Surface((cw, ch))
            s.fill((0, 0, 0))
            g = font.render(chr(code), True, (255, 255, 255), (0, 0, 0))
            s.blit(g, ((cw - g.get_width()) // 2, (ch - g.get_height()) // 2))
            self.glyph_by_char[chr(code)] = s

        self.scene = pygame.Surface((w, h))
        self.bg = pygame.Surface((w, h))
        self.art = pygame.Surface((w, h))
        self.out = pygame.Surface((w, h))
        hrng = random.Random(1)
        self.hash = [[hrng.randrange(9973) for _ in range(cols)] for _ in range(rows)]
        self.daisies, self.tinted = get_daisies(), {}
        self.heads = []
        self.sparks = []

        # a soft glow, and a hot core, for the fireflies
        halo = pygame.Surface((64, 64))
        for j in range(64):
            for i in range(64):
                d = math.hypot(-1.0 + 2.0 * i / 63.0, -1.0 + 2.0 * j / 63.0)
                v = clamp01(1.0 - d) ** 1.8 * 0.85 + clamp01(1.0 - d / 0.20)
                g = int(clamp01(v) * 255)
                halo.set_at((i, j), (g, g, g))
        self.halo = halo

        self.f = max(FOCAL * h, w)
        self.yh = HORIZON * h
        self.half = w / (2.0 * self.f)
        self.moon = (MOON_AT[0] * w, MOON_AT[1] * h)
        self.tw = max(1, w // third)
        self.th = max(1, h // third)
        self.n_sky = max(1, min(self.th, int(self.yh // third)))
        self.sky_cells = int(math.ceil(self.yh / ch - 0.5))
        self.cell_x = [min(self.tw - 1, max(0, int((c + 0.5) * cw / third))) for c in range(cols)]
        self.cell_y = [min(self.n_sky - 1, max(0, int((r + 0.5) * ch / third))) for r in range(rows)]

        # everything about the sky that does not change from frame to frame
        mx, my = self.moon[0] / third, self.moon[1] / third
        self.moon_r_small = max(0.005, MOON_R * h / third)
        self.sky_static = []
        for ty in range(self.n_sky):
            py = (ty + 0.5) * third
            far = 1.0 / ((self.yh - py) / self.f + 0.035)
            sky_up = clamp01((self.yh - py) / max(self.yh, 1.0))
            v = far * CLOUD_SCALE
            ck = (1.0 - sky_up) ** 1.6
            hz = 0.55 * math.exp(-sky_up * 8.0)
            row = []
            for tx in range(self.tw):
                px = (tx + 0.5) * third
                u = ((px - w / 2.0) / self.f) * far * CLOUD_SCALE
                d_px = math.hypot(tx - mx, ty - my)
                m_dist = d_px / max(1.0, self.th)
                row.append((u, v, math.exp(-((m_dist / 0.13) ** 2)), math.exp(-((m_dist / 0.20) ** 2)),
                            math.exp(-((m_dist / 0.16) ** 2)), ck, hz, d_px))
            self.sky_static.append(row)
        self.ground_static = []
        for ty in range(self.n_sky, self.th):
            py = (ty + 0.5) * third
            zg = min(self.f * EYE / max(py - self.yh, 0.5), 120.0)
            us = [((((tx + 0.5) * third - w / 2.0) / self.f) * zg) * MOTTLE for tx in range(self.tw)]
            self.ground_static.append((zg, math.exp(-zg / 30.0), us))
        self.cover = []
        self.lit = []

        # Build horizon tree silhouette and ASCII cell masks
        trng = random.Random(6)
        xs = list(range(0, w + 4, 4))
        tops = []
        for x in xs:
            n_val = tex_pt(NOISE_A, x * 0.9, 77.0)
            tops.append(self.yh - (0.012 * h + 0.016 * h * n_val))
        n_trees = max(60, int(150 * w / 792))
        for _ in range(n_trees):
            at = trng.uniform(0.0, w)
            tall = trng.uniform(0.006, 0.030) * h
            wide = max(1e-3, trng.uniform(5.0, 12.0) * h / 1032.0)
            for i, x in enumerate(xs):
                d = abs(x - at)
                if d < wide:
                    cand = self.yh - (tall * 1.6 * max(0.0, 1.0 - d / wide) + 0.010 * h)
                    if cand < tops[i]:
                        tops[i] = cand
        self.tree_xs = xs
        self.tree_tops = tops
        self.tree_shape = [(0, self.yh + 3)] + list(zip(xs, tops)) + [(w, self.yh + 3)]

        cell_top = [self.interp_tree((c + 0.5) * cw) for c in range(cols)]
        self.tree_cells = set()
        self.tree_crown = set()
        for r in range(rows):
            cy = (r + 0.5) * ch
            for c in range(cols):
                if cell_top[c] - ch * 0.2 < cy < self.yh + 3:
                    self.tree_cells.add((r, c))
                    if (r - 1, c) not in self.tree_cells:
                        self.tree_crown.add((r, c))

    def interp_tree(self, cx):
        xs, tops = self.tree_xs, self.tree_tops
        if cx <= xs[0]:
            return tops[0]
        if cx >= xs[-1]:
            return tops[-1]
        for i in range(len(xs) - 1):
            if xs[i] <= cx <= xs[i + 1]:
                span = max(xs[i + 1] - xs[i], 1e-6)
                return tops[i] + (tops[i + 1] - tops[i]) * ((cx - xs[i]) / span)
        return tops[-1]

    def place(self, x, y, z):
        z_safe = max(z, 0.05)
        return self.w / 2.0 + self.f * x / z_safe, self.yh + self.f * (EYE - y) / z_safe

    def backdrop(self, t, light):
        self.frame += 1
        if self.bg_ready and self.frame % self.bg_every:
            self.scene.blit(self.bg, (0, 0))            # the sky and ground move slowly: repaint them only now and then
            return
        w, h, tw, th, n_sky = self.w, self.h, self.tw, self.th, self.n_sky

        # Blend purple and blue sky/cloud palettes smoothly over time
        blue = sky_blue_mix(t)
        zenith = lerp_col(PURPLE_ZENITH, BLUE_ZENITH, blue)
        skyline = lerp_col(PURPLE_SKYLINE, BLUE_SKYLINE, blue)
        haze = lerp_col(PURPLE_HAZE, BLUE_HAZE, blue)
        cloud_dark = lerp_col(PURPLE_CLOUD_DARK, BLUE_CLOUD_DARK, blue)
        cloud_lit = lerp_col(PURPLE_CLOUD_LIT, BLUE_CLOUD_LIT, blue)

        data = bytearray(tw * th * 3)
        pos = 0
        slide = TILE * t / LOOP
        NA, NB, M = NOISE_A, NOISE_B, MASK
        moon_r = self.moon_r_small
        k_gap = 0.62 * light - 0.30 * (1.0 - light)
        l_mix = 0.55 + 0.45 * light
        sk = skyline
        zd = (zenith[0] - sk[0], zenith[1] - sk[1], zenith[2] - sk[2])
        cd = cloud_dark
        cr_ = (cloud_lit[0] - cd[0], cloud_lit[1] - cd[1], cloud_lit[2] - cd[2])
        covers, lits = [], []
        for row in self.sky_static:
            cov_row, lit_row = [], []
            for (u, v, gap, g20, g16, ck, hz, d_px) in row:
                uu = u + slide
                vv = v + 2.0 * slide
                dense = 0.68 * NA[int(vv) & M][int(uu) & M] + 0.32 * NB[int(2.1 * v + 5.0 * slide + 91.0) & M][int(2.1 * u + 3.0 * slide + 37.0) & M]
                toward = 0.68 * NA[int(vv - 2.0) & M][int(uu + 2.0) & M] + 0.32 * NB[int(2.1 * (v - 2.0) + 5.0 * slide + 91.0) & M][int(2.1 * (u + 2.0) + 3.0 * slide + 37.0) & M]
                cover = smooth((dense - 0.40 - gap * k_gap) / 0.20)
                lit = clamp01(0.42 + 4.5 * (dense - toward)) * l_mix + 0.45 * (1.0 - smooth((dense - 0.40) / 0.45))
                lit = clamp01(lit + 0.9 * light * g20)
                cov_row.append(cover)
                lit_row.append(lit)
                mg = 0.45 * light * g16
                disc = clamp01((moon_r - d_px) / 1.2) * (1.0 - 0.94 * cover)
                for ch_i in range(3):
                    clear = sk[ch_i] + zd[ch_i] * ck
                    clear = clear + (MOON[ch_i] - clear) * mg
                    cl = cd[ch_i] + cr_[ch_i] * lit
                    s = clear + (cl - clear) * cover
                    s = s + (MOON[ch_i] - s) * disc
                    s = s + (haze[ch_i] - s) * hz
                    data[pos] = 0 if s < 0 else (255 if s > 255 else int(s))
                    pos += 1
            covers.append(cov_row)
            lits.append(lit_row)
        self.cover, self.lit = covers, lits

        # the field: far off it is haze; near, grass, mottled, with the gusts and the cloud's shadow crossing it
        v_scale = TILE / STRIP
        for k, (zg, near, us) in enumerate(self.ground_static):
            ty = n_sky + k
            zw = zg + DRIFT * t
            row_a = NA[int(zw * v_scale) & M]
            shadow = tex_pt(NB, slide * 0.5 + ty * 0.2, zg * 0.6 + 2.0 * slide)
            gust = wind(0.0, zg, t) ** 2
            f_base = lerp_col(FIELD_FAR, lerp_col(FIELD_NEAR, FIELD_MOON, light), near)
            shade = (0.86 + 0.28 * shadow * light) * (0.94 + 0.24 * light) * (1.0 + 0.24 * gust * near)
            gmix = 0.13 * gust * near
            a0, a1, a2 = f_base[0] * (1.0 - gmix), f_base[1] * (1.0 - gmix), f_base[2] * (1.0 - gmix)
            b0, b1, b2 = GUST[0] * gmix, GUST[1] * gmix, GUST[2] * gmix
            for tx in range(tw):
                tone = (0.72 + 0.50 * row_a[int(us[tx]) & M]) * shade
                s = a0 * tone + b0
                data[pos] = 255 if s > 255 else int(s)
                s = a1 * tone + b1
                data[pos + 1] = 255 if s > 255 else int(s)
                s = a2 * tone + b2
                data[pos + 2] = 255 if s > 255 else int(s)
                pos += 3

        small = pygame.image.frombuffer(bytes(data), (tw, th), "RGB")
        self.bg.blit(pygame.transform.smoothscale(small, (w, h)), (0, 0))
        self.bg_ready = True
        self.scene.blit(self.bg, (0, 0))

    def growth(self, t, light):
        scene, f, w, h = self.scene, self.f, self.w, self.h
        cz = DRIFT * t
        pygame.draw.polygon(scene, tuple(min(255, int(c * (0.9 + 0.5 * light))) for c in TREES), self.tree_shape)

        thin_b, thin_d = (0.55, 0.8) if self.lite else (1.0, 1.0)
        blades = []
        end = BLADE_TILES * STRIP + NEAR
        for tile in range(BLADE_TILES):
            for i in range(N_BLADES):
                z = ((BLADE["z"][i] - cz) % STRIP) + tile * STRIP + NEAR
                x = BLADE["x"][i]
                if abs(x) >= self.half * 1.07 * z + 0.3:
                    continue
                if BLADE["rank"][i] >= clamp01((5.5 / z) ** 1.1) * thin_b:
                    continue
                tall = BLADE["tall"][i]
                gust = wind(x, z, t) ** 2
                bend = (BLADE["lean"][i] + 0.55 * gust + 0.05 * math.sin(6.0 * BEAT * t + BLADE["seed"][i])) * tall
                a = self.place(x, 0.0, z)
                b = self.place(x + 0.35 * bend, 0.55 * tall, z)
                d = self.place(x + bend, tall * (1.0 - 0.15 * gust), z)
                fade = smooth((end - z) / 5.0) * math.exp(-z / 22.0)
                raw = lerp_col(BLADE_DARK, BLADE_LIGHT, clamp01(BLADE["tone"][i] * (0.35 + 0.65 * gust)))
                raw = (raw[0] * (0.80 + 0.32 * light), raw[1] * (0.80 + 0.32 * light), raw[2] * (0.80 + 0.32 * light))
                base = lerp_col(FIELD_FAR, FIELD_NEAR, math.exp(-z / 30.0))
                col = (
                    min(255, max(0, int(lerp(base[0], raw[0], fade)))),
                    min(255, max(0, int(lerp(base[1], raw[1], fade)))),
                    min(255, max(0, int(lerp(base[2], raw[2], fade)))),
                )
                lw = max(1, min(6, int(f * 0.010 / z)))
                blades.append((z, col, [a, b, d], lw))
        blades.sort(key=lambda item: -item[0])

        self.heads = []
        big_daisies = []
        near_moon_mix = round(light * 10.0) / 10.0
        for tile in range(DAISY_TILES):
            for i in range(N_DAISIES):
                z = ((DAISY["z"][i] - cz) % STRIP) + tile * STRIP + NEAR
                x = DAISY["x"][i]
                if abs(x) >= self.half * 1.07 * z + 0.25:
                    continue
                if DAISY["rank"][i] >= clamp01(7.0 / z) * thin_d:
                    continue
                gust = wind(x, z, t) ** 2
                nod = 0.03 * math.sin(4.0 * BEAT * t + DAISY["seed"][i]) + 0.13 * gust
                hx, hy = self.place(x + nod, DAISY["tall"][i] - 0.04 * gust, z)
                fx, fy = self.place(x, 0.0, z)
                r = f * DAISY["size"][i] / z
                near = round(math.exp(-z / 16.0) * 6.0) / 6.0
                petal = lerp_col(PETAL_FAR, lerp_col(PETAL_DUSK, PETAL_MOON, near_moon_mix), near)
                self.heads.append((hx, hy, r, petal))

                if 0.0 <= hx < w - 1 and 0.0 <= hy < h - 1 and r < 2.2:
                    scale_f = clamp01(r / 1.1) if r >= 1.1 else max(0.45, r / 1.1)
                    dot = (
                        min(255, int(petal[0] * scale_f)),
                        min(255, int(petal[1] * scale_f)),
                        min(255, int(petal[2] * scale_f)),
                    )
                    scene.set_at((int(hx), int(hy)), dot)
                    if 1.1 <= r < 2.2:
                        scene.set_at((int(hx) + 1, int(hy)), dot)
                        scene.set_at((int(hx), int(hy) + 1), dot)
                        scene.set_at((int(hx) + 1, int(hy) + 1), dot)
                elif r >= 2.2 and -150 < hx < w + 150 and hy < h + 150:
                    big_daisies.append((z, r, hx, hy, fx, fy, petal, DAISY["face"][i]))

        big_daisies.sort(key=lambda item: -item[0])
        n_blade = 0
        for zi, ri, cx, cy, gx, gy, pcol, v in big_daisies:
            while n_blade < len(blades) and blades[n_blade][0] > zi:
                _, c, pts, w_ = blades[n_blade]
                pygame.draw.lines(scene, c, False, pts, w_)
                n_blade += 1
            col = (min(255, int(pcol[0])), min(255, int(pcol[1])), min(255, int(pcol[2])))
            if ri < 5.0:
                pygame.draw.circle(scene, col, (int(cx), int(cy)), max(1, int(ri + 0.5)))
                if ri > 3.2:
                    pygame.draw.circle(scene, (200, 164, 52), (int(cx), int(cy)), max(1, int(ri * 0.36)))
                continue
            pygame.draw.line(scene, (24, 92, 56), (int(cx), int(cy)), (int(gx), int(gy)), max(2, int(ri / 6)))
            lvl_f = math.log(max(ri, 1.0) / DAISY_SIZES[0]) / math.log(1.15)
            lvl = max(0, min(len(DAISY_SIZES) - 1, int(round(lvl_f))))
            key = (v, lvl, col[0], col[1], col[2])
            if key not in self.tinted:
                if len(self.tinted) > 6000:
                    self.tinted.clear()
                pic = self.daisies[v][lvl].copy()
                pic.fill((col[0], col[1], col[2], 255), special_flags=pygame.BLEND_RGBA_MULT)
                self.tinted[key] = pic
            pic = self.tinted[key]
            scene.blit(pic, (cx - pic.get_width() / 2, cy - pic.get_height() / 2))

        for _, c, pts, w_ in blades[n_blade:]:
            pygame.draw.lines(scene, c, False, pts, w_)

    def spark(self, x, y, size, rgb):
        # a soft point of light
        key = (int(size / 4), (int(rgb[0]) // 16, int(rgb[1]) // 16, int(rgb[2]) // 16))
        if key not in self.tinted:
            n = key[0] * 4 + 4
            pic = pygame.transform.smoothscale(self.halo, (n, n))
            pic.fill(tuple(min(255, c * 16 + 8) for c in key[1]), special_flags=pygame.BLEND_MULT)
            self.tinted[key] = pic
        pic = self.tinted[key]
        self.scene.blit(pic, (x - pic.get_width() / 2, y - pic.get_height() / 2), special_flags=pygame.BLEND_ADD)
        self.sparks.append((x, y, max(rgb) / 255.0))

    def lights(self, t):
        # fireflies coming up out of the grass, and the falling stars: light, added to the picture
        scene, f, h = self.scene, self.f, self.h
        self.sparks = []
        for fly in FLY:
            here = smooth((t - T_FLIES[0] - 2.5 * fly[6]) / 1.5) * (1.0 - smooth((t - T_FLIES[1] - 0.8 * fly[6]) / 1.0))
            if here <= 0.0:
                continue
            x = (fly[0] - 0.5) * 9.0 + 0.6 * math.sin(2.0 * BEAT * t + fly[1] * TAU)
            z = 1.8 + 14.0 * (fly[2] ** 1.6) + 0.5 * math.cos(BEAT * t + fly[3] * TAU)
            y = (0.20 + 0.75 * fly[4]) * here + 0.14 * math.sin(3.0 * BEAT * t + fly[5] * TAU)
            glow = here * clamp01(0.55 + 0.6 * math.sin(7.0 * BEAT * t + fly[5] * 40.0))
            if glow > 0.08:
                sx, sy = self.place(x, y, z)
                sz = min(84.0, max(20.0, f * 0.20 / z))
                self.spark(sx, sy, sz, (FIREFLY[0] * glow, FIREFLY[1] * glow, FIREFLY[2] * glow))

        step_x = 0.34 * h * 0.024
        step_y = 0.15 * h * 0.024
        for t0, across, down, far in STARS:
            age = (t - t0) / 0.8
            if 0.0 <= age < 1.0:
                ax = across * self.w + step_x / 0.024 * far * age
                ay = down * h + step_y / 0.024 * far * age
                fade = (1.0 - age) ** 0.5
                tail = pygame.Surface(scene.get_size())
                for k in range(14):                             # head first, the tail fading behind it
                    c_val = (1.0 - k / 14.0) ** 1.5 * fade
                    pygame.draw.line(
                        tail,
                        (int(235 * c_val), int(240 * c_val), int(255 * c_val)),
                        (ax - step_x * k, ay - step_y * k),
                        (ax - step_x * (k + 1), ay - step_y * (k + 1)),
                        3 if k < 5 else 2,
                    )
                scene.blit(tail, (0, 0), special_flags=pygame.BLEND_ADD)
                self.spark(ax, ay, 34.0, (235.0 * fade, 240.0 * fade, 255.0 * fade))

    # the letters: one for every cell, chosen by what the painting shows there

    def letters(self, t, small_scene):
        cols, rows, cw, ch = self.cols, self.rows, self.cw, self.ch
        data = pygame.image.tostring(small_scene, "RGB")
        n = self.sky_cells
        tsec = int(t * 1.8)
        chars = [[" "] * cols for _ in range(rows)]
        tint = bytearray(cols * rows * 3)
        cover, lit = self.cover, self.lit
        for r in range(rows):
            hr = self.hash[r]
            row = chars[r]
            sky = r < n
            ty = self.cell_y[r]
            for c in range(cols):
                i = (r * cols + c) * 3
                cr, cg, cb = data[i] / 255.0, data[i + 1] / 255.0, data[i + 2] / 255.0
                h_val = hr[c]
                if sky:
                    tx = self.cell_x[c]
                    slow = (h_val + tsec) % 12
                    if cover[ty][tx] > 0.45:
                        lvl = max(0, min(3, int((lit[ty][tx] - 0.18) * 4.4)))
                        pool = POOLS[lvl]
                        row[c] = pool[slow % len(pool)]
                        ink = INK_CLOUD
                    else:
                        row[c] = SKY_POOL[slow % len(SKY_POOL)]
                        ink = INK
                else:
                    lum = 0.30 * cr + 0.55 * cg + 0.15 * cb
                    quick = (h_val + int(t * 4.2 + (h_val % 11))) % 12
                    if min(cr, cg) > cb * 1.05 and lum > 0.25:
                        row[c] = "o"
                        ink = INK_CLOUD
                    elif cb >= cg and lum > 0.22:
                        row[c] = "*"
                        ink = INK_CLOUD
                    else:
                        lvl = max(0, min(3, int((lum - 0.07) / 0.085 + (h_val % 100) / 100.0 - 0.5)))
                        pool = GRASS_POOLS[lvl]
                        row[c] = pool[quick % len(pool)]
                        ink = INK_GRASS
                k = ink * 255.0
                tint[i] = int(clamp01(cr * 1.55 + 0.05) * k)
                tint[i + 1] = int(clamp01(cg * 1.55 + 0.05) * k)
                tint[i + 2] = int(clamp01(cb * 1.55 + 0.05) * k)

        for (r, c) in self.tree_cells:
            if r < rows and c < cols:
                chars[r][c] = TREE_TOP if (r, c) in self.tree_crown else TREE_BODY

        # a star for every daisy big enough to make out, and for every firefly
        for hx, hy, rad, petal in self.heads:
            if not (0.0 <= hx < self.w and 0.0 <= hy < self.h):
                continue
            if rad >= 15.0:
                sym, rgb = "@", (HEART[0] / 255.0 * 0.75, HEART[1] / 255.0 * 0.75, HEART[2] / 255.0 * 0.75)
            elif rad >= 8.0:
                sym, rgb = "o", (HEART[0] / 255.0 * 0.55, HEART[1] / 255.0 * 0.55, HEART[2] / 255.0 * 0.55)
            elif rad >= 2.6:
                sym, rgb = "*", (clamp01(petal[0] / 255.0 * 1.2) * 0.9, clamp01(petal[1] / 255.0 * 1.2) * 0.9, clamp01(petal[2] / 255.0 * 1.2) * 0.9)
            else:
                continue
            c = min(cols - 1, max(0, int(hx / cw)))
            r = min(rows - 1, max(0, int(hy / ch)))
            chars[r][c] = sym
            i = (r * cols + c) * 3
            tint[i], tint[i + 1], tint[i + 2] = int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255)
        for sx, sy, g_val in self.sparks:
            if 0.0 <= sx < self.w and 0.0 <= sy < self.h:
                c = min(cols - 1, int(sx / cw))
                r = min(rows - 1, int(sy / ch))
                chars[r][c] = "*"
                i = (r * cols + c) * 3
                s = 0.5 + 0.6 * g_val
                tint[i] = int(clamp01(FIREFLY[0] / 255.0 * s) * 255)
                tint[i + 1] = int(clamp01(FIREFLY[1] / 255.0 * s) * 255)
                tint[i + 2] = int(clamp01(FIREFLY[2] / 255.0 * s) * 255)

        art = self.art
        art.fill((0, 0, 0))
        glyphs = self.glyph_by_char
        for r in range(rows):
            y = r * ch
            row = chars[r]
            for c in range(cols):
                g = glyphs.get(row[c])
                if g is not None:
                    art.blit(g, (c * cw, y))
        ink_img = pygame.image.frombuffer(bytes(tint), (cols, rows), "RGB")
        art.blit(pygame.transform.scale(ink_img, (self.w, self.h)), (0, 0), special_flags=pygame.BLEND_MULT)

    @staticmethod
    def blur(src, size, radius):
        small = pygame.transform.smoothscale(src, size)
        if hasattr(pygame.transform, "gaussian_blur"):
            small = pygame.transform.gaussian_blur(small, max(1, radius))
        return small

    def bloom(self, src):
        # only what is bright glows: a tight glow and a wide one made from it
        w, h = self.w, self.h
        bright = self.blur(src, (max(1, w // 6), max(1, h // 6)), 2)
        bright.fill((96, 96, 96), special_flags=pygame.BLEND_SUB)
        wide = self.blur(bright, (max(1, w // 12), max(1, h // 12)), 2)
        for layer, amount in ((bright, 0.80), (wide, 0.55)):
            layer = pygame.transform.smoothscale(layer, (w, h))
            layer.fill((int(255 * amount),) * 3, special_flags=pygame.BLEND_MULT)
            self.out.blit(layer, (0, 0), special_flags=pygame.BLEND_ADD)

    def draw(self, t):
        w, h = self.w, self.h
        light = moonlight(t)
        self.backdrop(t, light)
        self.growth(t, light)
        # what lies under every cell, read before the fireflies are lit: their glow is light, not grass
        small_scene = pygame.transform.smoothscale(self.scene, (self.cols, self.rows))
        self.lights(t)
        self.letters(t, small_scene)

        self.out.blit(self.scene, (0, 0))
        self.out.fill((int(255 * GROUND),) * 3, special_flags=pygame.BLEND_MULT)
        self.out.blit(self.art, (0, 0), special_flags=pygame.BLEND_ADD)
        self.bloom(self.out)
        return self.out


def web_fill_page():
    css = (
        "html,body{margin:0;padding:0;width:100%;height:100%;overflow:hidden;background:#0a1030}"
        "canvas,#canvas{position:fixed!important;left:0!important;top:0!important;margin:0!important;border:0!important;"
        "width:100vw!important;height:100vh!important;height:100dvh!important;max-width:none!important;max-height:none!important;display:block!important}"
    )
    try:
        style = platform.document.createElement("style")
        style.innerHTML = css
        platform.document.head.appendChild(style)
    except Exception:
        pass


def viewport():
    try:
        return max(200, int(platform.window.innerWidth)), max(200, int(platform.window.innerHeight))
    except Exception:
        return None


def is_lite(size):
    # phones and small screens get the lighter version
    if not WEB:
        return False
    try:
        ua = str(platform.window.navigator.userAgent)
        if any(k in ua for k in ("Mobi", "Android", "iPhone", "iPad")):
            return True
    except Exception:
        pass
    return min(size) < 700


def web_ready():
    # tells the page the first picture is up: hides the loading text
    try:
        platform.window.fieldReady = True
        el = platform.document.getElementById("fieldLoading")
        if el:
            el.style.display = "none"
    except Exception:
        pass


def window_size():
    if WEB:
        return viewport() or (1280, 720)
    info = pygame.display.Info()
    k = 1.0
    if info.current_w > 0 and info.current_h > 0:
        k = min(1.0, 0.88 * info.current_h / H, 0.95 * info.current_w / W)
    return int(W * k), int(H * k)


async def main():
    pygame.init()
    if WEB:
        web_fill_page()
    size = window_size()
    pygame.display.set_mode(size, pygame.RESIZABLE)
    pygame.display.set_caption(TITLE)
    clock = pygame.time.Clock()
    lite = is_lite(size)
    renderer = Renderer(*layout(*size), lite=lite)
    shown = False
    if WEB:
        pygame.display.set_mode((renderer.w, renderer.h))
        size = (renderer.w, renderer.h)
    page = viewport() if WEB else None
    t, paused, full = 0.0, False, False
    screen = renderer.draw(t)

    def refit(new_size):
        nonlocal size, renderer, screen
        size = (max(200, new_size[0]), max(200, new_size[1]))
        grid = layout(*size)
        if grid != (renderer.cols, renderer.rows):
            renderer = Renderer(*grid)
        screen = renderer.draw(t)

    while True:
        for e in pygame.event.get():
            if (not WEB) and (e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE)):
                pygame.quit()
                return 0
            if e.type in (pygame.KEYDOWN, pygame.FINGERDOWN):
                key = getattr(e, "key", None)
                if (e.type == pygame.FINGERDOWN and not WEB) or key == pygame.K_SPACE:
                    paused = not paused
                elif key == pygame.K_r:
                    t = 0.0
                elif key == pygame.K_s and not WEB:
                    try:
                        pygame.image.save(screen, str(Path(__file__).with_name(f"field_{int(time.time())}.png")))
                    except Exception:
                        pass
                elif key == pygame.K_f and not WEB:
                    full = not full
                    pygame.display.set_mode((0, 0), pygame.FULLSCREEN) if full else pygame.display.set_mode(window_size(), pygame.RESIZABLE)
        if WEB:
            now_page = viewport()
            if now_page and now_page != page:
                page = now_page
                grid = layout(*page)
                lite = is_lite(page)
                if grid != (renderer.cols, renderer.rows) or lite != renderer.lite:
                    renderer = Renderer(*grid, lite=lite)
                    pygame.display.set_mode((renderer.w, renderer.h))
                    size = (renderer.w, renderer.h)
                    screen = renderer.draw(t)
        else:
            now = pygame.display.get_surface().get_size()
            if now != size:
                refit(now)
        dt = clock.tick(30) / 1000
        if not paused:
            t += min(dt, 0.25 if WEB else 1 / 15)
            if t >= LOOP:
                t -= LOOP
            screen = renderer.draw(t)
        surface = pygame.display.get_surface()
        surface.blit(screen if screen.get_size() == size else pygame.transform.smoothscale(screen, size), (0, 0))
        pygame.display.flip()
        if WEB and not shown:
            shown = True
            web_ready()
        await asyncio.sleep(0)


if __name__ == "__main__":
    asyncio.run(main())