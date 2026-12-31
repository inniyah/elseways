#!/usr/bin/env python3
"""The game's own materials (config/materials/elseways.cfg), drawn by code
in the look of a painted illustration: big shapes of flat, warm colour,
each piece a little different, darker where pigment would pool at its
edges, no photographic grain. What makes them look real is left to the
engine: normals, heights (parallax), shine and how sharp it is (gloss),
reflections.

    python3 tools/make_materials.py [ROOT] [NAME ...]

writes, in ROOT/media/textures/elseways/, for each material NAME:

  NAME.png      colour (texture 0)
  NAME_n.png    normals, from the heights (texture n)
  NAME_z.png    heights, for parallax (texture z: the engine keeps it in
                the normal map's alpha)
  NAME_s.png    how much each point shines (texture s: in the colour's
                alpha); how sharply is the material's gloss

All repeat at their edges. 1024 pixels are 64 units of the game (6.4 m) at
the slot's scale 1, as for the other textures.

  cobbles       rounded paving stones of warm greys and ochres, earth and
                a little moss between them; their tops shine a little
  brick         chunky bricks of terracotta, each its own shade, in pale
                lime mortar set back from them
  planks        boards of honey-coloured wood, their grain painted, dark
                seams, a nail at each end (the nails shine)
  roof_tiles    curved clay roof tiles in overlapping rows, orange-red,
                darker where one row shades the next
  grass         a lawn of painted tufts, yellow-green to deep green
  dirt          warm brown earth, trodden, with small pebbles
"""

import math
import os
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
N = 1024


# --- tools that repeat at the edges ---------------------------------------

def noise(seed, lo, hi, falloff=1.0, n=N, aniso=(1.0, 1.0)):
    """Smooth random field, features from n/hi to n/lo pixels across, from
    -1 to 1. aniso stretches it (x, y): grain, strokes."""
    r = np.random.default_rng(seed)
    f = np.fft.fft2(r.standard_normal((n, n)))
    k = np.fft.fftfreq(n) * n
    kx = k[None, :] * aniso[0]
    ky = k[:, None] * aniso[1]
    kk = np.sqrt(kx * kx + ky * ky)
    w = 1.0 / np.maximum(kk, lo) ** falloff
    w[(kk < lo) | (kk > hi)] = 0
    h = np.real(np.fft.ifft2(f * w))
    return h / (np.abs(h).max() + 1e-9)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def blur(a, r):
    """Gaussian blur that wraps, r pixels."""
    k = np.fft.fftfreq(a.shape[0])
    g = np.exp(-2 * (math.pi * r) ** 2 * (k[:, None] ** 2 + k[None, :] ** 2))
    return np.real(np.fft.ifft2(np.fft.fft2(a) * g))


def voronoi(seed, gx, gy, jitter=0.4, n=N, stretch=(1.0, 1.0)):
    """Cells around points jittered on a gx by gy grid. Returns the
    nearest point's index, the distance to the edge of its cell (to the
    bisector with the second nearest), and the offset from its point
    (x, y), in pixels."""
    r = np.random.default_rng(seed)
    cw, ch = n / gx, n / gy
    px = (np.arange(gx)[None, :] + 0.5 + jitter * r.uniform(-1, 1, (gy, gx))) * cw
    py = (np.arange(gy)[:, None] + 0.5 + jitter * r.uniform(-1, 1, (gy, gx))) * ch
    y, x = np.mgrid[0:n, 0:n].astype(np.float64) + 0.5
    ci = np.floor(x / cw).astype(int)
    cj = np.floor(y / ch).astype(int)
    best = [np.full((n, n), 1e18), np.full((n, n), 1e18)]
    pos = [np.zeros((n, n, 2)), np.zeros((n, n, 2))]
    ident = np.zeros((n, n), int)
    sx, sy = stretch
    for dj in (-1, 0, 1):
        for di in (-1, 0, 1):
            i, j = ci + di, cj + dj
            wi, wj = i % gx, j % gy
            qx = px[wj, wi] + (i - wi) * cw
            qy = py[wj, wi] + (j - wj) * ch
            d = ((x - qx) * sx) ** 2 + ((y - qy) * sy) ** 2
            q = np.stack([qx, qy], -1)
            first = d < best[0]
            second = ~first & (d < best[1])
            best[1] = np.where(first, best[0], np.where(second, d, best[1]))
            pos[1] = np.where(first[..., None], pos[0], np.where(second[..., None], q, pos[1]))
            best[0] = np.where(first, d, best[0])
            pos[0] = np.where(first[..., None], q, pos[0])
            ident = np.where(first, wj * gx + wi, ident)
    a, b = pos[0], pos[1]
    m = (a + b) / 2
    dvec = (b - a) * np.array([sx, sy])
    dvec /= np.linalg.norm(dvec, axis=-1, keepdims=True) + 1e-9
    p = np.stack([x, y], -1)
    edge = np.sum((m - p) * np.array([sx, sy]) * dvec, -1)
    off = p - a
    return ident, edge, off


def per_id(ident, seed, count):
    """A random number from 0 to 1 for each cell, piece or board."""
    return np.random.default_rng(seed).uniform(0, 1, count)[ident]


def mix(a, b, t):
    a, b = np.asarray(a, float), np.asarray(b, float)
    t = np.asarray(t, float)
    return a + (b - a) * t[..., None]


def palette(colours, t):
    """Colour along a list of colours, t from 0 to 1, per pixel."""
    cs = np.asarray(colours, float)
    t = np.clip(t, 0, 1) * (len(cs) - 1)
    i = np.minimum(t.astype(int), len(cs) - 2)
    f = t - i
    return cs[i] + (cs[i + 1] - cs[i]) * f[..., None]


def save(root, name, rgb, height, spec, strength):
    """The four maps of a material. height from 0 to 1; strength: how
    steep the normals are for a step of 1 in height across one pixel."""
    out = os.path.join(root, "media", "textures", "elseways")
    os.makedirs(out, exist_ok=True)
    rgb = np.clip(rgb, 0, 255).astype(np.uint8)
    Image.fromarray(rgb, "RGB").save(os.path.join(out, name + ".png"), optimize=True)
    h = np.clip(height, 0, 1)
    # the engine's normals (texnormal): x towards -dh/dx, y towards -dh/dy
    # with y down the image
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5 * strength
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5 * strength
    nrm = np.stack([-dx, -dy, np.ones_like(h)], -1)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    Image.fromarray(np.clip(127.5 + 127.5 * nrm, 0, 255).astype(np.uint8), "RGB").save(
        os.path.join(out, name + "_n.png"), optimize=True)
    Image.fromarray((h * 255 + 0.5).astype(np.uint8), "L").save(os.path.join(out, name + "_z.png"), optimize=True)
    Image.fromarray((np.clip(spec, 0, 1) * 255 + 0.5).astype(np.uint8), "L").save(
        os.path.join(out, name + "_s.png"), optimize=True)


def paint(rgb, seed, amount=0.06):
    """The hand of the painter: broad, uneven washes of lighter and
    darker, and a faint brushy texture, never grain."""
    wash = noise(seed, 1, 6, 1.0)
    brush = noise(seed + 1, 20, 90, 0.6, aniso=(1.0, 0.35))
    return rgb * (1 + amount * wash + 0.025 * brush)[..., None]


# --- the materials ----------------------------------------------------------

def cobbles(root):
    ident, edge, off = voronoi(11, 7, 7, 0.32)
    cells = 49
    gap = 1.5 + 2.0 * per_id(ident, 12, cells)           # half the joint
    r = np.linalg.norm(off, axis=-1)
    # rounded stones: the cell's edge with its corners rounded off (the
    # nearer of the edge and a circle round the stone's middle), a bevel,
    # a gentle dome, a few lumps
    radius = 100 + 16 * per_id(ident, 22, cells)
    # smooth minimum: the corners rounded, the sides along the joints
    a_, b_ = edge - gap, (radius - r) * 0.8
    k_ = 8.0
    e = -k_ * np.log(np.exp(-a_ / k_) + np.exp(-b_ / k_)) + 1.2 * noise(23, 10, 50)
    dome = 1 - 0.55 * (r / radius) ** 2
    lumps = 0.05 * noise(13, 4, 20)
    tilt = 0.08 * (per_id(ident, 14, cells) - 0.5) * off[..., 0] / 40 + \
        0.08 * (per_id(ident, 15, cells) - 0.5) * off[..., 1] / 40
    stone = smooth(0, 20, e)
    h = np.where(e > 0, 0.30 + 0.62 * stone * (dome + lumps + tilt), 0.08 + 0.10 * (noise(16, 8, 60) * 0.5 + 0.5))
    h = np.clip(blur(h, 0.8), 0, 1)
    # colour: warm greys and a few ochres, each stone its own shade
    pick = per_id(ident, 17, cells)
    base = palette([[128, 122, 112], [146, 136, 120], [158, 144, 120], [164, 142, 108]], pick)
    base = base * (0.9 + 0.16 * per_id(ident, 18, cells))[..., None]
    lit = 0.86 + 0.18 * stone * dome                        # lighter on top
    pool = 1 - 0.24 * (1 - smooth(0, 13, e))                # pigment at the rim
    col = base * (lit * pool)[..., None]
    # the joints: dark earth, moss here and there
    moss = smooth(0.45, 0.75, noise(19, 4, 30) * 0.5 + 0.5)
    earth = mix([72, 60, 46], [84, 96, 56], moss)
    col = np.where((e > 0)[..., None], col, earth * (0.9 + 0.1 * noise(20, 10, 80))[..., None])
    col = paint(col, 21)
    spec = np.where(e > 0, 0.18 + 0.30 * stone * dome, 0.0)
    save(root, "cobbles", col, h, spec, 7.0)


def brick(root):
    rows, cols = 16, 8
    bw, bh = N / cols, N / rows
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    row = np.floor(y / bh).astype(int)
    xs = x + (row % 2) * bw * 0.5 + np.random.default_rng(31).uniform(-6, 6, rows)[row]
    col_i = np.floor(xs / bw).astype(int) % cols
    ident = row * cols + col_i
    fx = xs - np.floor(xs / bw) * bw
    fy = y - row * bh
    mortar = 4.5
    # distance to the brick's edge, its corners a little worn
    ex = np.minimum(fx, bw - fx) - mortar
    ey = np.minimum(fy, bh - fy) - mortar
    wobble = 1.6 * noise(32, 10, 60)
    e = np.minimum(ex, ey) + wobble
    corner = np.hypot(np.maximum(6 - ex, 0), np.maximum(6 - ey, 0))
    e = np.minimum(e, 6 - corner + wobble)
    face = smooth(0, 5, e)
    chips = np.clip(noise(33, 12, 70) - 0.55, 0, 1) * 2.0
    h = np.where(e > 0, 0.55 + 0.35 * face - 0.18 * chips * face + 0.04 * noise(34, 8, 40), 0.18)
    h = np.clip(blur(h, 0.7), 0, 1)
    shade = per_id(ident, 35, rows * cols)
    base = palette([[150, 70, 48], [178, 88, 56], [196, 112, 70], [204, 136, 96]], shade)
    base = base * (0.92 + 0.12 * noise(36, 2, 10))[..., None]
    pool = 1 - 0.20 * (1 - smooth(0, 7, e))
    col = base * pool[..., None] * (1 - 0.18 * chips)[..., None]
    lime = np.array([218, 206, 182], float) * (0.95 + 0.05 * noise(37, 10, 80))[..., None]
    col = np.where((e > 0)[..., None], col, lime * (0.82 + 0.18 * smooth(-mortar, 0, e))[..., None])
    col = paint(col, 38)
    spec = np.where(e > 0, 0.10 + 0.06 * face, 0.02)
    save(root, "brick", col, h, spec, 8.0)


def planks(root):
    boards = 20
    bw = N / boards
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    b = np.floor(x / bw).astype(int)
    # each board cut into lengths, joints staggered
    r = np.random.default_rng(41)
    lengths = r.uniform(380, 700, (boards, 6))
    starts = r.uniform(0, N, boards)
    seam = np.zeros((N, N), bool)
    piece = np.zeros((N, N), int)
    yy = (y - starts[b]) % N
    for k in range(boards):
        cuts = np.cumsum(lengths[k])
        cuts = cuts[cuts < N - 120]
        cuts = np.concatenate([[0.0], cuts, [float(N)]])
        m = b == k
        idx = np.searchsorted(cuts, yy[m], side="right") - 1
        piece[m] = k * 8 + idx
        dist = np.minimum(yy[m] - cuts[idx], cuts[idx + 1] - yy[m])
        seam[m] = dist < 2.0
    fx = x - b * bw
    ex = np.minimum(fx, bw - fx) - 1.5
    face = smooth(0, 4, ex) * (~seam)
    # grain along the board, painted: long soft streaks and a few rings
    grain = noise(42, 30, 260, 0.7, aniso=(1.0, 0.06))
    rings = np.sin((x * 0.9 + 18 * noise(43, 2, 12)) * 0.35)
    shade = per_id(piece, 44, boards * 8)
    base = palette([[146, 96, 56], [176, 122, 72], [198, 148, 92], [212, 168, 112]], 0.25 + 0.6 * shade)
    col = base * (1 + 0.10 * grain + 0.035 * rings)[..., None]
    col = col * (1 - 0.25 * (1 - face))[..., None]
    h = 0.45 + 0.40 * face + 0.05 * grain
    # a nail near each end of every length
    nails = np.zeros((N, N))
    ry = np.random.default_rng(45)
    for k in range(boards):
        cuts = np.concatenate([[0.0], np.cumsum(lengths[k])])
        for c in cuts:
            if c >= N - 120:
                continue
            ny = (starts[k] + c + 12.0) % N
            nx = k * bw + bw * 0.5 + ry.uniform(-4, 4)
            ddx = np.abs(x - nx)
            ddy = np.abs(y - ny)
            ddy = np.minimum(ddy, N - ddy)
            nails = np.maximum(nails, smooth(3.8, 2.4, np.hypot(ddx, ddy)))
    col = mix(col, [58, 52, 48], nails)
    h = np.clip(blur(h, 0.6) + 0.12 * nails, 0, 1)
    col = paint(col, 46, 0.05)
    spec = 0.08 + 0.05 * face + 0.7 * nails
    save(root, "planks", col, h, spec, 6.0)


def roof_tiles(root):
    cols, rows = 16, 8
    tw, th = N / cols, N / rows
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    row = np.floor(y / th).astype(int)
    xs = x + (row % 2) * tw * 0.5
    c = np.floor(xs / tw).astype(int) % cols
    ident = row * cols + c
    u = (xs - np.floor(xs / tw) * tw) / tw - 0.5            # across, -0.5 to 0.5
    v = (y - row * th) / th                                   # down the row, 0 to 1
    # each tile curved across (a half cylinder), its lower edge rounded;
    # the row above laps over the top of the next
    across = np.sqrt(np.clip(1 - (2 * u) ** 2, 0, 1))
    lip = smooth(1.0, 0.90 - 0.04 * np.abs(2 * u), v)
    h = 0.25 + 0.55 * across * lip + 0.15 * v
    shadow = smooth(0.0, 0.25, v)                             # under the row above
    shade = per_id(ident, 51, rows * cols)
    base = palette([[164, 70, 42], [190, 92, 52], [206, 118, 66], [170, 104, 66]], shade)
    lichen = smooth(0.72, 0.9, noise(52, 3, 20) * 0.5 + 0.5)
    base = mix(base, [150, 138, 96], 0.35 * lichen)
    lit = 0.72 + 0.28 * across
    col = base * (lit * (0.62 + 0.38 * shadow))[..., None]
    gaps = smooth(0.05, 0.0, across * lip)
    col = col * (1 - 0.55 * gaps)[..., None]
    col = paint(col, 53)
    h = np.clip(blur(h, 0.8) + 0.03 * noise(54, 10, 60), 0, 1)
    spec = 0.10 + 0.14 * across * lip
    save(root, "roof_tiles", col, h, spec, 7.0)


def grass(root):
    # a lawn painted in a few soft bands of green (low and middle washes,
    # their tones gently stepped as a painter's would be), with short
    # strokes of blades over them, and patches that go yellow
    tone = 0.55 * noise(61, 1, 8) + 0.45 * noise(62, 6, 40)
    tone = tone * 0.5 + 0.5
    bands = np.floor(tone * 5) / 4
    tone = 0.6 * bands + 0.4 * tone
    blades = noise(63, 60, 300, 0.4, aniso=(0.22, 1.0)) * 0.5 + 0.5
    dry = smooth(0.6, 0.85, noise(64, 1, 5) * 0.5 + 0.5)
    base = palette([[58, 82, 44], [76, 102, 54], [96, 120, 64], [120, 136, 78]], tone)
    base = mix(base, [142, 136, 88], 0.4 * dry)
    col = base * (0.86 + 0.22 * blades)[..., None]
    col = paint(col, 65, 0.05)
    h = np.clip(0.35 + 0.30 * tone + 0.30 * blades, 0, 1)
    spec = 0.04 + 0.05 * blades
    save(root, "grass", col, h, spec, 3.0)


def dirt(root):
    # trodden earth in soft ridges, a few pebbles of all sizes, half sunk
    ground = noise(71, 2, 30, 1.2) * 0.5 + 0.5
    ident, edge, off = voronoi(72, 24, 24, 0.45)
    cells = 24 * 24
    keep = per_id(ident, 73, cells) < 0.22
    size = 4 + 10 * per_id(ident, 74, cells) ** 2
    sq = np.array([1.0, 1.35])                           # a little flattened
    r = np.linalg.norm(off * sq, axis=-1)
    pebble = np.where(keep, smooth(size, size - 2.5, r), 0.0)
    top = np.clip(1 - (r / (size + 1e-6)) ** 2, 0, 1)
    h = np.clip(0.30 + 0.30 * ground + 0.30 * pebble * (0.5 + 0.5 * top), 0, 1)
    h = blur(h, 0.7)
    base = palette([[94, 78, 60], [116, 96, 72], [136, 114, 86]], ground)
    stone = palette([[124, 114, 102], [150, 138, 120]], per_id(ident, 75, cells))
    # lit from above in the painting: lighter on the upper side of a pebble
    stone = stone * (0.85 + 0.25 * np.clip(-off[..., 1] / (size + 1e-6), -1, 1) * 0.5 + 0.1)[..., None]
    col = mix(base, stone, pebble)
    ring = keep * smooth(size + 3, size, r) * (1 - pebble)
    col = col * (1 - 0.20 * ring)[..., None]
    col = paint(col, 76, 0.07)
    spec = 0.03 + 0.12 * pebble
    save(root, "dirt", col, h, spec, 6.0)


MATERIALS = {"cobbles": cobbles, "brick": brick, "planks": planks, "roof_tiles": roof_tiles,
             "grass": grass, "dirt": dirt}


def main(argv):
    root = os.path.join(HERE, "..")
    names = []
    for a in argv:
        if a in MATERIALS:
            names.append(a)
        else:
            root = a
    for name in names or MATERIALS:
        MATERIALS[name](root)
        print("wrote", name)


if __name__ == "__main__":
    main(sys.argv[1:])
