#!/usr/bin/env python3
"""Textures of our own, for materials (config/materials.cfg) that the
texture packs don't have: written to media/textures/lamiae/.

    python3 tools/make_textures.py [ROOT]

  ventana      a window, a wooden frame with four panes: colour (ventana.png),
               normals (ventana_n.png), and where it glows (ventana_g.png:
               the panes, lit from inside, brighter in the middle)
  briznas      blades of grass, for the grass that grows on a material
               (texgrass: the strip of the blades, seen from the side, the
               ground at the bottom; where there is none, transparent)
  hielo        ice: pale blue, clouded, with cracks (hielo.png), and its
               normals (hielo_n.png), the cracks cut into it
  barro        mud, thick: dark brown in lumps and folds
  arenas_movedizas  quicksand: wet sand in soft ripples
  brasas       embers: grey ash, cracked, glowing orange in the cracks
               (brasas_g.png)
  resina       resin, sticky: dark amber, with drops in it
  seta         a mushroom's cap, springy: red with pale spots
               (each with its normals, NAME_n.png)
"""

import math
import os
import random
import sys

from PIL import Image, ImageFilter

ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
OUT = os.path.join(ROOT, "media", "textures", "lamiae")
S = 256


def window():
    rnd = random.Random(3)
    colour = Image.new("RGB", (S, S))
    glow = Image.new("L", (S, S))
    height = Image.new("L", (S, S))
    cp, gp, hp = colour.load(), glow.load(), height.load()
    frame, bar = 22, 10          # outer frame and the cross between panes
    mid = S // 2
    for y in range(S):
        for x in range(S):
            edge = min(x, y, S - 1 - x, S - 1 - y)
            onbar = abs(x - mid) < bar // 2 or abs(y - mid) < bar // 2
            if edge < frame or onbar:
                # wood: brown, with grain along the piece
                along = y if (edge < frame and (x < frame or x >= S - frame)) or abs(x - mid) < bar // 2 else x
                grain = 0.85 + 0.15 * math.sin(along * 0.35 + 3 * math.sin(along * 0.05 + (x + y) * 0.01))
                n = rnd.uniform(-0.05, 0.05)
                k = grain + n
                cp[x, y] = (int(105 * k), int(70 * k), int(42 * k))
                hp[x, y] = 200 if edge < frame else 170
                if edge < 3:
                    hp[x, y] = 120
            else:
                # glass: dark blue by day, the glow map lights it at night
                n = rnd.uniform(-6, 6)
                cp[x, y] = (int(40 + n), int(55 + n), int(70 + n))
                hp[x, y] = 60
                # brighter towards the middle of each pane
                px = (x % mid) / float(mid) - 0.5
                py = (y % mid) / float(mid) - 0.5
                g = 1.0 - 0.6 * min(1.0, math.hypot(px, py) * 1.6)
                gp[x, y] = int(255 * g)
    height = height.filter(ImageFilter.GaussianBlur(1.2))
    hp = height.load()
    normal = Image.new("RGB", (S, S))
    np_ = normal.load()
    for y in range(S):
        for x in range(S):
            dx = (hp[(x + 1) % S, y] - hp[(x - 1) % S, y]) / 255.0 * 3
            dy = (hp[x, (y + 1) % S] - hp[x, (y - 1) % S]) / 255.0 * 3
            l = math.sqrt(dx * dx + dy * dy + 1)
            np_[x, y] = (int((-dx / l * 0.5 + 0.5) * 255), int((dy / l * 0.5 + 0.5) * 255), int((1 / l * 0.5 + 0.5) * 255))
    glow = glow.filter(ImageFilter.GaussianBlur(1.5))
    colour.save(os.path.join(OUT, "ventana.png"))
    normal.save(os.path.join(OUT, "ventana_n.png"))
    glow.convert("RGB").save(os.path.join(OUT, "ventana_g.png"))


def ice():
    rnd = random.Random(7)
    # clouded: random values on a coarse grid that wraps, smoothed
    def cloud(cells, seed):
        r = random.Random(seed)
        small = Image.new("L", (cells, cells))
        small.putdata([r.randrange(256) for _ in range(cells * cells)])
        big = Image.new("L", (cells * 3, cells * 3))
        for i in range(3):
            for j in range(3):
                big.paste(small, (i * cells, j * cells))
        big = big.resize((S * 3, S * 3), Image.BICUBIC)
        return big.crop((S, S, 2 * S, 2 * S))
    a, b = cloud(8, 1), cloud(32, 2)
    colour = Image.new("RGB", (S, S))
    px, pa, pb = colour.load(), a.load(), b.load()
    for y in range(S):
        for x in range(S):
            k = 0.7 * pa[x, y] / 255.0 + 0.3 * pb[x, y] / 255.0
            px[x, y] = (int(170 + 50 * k), int(200 + 40 * k), int(222 + 28 * k))
    # cracks: lines that wander, drawn wrapping round the edges
    cracks = Image.new("L", (S, S))
    cp = cracks.load()
    for _ in range(9):
        x, y = rnd.uniform(0, S), rnd.uniform(0, S)
        ang = rnd.uniform(0, 2 * math.pi)
        for _ in range(rnd.randrange(40, 120)):
            ang += rnd.uniform(-0.5, 0.5)
            x, y = x + math.cos(ang), y + math.sin(ang)
            cp[int(x) % S, int(y) % S] = 255
    soft = cracks.filter(ImageFilter.GaussianBlur(1.2))
    sp = soft.load()
    for y in range(S):
        for x in range(S):
            c = sp[x, y] / 255.0
            r, g, bl = px[x, y]
            px[x, y] = (min(255, int(r + 70 * c)), min(255, int(g + 50 * c)), min(255, int(bl + 30 * c)))
    colour.save(os.path.join(OUT, "hielo.png"))
    # normals: the cracks a groove
    normal = Image.new("RGB", (S, S))
    np_ = normal.load()
    for y in range(S):
        for x in range(S):
            dx = (sp[(x + 1) % S, y] - sp[(x - 1) % S, y]) / 255.0
            dy = (sp[x, (y + 1) % S] - sp[x, (y - 1) % S]) / 255.0
            nx, ny, nz = dx * 1.5, dy * 1.5, 1.0
            l = math.sqrt(nx * nx + ny * ny + nz * nz)
            np_[x, y] = (int(128 + 127 * nx / l), int(128 + 127 * ny / l), int(128 + 127 * nz / l))
    normal.save(os.path.join(OUT, "hielo_n.png"))


def blades():
    """A strip of blades of grass, 512 by 128, repeating left to right."""
    from PIL import ImageDraw
    rnd = random.Random(11)
    W, H = 512, 128
    big = 4                                   # drawn bigger, then made smaller: smooth edges
    im = Image.new("RGBA", (W * big, H * big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for _ in range(260):
        x = rnd.uniform(0, W)
        h = rnd.uniform(0.45, 1.0) * H
        w = rnd.uniform(2.5, 5.0)
        lean = rnd.uniform(-0.35, 0.35) * h
        g = rnd.randint(95, 165)
        base = (int(g * 0.35), int(g * 0.55), int(g * 0.12))
        tip = (int(g * 0.75), g, int(g * 0.3))
        # a blade: tapering to its tip, curving as it leans, in strips
        steps = 12
        for k in range(steps):
            t0, t1 = k / float(steps), (k + 1) / float(steps)
            def at(t, side):
                cx = x + lean * t * t
                half = w * (1 - t) * 0.5
                return ((cx + side * half) * big, (H - h * t) * big)
            col = tuple(int(base[i] + (tip[i] - base[i]) * t1) for i in range(3)) + (255,)
            for dx in (-W, 0, W):            # repeating across the edges
                pts = [at(t0, -1), at(t0, 1), at(t1, 1), at(t1, -1)]
                d.polygon([(px + dx * big, py) for px, py in pts], fill=col)
    im = im.resize((W, H), Image.LANCZOS)
    im.save(os.path.join(OUT, "briznas.png"))


def _field(size, seed, falloff, lo=1.0, hi=None):
    """Noise that repeats at the edges, of features from size/hi to size/lo
    across: random, filtered by frequency (the larger falloff, the
    smoother); from -1 to 1."""
    import numpy as np
    r = np.random.default_rng(seed)
    f = np.fft.fft2(r.standard_normal((size, size)))
    k = np.fft.fftfreq(size) * size
    kk = np.sqrt(k[:, None] ** 2 + k[None, :] ** 2)
    w = 1.0 / np.maximum(kk, lo) ** falloff
    w[kk < lo] = 0
    if hi:
        w[kk > hi] = 0
    h = np.real(np.fft.ifft2(f * w))
    return h / np.abs(h).max()


def _norm01(h):
    return (h - h.min()) / (h.max() - h.min())


def _cells(size, seed, count):
    """Distance to the nearest of count random points, repeating at the
    edges, and to the second nearest: for spots, cells and cracks."""
    import numpy as np
    r = np.random.default_rng(seed)
    pts = r.uniform(0, size, (count, 2))
    y, x = np.mgrid[0:size, 0:size].astype(float)
    d1 = np.full((size, size), 1e9)
    d2 = np.full((size, size), 1e9)
    for px, py in pts:
        dx = np.abs(x - px)
        dx = np.minimum(dx, size - dx)
        dy = np.abs(y - py)
        dy = np.minimum(dy, size - dy)
        d = np.sqrt(dx * dx + dy * dy)
        d2 = np.where(d < d1, d1, np.minimum(d2, d))
        d1 = np.minimum(d1, d)
    return d1, d2


def _save(name, rgb, h, strength, glow=None):
    """name.png (colour), name_n.png (normals of the heights h, 0 to 1) and
    name_g.png (where it glows), in OUT."""
    import numpy as np
    Image.fromarray(np.clip(rgb, 0, 255).astype("uint8"), "RGB").save(os.path.join(OUT, name + ".png"))
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * strength
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * strength
    n = np.stack([-dx, -dy, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    Image.fromarray((128 + 127 * n).astype("uint8"), "RGB").save(os.path.join(OUT, name + "_n.png"))
    if glow is not None:
        Image.fromarray(np.clip(glow, 0, 255).astype("uint8"), "RGB").save(os.path.join(OUT, name + "_g.png"))


def _mix(dark, light, t):
    import numpy as np
    return np.array(dark) + (np.array(light) - np.array(dark)) * t[..., None]


def mud():
    """Mud, thick as chocolate: dark brown in lumps and folds, lighter on
    top of them."""
    import numpy as np
    n = 512
    h = _norm01(0.8 * _field(n, 21, 2.2, 2, 40) - 0.35 * np.abs(_field(n, 22, 1.6, 3, 60))
                + 0.012 * _field(n, 23, 1.0, 40, 200))
    tone = 0.7 * h + 0.3 * (0.5 + 0.5 * _field(n, 24, 2.0, 1, 8))
    _save("barro", _mix([40, 25, 14], [96, 64, 38], tone), h, 22.0)


def quicksand():
    """Quicksand: wet sand, darker than dry, grained, in soft ripples that
    wander."""
    import numpy as np
    n = 512
    y = np.mgrid[0:n, 0:n][0].astype(float)
    ripples = np.sin(2 * np.pi * (y / n * 9 + 1.5 * _field(n, 31, 2.0, 1, 6)))
    h = _norm01(0.25 * ripples + 0.2 * _field(n, 32, 2.0, 2, 30) + 0.05 * _field(n, 33, 0.3, 60, 256))
    tone = 0.6 * h + 0.25 * (0.5 + 0.5 * _field(n, 35, 2.0, 1, 10)) + 0.15 * (0.5 + 0.5 * _field(n, 34, 0.0, 100, 256))
    _save("arenas_movedizas", _mix([92, 72, 44], [160, 132, 88], tone), h, 9.0)


def embers():
    """Embers: grey ash in lumps, cracked, glowing orange in the cracks and
    the hollows (brasas_g.png)."""
    import numpy as np
    n = 512
    d1, d2 = _cells(n, 41, 70)
    crack = np.exp(-((d2 - d1) / 3.0) ** 2)           # the lines between cells
    lumps = _norm01(_field(n, 42, 2.0, 2, 40))
    h = _norm01(0.6 * lumps - 0.5 * crack + 0.1 * _field(n, 43, 0.5, 40, 256))
    ash = 0.5 + 0.5 * _field(n, 44, 1.0, 4, 120)
    rgb = _mix([38, 34, 32], [120, 112, 104], 0.6 * ash + 0.4 * h)
    heat = np.clip(1.2 * crack + 0.6 * (1 - h) ** 3 * (0.5 + 0.5 * _field(n, 45, 2.0, 1, 10)), 0, 1)
    rgb = rgb * (1 - 0.8 * heat[..., None]) + np.array([140, 40, 10]) * heat[..., None]
    glow = _mix([0, 0, 0], [255, 120, 30], heat ** 1.5)
    _save("brasas", rgb, h, 12.0, glow)


def resin():
    """Resin, sticky: dark amber, smooth, with drops and strings in it."""
    import numpy as np
    n = 512
    r = np.random.default_rng(51)
    y, x = np.mgrid[0:n, 0:n].astype(float)
    drops = np.zeros((n, n))
    for px, py, size in zip(r.uniform(0, n, 24), r.uniform(0, n, 24), r.uniform(12, 30, 24)):
        dx = np.abs(x - px)
        dx = np.minimum(dx, n - dx)
        dy = np.abs(y - py)
        dy = np.minimum(dy, n - dy)
        drops += np.exp(-(dx * dx + dy * dy) / (size * size))
    drops = np.clip(drops, 0, 1)
    flow = _field(n, 52, 2.4, 1, 20)
    h = _norm01(0.6 * flow + 0.5 * drops)
    tone = _norm01(0.5 * flow + 0.4 * drops + 0.1 * _field(n, 53, 1.0, 10, 100))
    _save("resina", _mix([46, 26, 8], [170, 104, 28], tone ** 1.4), h, 10.0)


def mushroom():
    """A mushroom's cap, springy: red, with pale spots raised on it."""
    import numpy as np
    n = 512
    d1, _ = _cells(n, 61, 22)
    edge = d1 / 26.0 + 0.25 * _field(n, 62, 1.5, 4, 40)    # ragged, of sizes of their own
    spot = np.clip((0.75 - edge) / 0.12, 0, 1)
    spot = spot * spot * (3 - 2 * spot)
    skin = 0.5 + 0.5 * _field(n, 63, 1.6, 2, 60)
    h = _norm01(0.5 * skin + 0.5 * spot)
    rgb = _mix([150, 24, 18], [214, 52, 34], skin)
    rgb = rgb * (1 - spot[..., None]) + np.array([236, 226, 200]) * spot[..., None]
    _save("seta", rgb, h, 8.0)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    window()
    blades()
    ice()
    mud()
    quicksand()
    embers()
    resin()
    mushroom()
    print("wrote", OUT)
