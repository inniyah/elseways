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


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    window()
    blades()
    print("wrote", OUT)
