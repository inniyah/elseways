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
  stone         squared blocks of sandstone in courses, creams and honey,
                their faces dressed by hand
  wall          a limewashed wall, warm cream, the lime worn away here and
                there down to the rubble stones under it
  old_wood      weathered boards gone silvery grey, cracked along the grain
  varnished_wood smooth boards of dark honey and red wood, varnished: they
                shine
  bark          tree bark in plates between deep furrows, moss here and
                there
  rock          bedded rock in layers broken by cracks, ochres and greys
  sand          warm sand in ripples, a glint of grains
  snow          soft drifts, white in the light and blue in the hollows,
                glittering
  metal         painted iron plates, blue-green, riveted, worn to bright
                metal at their edges, a little rust
  tiles         glazed floor tiles in a chequer, cream and terracotta
  marble        big polished slabs of cream marble, soft veins
  concrete      a grey beige lime render, smoothed by the trowel, a few
                hairline cracks
  glass         leaded window glass, diamond panes, pale green; and its
                glow, lit from behind (glass_g)
  shutters      wooden shutters painted soft green, boards and a Z brace,
                worn to the wood
  lamp          a lantern's frosted pane in an iron frame, and its warm
                glow (lamp_g)
  cloth         canvas for awnings and banners, cream and brick-red stripes,
                the weave showing
  ice           pale blue ice, clouded, long cracks, glossy
  mud           thick warm chocolate mud in lumps and folds, shining wet in
                the hollows
  quicksand     wet golden sand in swirling ripples, a wet sheen
  embers        lumps of grey ash glowing orange and yellow in the cracks
                (embers_g)
  resin         deep amber, lighter where thin, drops standing on it
  mushroom      a mushroom's cap, warm red, raised cream spots
  window        a window: a painted frame, four panes of old glass
                reflecting the sky; lit from inside (window_g), warm
  grass_blades  the blades of the grass (texgrass), a strip of 512 by 128
                seen from the side, sage and yellowing greens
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


def ashlar(root, name, seed, rows, cols, colours, mortar, rough, spec_top, strength):
    """Squared stone blocks in courses: each its own height of course and
    length, edges a little worn, faces dressed by hand (soft hollows)."""
    r = np.random.default_rng(seed)
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    # courses of uneven height that add up to the tile
    hs = r.uniform(0.8, 1.2, rows)
    edges_y = np.concatenate([[0.0], np.cumsum(hs / hs.sum() * N)])
    row = np.clip(np.searchsorted(edges_y, y, side="right") - 1, 0, rows - 1)
    top, bot = edges_y[row], edges_y[row + 1]
    # blocks of uneven length in each course, the joints staggered
    ident = np.zeros((N, N), int)
    fx = np.zeros((N, N))
    bw_ = np.zeros((N, N))
    for k in range(rows):
        ws = r.uniform(0.6, 1.5, cols)
        cuts = np.concatenate([[0.0], np.cumsum(ws / ws.sum() * N)])
        shift = r.uniform(0, N)
        m = row == k
        xs = (x[m] + shift) % N
        i = np.clip(np.searchsorted(cuts, xs, side="right") - 1, 0, cols - 1)
        ident[m] = k * cols + i
        fx[m] = xs - cuts[i]
        bw_[m] = cuts[i + 1] - cuts[i]
    fy = y - top
    bh_ = bot - top
    wobble = 1.8 * noise(seed + 1, 8, 50)
    ex = np.minimum(fx, bw_ - fx) - mortar
    ey = np.minimum(fy, bh_ - fy) - mortar
    e = np.minimum(ex, ey) + wobble
    corner = np.hypot(np.maximum(9 - ex, 0), np.maximum(9 - ey, 0))
    e = np.minimum(e, 9 - corner + wobble)
    face = smooth(0, 7, e)
    count = rows * cols
    # a face dressed by hand: soft hollows, a few chips at the edges
    dressed = rough * noise(seed + 2, 6, 40)
    chips = np.clip(noise(seed + 3, 14, 80) - 0.6, 0, 1) * 2.5 * (1 - smooth(4, 16, e))
    bulge = 0.10 * np.clip(np.minimum(ex / (bw_ * 0.5), ey / (bh_ * 0.5)), 0, 1) ** 0.5
    h = np.where(e > 0, 0.50 + 0.30 * face + bulge + dressed - 0.20 * chips * face, 0.16)
    h = np.clip(blur(h, 0.8), 0, 1)
    shade = per_id(ident, seed + 4, count)
    base = palette(colours, shade) * (0.93 + 0.12 * per_id(ident, seed + 5, count))[..., None]
    base = base * (1 + 0.06 * noise(seed + 6, 2, 12))[..., None]
    lit = 0.90 + 0.12 * face
    pool = 1 - 0.20 * (1 - smooth(0, 9, e))
    col = base * (lit * pool * (1 - 0.15 * chips))[..., None]
    lime = np.array([206, 196, 174], float) * (0.92 + 0.08 * noise(seed + 7, 10, 80))[..., None]
    col = np.where((e > 0)[..., None], col, lime * (0.78 + 0.22 * smooth(-mortar, 0, e))[..., None])
    col = paint(col, seed + 8)
    spec = np.where(e > 0, spec_top * (0.6 + 0.4 * face), 0.02)
    save(root, name, col, h, spec, strength)


def stone(root):
    # sandstone blocks, warm creams, honey and a few pinkish ones
    ashlar(root, "stone", 81, 6, 3,
           [[176, 156, 122], [196, 174, 134], [210, 188, 146], [192, 156, 126]],
           3.5, 0.06, 0.14, 8.0)


def wall(root):
    # a limewashed wall, warm cream, the lime worn away here and there
    # down to the rubble stones under it
    ident, edge, off = voronoi(91, 10, 12, 0.42, stretch=(1.0, 1.25))
    cells = 120
    r = np.linalg.norm(off, axis=-1)
    stone_e = edge - 2.5 + 1.2 * noise(92, 10, 60)
    lump = smooth(0, 12, stone_e) * (1 - 0.4 * (r / 60) ** 2)
    # where the lime has gone: big soft patches, ragged edges
    worn = noise(93, 1, 6) * 0.7 + noise(94, 8, 40) * 0.3
    bare = smooth(0.66, 0.71, worn * 0.5 + 0.5)
    rim = smooth(0.61, 0.66, worn * 0.5 + 0.5) - bare           # the lime's broken edge
    lime_h = 0.62 + 0.05 * noise(95, 3, 30) + 0.04 * noise(96, 40, 200, 0.5)
    stone_h = np.where(stone_e > 0, 0.30 + 0.30 * lump, 0.18)
    h = np.where(bare > 0.5, stone_h, lime_h)
    h = np.clip(blur(h, 1.2), 0, 1)
    limewash = palette([[226, 214, 190], [236, 226, 204], [242, 232, 212]], noise(97, 1, 8) * 0.5 + 0.5)
    limewash = limewash * (1 - 0.06 * smooth(0.0, 0.6, noise(98, 2, 14)))[..., None]   # stains
    rubble = palette([[150, 132, 108], [168, 148, 118], [140, 128, 112], [182, 160, 126]], per_id(ident, 99, cells))
    rubble = rubble * (0.88 + 0.16 * lump)[..., None]
    rubble = np.where((stone_e > 0)[..., None], rubble, np.array([196, 186, 164], float))
    col = mix(limewash, rubble, bare)
    col = col * (1 - 0.16 * rim)[..., None]
    col = paint(col, 100, 0.05)
    spec = 0.05 + 0.05 * bare * lump
    save(root, "wall", col, h, spec, 5.0)


def boards(root, name, seed, colours, grey, cracks, knots, spec_base, spec_face, strength):
    """Boards across the tile, their grain painted, dark seams between
    them; weathered (grey: silvery, cracks along the grain) or smooth."""
    nb = 12
    bw = N / nb
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    b = np.floor(x / bw).astype(int)
    fx = x - b * bw
    r = np.random.default_rng(seed)
    # boards a little uneven in width: the seam wanders
    wob = 1.5 * noise(seed + 1, 2, 10, aniso=(1.0, 0.1))
    ex = np.minimum(fx, bw - fx) - 1.2 + wob
    face = smooth(0, 5, ex)
    grain = noise(seed + 2, 30, 300, 0.7, aniso=(1.0, 0.05))
    lines = np.sin((x * 0.5 + 30 * noise(seed + 3, 2, 10)) * 0.25)
    shade = per_id(b % nb, seed + 4, nb)
    base = palette(colours, 0.2 + 0.7 * shade)
    col = base * (1 + 0.12 * grain + 0.025 * lines)[..., None]
    # knots: an eye of darker rings round a point
    kk = np.zeros((N, N))
    for k in range(knots):
        kx, ky = (r.integers(0, nb) + 0.5) * bw + r.uniform(-8, 8), r.uniform(0, N)
        dx = x - kx
        dy = y - ky
        dy = (dy + N / 2) % N - N / 2
        d = np.hypot(dx * 1.6, dy * 0.7)
        kk = np.maximum(kk, smooth(14, 4, d) * (0.6 + 0.4 * np.cos(d * 0.9)))
    col = col * (1 - 0.35 * kk)[..., None]
    h = 0.45 + 0.40 * face + 0.06 * grain - 0.06 * kk
    if cracks:
        crack = np.clip(np.abs(noise(seed + 5, 6, 60, aniso=(1.0, 0.08))) * -1 + 0.05, 0, 1) * 20
        crack = crack * smooth(0.2, 0.5, noise(seed + 6, 1, 8) * 0.5 + 0.5)
        h = h - 0.25 * crack
        col = col * (1 - 0.45 * crack)[..., None]
    if grey:
        silver = 0.75 + 0.25 * noise(seed + 7, 1, 6)
        col = mix(col, np.array([170, 162, 148]) * (0.88 + 0.18 * grain)[..., None], grey * silver)
    col = col * (1 - 0.30 * (1 - face))[..., None]
    col = paint(col, seed + 8, 0.05)
    h = np.clip(blur(h, 0.6), 0, 1)
    spec = spec_base + spec_face * face * (1 - 0.5 * kk)
    save(root, name, col, h, spec, strength)


def old_wood(root):
    boards(root, "old_wood", 111, [[128, 98, 70], [150, 116, 82], [166, 134, 98]],
           0.65, True, 6, 0.03, 0.04, 7.0)


def varnished_wood(root):
    boards(root, "varnished_wood", 121, [[118, 62, 34], [146, 82, 44], [170, 104, 58], [184, 122, 70]],
           0.0, False, 3, 0.35, 0.45, 3.5)


def bark(root):
    # deep vertical furrows round plates of bark, warm browns, a little
    # green where it is damp
    ident, edge, off = voronoi(131, 12, 3, 0.45, stretch=(1.0, 0.18))
    cells = 36
    e = edge - 3.0 + 3.0 * noise(132, 6, 40, aniso=(1.0, 0.3))
    plate = smooth(0, 18, e)
    ridges = noise(133, 20, 160, 0.6, aniso=(1.0, 0.12))
    h = np.where(e > 0, 0.35 + 0.45 * plate + 0.08 * ridges, 0.08 + 0.10 * smooth(-6, 0, e))
    h = np.clip(blur(h, 0.9), 0, 1)
    base = palette([[104, 78, 56], [124, 94, 66], [140, 110, 78]], per_id(ident, 134, cells))
    base = base * (0.9 + 0.12 * ridges)[..., None]
    moss = smooth(0.62, 0.85, noise(135, 2, 10) * 0.5 + 0.5)
    base = mix(base, [104, 118, 66], 0.55 * moss * plate)
    lit = 0.80 + 0.25 * plate
    col = base * lit[..., None]
    col = np.where((e > 0)[..., None], col, np.array([58, 44, 34]) * (0.9 + 0.2 * smooth(-6, 0, e))[..., None])
    col = paint(col, 136, 0.05)
    spec = 0.03 + 0.05 * plate
    save(root, "bark", col, h, spec, 9.0)


def rock(root):
    # bedded rock: layers across it, broken into blocks by cracks, warm
    # ochres and greys, the upper sides catching the light
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    bend = 40 * noise(141, 1, 4)
    layer = (y + bend) / (N / 9)
    li = np.floor(layer).astype(int) % 9
    fl = layer - np.floor(layer)
    ident, edge, off = voronoi(142, 4, 5, 0.45, stretch=(0.6, 1.0))
    cells = 20
    crack = smooth(0, 3, edge - 0.6 + 1.5 * noise(143, 8, 50))
    step = smooth(0.0, 0.12, fl) * smooth(1.0, 0.85, fl)       # each layer's lip
    lumps = 0.12 * noise(144, 4, 30) + 0.05 * noise(145, 30, 120)
    h = 0.20 + 0.45 * fl + 0.25 * step + lumps
    h = h * (0.75 + 0.25 * crack)
    h = np.clip(blur(h, 0.9), 0, 1)
    tones = palette([[158, 138, 112], [176, 152, 118], [146, 136, 124], [190, 160, 118], [164, 148, 130]],
                    (li / 8.0 * 0.6 + 0.4 * per_id(ident, 146, cells)))
    lit = 0.74 + 0.34 * smooth(0.5, 1.0, 1 - fl)                 # light on the top of each layer
    col = tones * (lit * (0.78 + 0.22 * crack))[..., None]
    col = col * (1 + 0.06 * noise(147, 2, 16))[..., None]
    col = paint(col, 148, 0.06)
    spec = 0.06 + 0.06 * crack * (1 - fl)
    save(root, "rock", col, h, spec, 8.0)


def scree(root):
    # a hillside: warm earth with broken stones half sunk in it, big and
    # small, no layers (it goes on slopes of every lean, and layers read
    # as steps), and tufts of grass in the hollows between them
    ground = noise(151, 2, 24, 1.1) * 0.5 + 0.5
    hollows = smooth(0.40, 0.70, noise(152, 2, 10) * 0.5 + 0.5)       # where grass takes
    # stones: the inside of some cells, angular as broken rock
    ident, edge, off = voronoi(153, 11, 11, 0.5)
    cells = 11 * 11
    keep = per_id(ident, 155, cells) < 0.42 - 0.30 * hollows
    gap = 8 + 6 * noise(156, 10, 60)
    rad = 24 + 20 * per_id(ident, 154, cells)
    r = np.linalg.norm(off * np.array([1.0, 1.25]), axis=-1) * (1 + 0.15 * noise(164, 8, 40))
    big = np.where(keep, smooth(gap, gap + 4, edge) * smooth(rad, rad - 4, r), 0.0)
    # and gravel between them
    gi, ge, go = voronoi(161, 40, 40, 0.5)
    gkeep = per_id(gi, 162, 1600) < 0.30 * (1 - hollows)
    gravel = np.where(gkeep, smooth(3, 6, ge), 0.0) * (1 - big)
    stone = np.maximum(big, gravel)
    rise = np.clip(edge / 24.0, 0, 1) * big + np.clip(ge / 8.0, 0, 1) * gravel
    blades = noise(157, 60, 300, 0.4, aniso=(0.22, 1.0)) * 0.5 + 0.5
    tufts = hollows * smooth(0.35, 0.6, noise(158, 6, 50) * 0.5 + 0.5) * (1 - stone)
    tufts = tufts * (0.55 + 0.45 * blades)
    h = np.clip(0.26 + 0.22 * ground + 0.22 * stone + 0.28 * rise + 0.14 * tufts, 0, 1)
    h = blur(h, 0.8)
    earth = palette([[128, 104, 78], [146, 120, 90], [164, 138, 104]], ground)
    rocks = palette([[150, 140, 124], [174, 158, 132], [190, 172, 142], [158, 150, 138]],
                    per_id(ident, 159, cells))
    small = palette([[140, 130, 116], [170, 158, 136]], per_id(gi, 163, 1600))
    rocks = np.where((big >= gravel)[..., None], rocks, small)
    # lit from above in the painting: the upper side of each stone lighter
    lit = np.where(big >= gravel, -off[..., 1] / 40.0, -go[..., 1] / 12.0)
    rocks = rocks * (0.88 + 0.22 * np.clip(lit, -1, 1))[..., None]
    col = mix(earth, rocks, stone)
    ring = keep * smooth(rad + 6, rad, r) * smooth(gap - 5, gap, edge) * (1 - big)   # sunk in the earth
    col = col * (1 - 0.22 * ring)[..., None]
    grass = palette([[76, 98, 52], [98, 118, 62], [128, 134, 78]], blades)
    col = mix(col, grass, np.clip(1.2 * tufts, 0, 0.92))
    col = paint(col, 160, 0.07)
    spec = 0.03 + 0.10 * stone
    save(root, "scree", col, h, spec, 6.0)


def sand(root):
    # warm sand in soft ripples blown across it, a sparkle of grains
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    bend = 60 * noise(151, 1, 5)
    phase = (y * 0.75 + x * 0.25 + bend) * (2 * math.pi / (N / 22))
    ripple = 0.5 + 0.5 * np.sin(phase + 0.6 * np.sin(phase))  # steep on the lee side
    patches = noise(152, 1, 6) * 0.5 + 0.5
    ripple = ripple * (0.5 + 0.5 * smooth(0.2, 0.7, patches))
    h = 0.35 + 0.35 * ripple + 0.10 * noise(153, 2, 20)
    h = np.clip(blur(h, 1.0), 0, 1)
    base = palette([[206, 178, 132], [222, 194, 146], [232, 208, 162]], noise(154, 1, 8) * 0.5 + 0.5)
    slope = np.gradient(blur(h, 2.0), axis=0)
    col = base * (1 - 6.0 * slope)[..., None]
    col = col * (0.94 + 0.08 * ripple)[..., None]
    col = paint(col, 155, 0.04)
    glint = smooth(0.82, 0.95, noise(156, 150, 400, 0.2) * 0.5 + 0.5)
    spec = 0.06 + 0.5 * glint
    save(root, "sand", col, h, spec, 4.0)


def snow(root):
    # soft drifts of snow, white in the light, blue in its hollows, a
    # glitter of crystals
    drift = 0.6 * noise(161, 1, 6, 1.3) + 0.4 * noise(162, 4, 24)
    drift = drift * 0.5 + 0.5
    h = np.clip(0.3 + 0.5 * drift + 0.04 * noise(163, 30, 150), 0, 1)
    h = blur(h, 1.5)
    slope = np.gradient(blur(h, 3.0), axis=0)
    light = np.clip(0.55 - 40.0 * slope, 0, 1)
    col = palette([[186, 200, 226], [222, 230, 244], [250, 250, 252]], 0.45 + 0.55 * light * (0.6 + 0.4 * drift))
    col = paint(col, 164, 0.03)
    glint = smooth(0.86, 0.97, noise(165, 150, 450, 0.2) * 0.5 + 0.5)
    spec = 0.06 + 0.10 * light + 0.70 * glint
    save(root, "snow", col, h, spec, 3.0)


def metal(root):
    # plates of painted iron, riveted at their edges; the paint, a
    # soft blue-green, worn through to bright metal on the corners
    rows, cols = 4, 2
    pw, ph = N / cols, N / rows
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    row = np.floor(y / ph).astype(int)
    xs = x + (row % 2) * pw * 0.5
    c = np.floor(xs / pw).astype(int) % cols
    ident = row * cols + c
    fx = xs - np.floor(xs / pw) * pw
    fy = y - row * ph
    ex = np.minimum(fx, pw - fx) - 2.0
    ey = np.minimum(fy, ph - fy) - 2.0
    e = np.minimum(ex, ey)
    face = smooth(0, 3, e)
    # rivets in a line round each plate
    pitch = 42.0
    rx = (fx - 14) % pitch - pitch / 2
    ry = (fy - 14) % pitch - pitch / 2
    near_x = np.abs(np.minimum(fx, pw - fx) - 14) < 6
    near_y = np.abs(np.minimum(fy, ph - fy) - 14) < 6
    dxr = np.where(near_x, np.minimum(fx, pw - fx) - 14, rx)
    dyr = np.where(near_y, np.minimum(fy, ph - fy) - 14, ry)
    rd = np.hypot(dxr, dyr)
    rivet = smooth(6.0, 3.5, rd) * (near_x | near_y)
    dome = np.clip(1 - (rd / 6.0) ** 2, 0, 1) * rivet
    dents = 0.05 * noise(171, 3, 20)
    h = 0.40 + 0.25 * face + dents + 0.30 * dome
    h = np.clip(blur(h, 0.6), 0, 1)
    paint_c = palette([[86, 128, 126], [96, 142, 136], [108, 150, 140]], per_id(ident, 172, rows * cols))
    wear = smooth(0.72, 0.82, noise(173, 4, 40) * 0.5 + 0.5 + 0.25 * (1 - smooth(0, 30, e)))
    wear = np.maximum(wear, rivet * 0.6)
    bare = np.array([182, 178, 168]) * (0.9 + 0.1 * noise(174, 20, 120))[..., None]
    col = mix(paint_c, bare, wear)
    rust = smooth(0.7, 0.85, noise(175, 2, 20) * 0.5 + 0.5) * (1 - wear)
    col = mix(col, [150, 96, 62], 0.5 * rust)
    col = col * (0.75 + 0.25 * face)[..., None]
    col = paint(col, 176, 0.04)
    spec = 0.25 + 0.65 * wear
    save(root, "metal", col, h, spec, 6.0)


def save_glow(root, name, glow):
    """A glow map (texture g): the colour each point gives off, black
    where it gives off nothing."""
    out = os.path.join(root, "media", "textures", "elseways")
    Image.fromarray(np.clip(glow, 0, 255).astype(np.uint8), "RGB").save(
        os.path.join(out, name + "_g.png"), optimize=True)


def squares(n, gap, seed, wobble=0.0):
    """A grid of n by n tiles: which tile, and the distance inside it from
    its nearest edge (negative in the joints)."""
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    size = N / n
    cx, cy = np.floor(x / size), np.floor(y / size)
    fx, fy = x - cx * size, y - cy * size
    e = np.minimum(np.minimum(fx, size - fx), np.minimum(fy, size - fy)) - gap / 2
    if wobble:
        e = e + wobble * noise(seed, 8, 60)
    return (cy * n + cx).astype(int), e, size


def tiles(root):
    # glazed floor tiles in a chequer, cream and terracotta, each glaze a
    # little uneven, pooled thicker in the middle, the edges rounded
    ident, e, size = squares(8, 5, 181, 0.6)
    n = 8
    cx, cy = ident % n, ident // n
    chequer = (cx + cy) % 2
    face = smooth(0, 6, e)
    h = np.where(e > 0, 0.55 + 0.30 * face + 0.03 * noise(182, 4, 30), 0.25)
    h = np.clip(blur(h, 0.8), 0, 1)
    tone = per_id(ident, 183, n * n)
    cream = palette([[226, 212, 182], [236, 222, 192], [230, 208, 172]], tone)
    terra = palette([[188, 104, 66], [200, 118, 74], [176, 98, 62]], tone)
    base = np.where((chequer == 1)[..., None], terra, cream)
    glaze = 0.94 + 0.08 * noise(184, 2, 12) + 0.04 * face
    col = base * glaze[..., None]
    grout = np.array([188, 180, 164], float) * (0.9 + 0.1 * noise(185, 10, 60))[..., None]
    col = np.where((e > 0)[..., None], col, grout)
    col = paint(col, 186, 0.04)
    spec = np.where(e > 0, 0.55 + 0.35 * face, 0.05)
    save(root, "tiles", col, h, spec, 5.0)


def marble(root):
    # big polished slabs of cream marble, soft grey and honey veins, thin
    # joints
    ident, e, size = squares(4, 2.5, 191)
    face = smooth(0, 3, e)
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    # veins: where a warped field crosses its zero lines
    warp = 60 * noise(192, 1, 6) + 30 * noise(193, 4, 20)
    field = np.sin((x * 0.6 + y * 0.8 + warp) * 0.02 + per_id(ident, 194, 16) * 6)
    vein = smooth(0.12, 0.0, np.abs(field)) * (0.5 + 0.5 * smooth(-0.2, 0.5, noise(195, 2, 10)))
    fine = smooth(0.05, 0.0, np.abs(np.sin((x * 0.9 - y * 0.4 + 2 * warp) * 0.035))) * 0.4
    cloud = noise(196, 1, 8) * 0.5 + 0.5
    base = palette([[230, 222, 204], [240, 234, 220], [226, 214, 192]], cloud)
    base = base * (0.96 + 0.06 * per_id(ident, 197, 16))[..., None]
    col = mix(base, [168, 160, 150], 0.55 * vein)
    col = mix(col, [196, 168, 122], 0.45 * fine)
    col = np.where((e > 0)[..., None], col, np.array([176, 170, 158], float))
    col = paint(col, 198, 0.02)
    h = np.where(e > 0, 0.6 + 0.1 * face, 0.4)
    spec = np.where(e > 0, 0.85 - 0.2 * vein, 0.1)
    save(root, "marble", col, h, spec, 3.0)


def concrete(root):
    # a lime render, grey beige, smoothed by the trowel in broad arcs, a
    # few hairline cracks
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    arcs = noise(201, 6, 30, 0.8, aniso=(1.0, 0.4))
    swirl = np.sin(arcs * 9.0)
    trowel = smooth(0.6, 1.0, swirl) * 0.5
    ident, edge, off = voronoi(202, 3, 3, 0.45)
    crack = smooth(1.2, 0.0, edge + 2.0 * np.abs(noise(203, 8, 60)))
    crack = crack * smooth(0.0, 0.4, noise(204, 1, 5) * 0.5 + 0.5)
    h = 0.5 + 0.06 * arcs + 0.05 * trowel + 0.03 * noise(205, 40, 200, 0.5) - 0.25 * crack
    h = np.clip(blur(h, 0.8), 0, 1)
    base = palette([[176, 170, 158], [192, 186, 172], [204, 196, 180]], noise(206, 1, 6) * 0.5 + 0.5)
    col = base * (0.97 + 0.06 * trowel + 0.04 * arcs)[..., None]
    col = col * (1 - 0.35 * crack)[..., None]
    col = paint(col, 207, 0.05)
    spec = 0.06 + 0.08 * trowel
    save(root, "concrete", col, h, spec, 4.0)


def leaded(seed):
    """Diamond panes of leaded glass: the distance to the lead, and which
    pane."""
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    k = N / 6
    u, v = (x + y * 0.5) / k, (x - y * 0.5) / k      # (whole diamonds across the tile both ways)
    fu, fv = u - np.floor(u), v - np.floor(v)
    d = np.minimum(np.minimum(fu, 1 - fu), np.minimum(fv, 1 - fv)) * k
    ident = (np.floor(u) * 31 + np.floor(v) * 7).astype(int) % 64
    return d, ident


def glass(root):
    # leaded window glass: diamond panes, pale green and clear, a little
    # wavy, between dark lead came
    d, ident = leaded(211)
    lead = smooth(5.0, 3.0, d)
    wavy = noise(212, 3, 20)
    tint = palette([[196, 222, 214], [214, 232, 226], [186, 214, 212], [222, 230, 214]], per_id(ident, 213, 64))
    col = tint * (0.95 + 0.08 * wavy)[..., None]
    col = mix(col, [70, 72, 76], lead)
    h = 0.5 + 0.08 * wavy + 0.25 * lead
    h = np.clip(blur(h, 0.8), 0, 1)
    spec = 0.9 - 0.6 * lead
    save(root, "glass", col, h, spec, 4.0)
    # lit from behind (lit_glass): the panes glow, the lead doesn't
    glow = (tint * (0.85 + 0.15 * wavy)[..., None]) * (1 - lead)[..., None]
    save_glow(root, "glass", glow)


def shutters(root):
    # wooden shutters painted a soft green, closed: two leaves of boards
    # held by a frame and a Z brace, the paint worn to the wood at edges
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    leaf = N / 2
    lx = x % leaf
    nb = 5
    bw = leaf / nb
    fxb = lx % bw
    board = np.minimum(fxb, bw - fxb) - 1.5
    frame = np.minimum(np.minimum(lx, leaf - lx), np.minimum(y, N - y))
    rail = np.minimum(np.abs(y - N * 0.15), np.abs(y - N * 0.85))
    # the brace, from the bottom rail up to the top one
    t = (y - N * 0.15) / (N * 0.7)
    brace_x = leaf * 0.12 + t * leaf * 0.76
    brace = np.abs(lx - brace_x) * 0.75
    inbrace = (t > 0) & (t < 1)
    batten = np.minimum(rail - 24, np.where(inbrace, brace - 20, 1e3))
    onbatten = batten < 0
    grain = noise(221, 30, 300, 0.7, aniso=(0.05, 1.0))
    h = 0.45 + 0.3 * smooth(0, 4, board) + 0.05 * grain
    h = np.where(onbatten, 0.85 + 0.05 * grain, h)
    h = np.where(frame < 6, 0.3, h)
    h = np.clip(blur(h, 0.8), 0, 1)
    paint_c = np.array([118, 150, 118], float) * (0.95 + 0.08 * noise(222, 1, 6))[..., None]
    wood = np.array([172, 156, 128], float) * (0.9 + 0.15 * grain)[..., None]   # bare wood, weathered pale
    edge = np.minimum(np.where(onbatten, -batten, 1e3), np.abs(board) + 0.5)
    wear = smooth(0.74, 0.86, noise(223, 3, 24) * 0.5 + 0.5 + 0.3 * smooth(6, 0, edge))
    col = mix(paint_c, wood, wear)
    col = col * (0.75 + 0.25 * smooth(-1, 4, board))[..., None]
    # the battens stand out: lit on top, a shadow under them
    below = np.roll(onbatten, 10, axis=0) & ~onbatten
    col = np.where(onbatten[..., None], col * 1.12, col)
    col = np.where(below[..., None], col * 0.72, col)
    col = np.where((frame < 6)[..., None], col * 0.6, col)
    col = paint(col, 224, 0.05)
    spec = 0.10 + 0.15 * (1 - wear)
    save(root, "shutters", col, h, spec, 6.0)


def lamp(root):
    # a lantern's pane: frosted glass in a dark iron frame, a warm light
    # behind it, brightest in the middle
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    cx, cy = (x - N / 2) / (N / 2), (y - N / 2) / (N / 2)
    # four panes in the frame
    bar = np.minimum(np.abs(x - N / 2), np.abs(y - N / 2))
    rim = np.minimum(np.minimum(x, N - x), np.minimum(y, N - y))
    iron = (bar < 14) | (rim < 28)
    frost = noise(231, 10, 80, 0.6)
    r = np.hypot(cx, cy)
    light = np.clip(1.0 - 0.55 * r ** 2, 0, 1)
    pane = np.array([246, 226, 180], float) * (0.85 + 0.1 * frost + 0.1 * light)[..., None]
    ironc = np.array([54, 50, 48], float) * (0.9 + 0.2 * noise(232, 6, 40))[..., None]
    col = np.where(iron[..., None], ironc, pane)
    col = paint(col, 233, 0.03)
    h = np.where(iron, 0.8, 0.45 + 0.03 * frost)
    h = np.clip(blur(h, 1.0), 0, 1)
    spec = np.where(iron, 0.35, 0.6)
    save(root, "lamp", col, h, spec, 5.0)
    glow = np.where(iron[..., None], 0.0, np.array([255, 214, 150], float) * (0.55 + 0.45 * light)[..., None])
    save_glow(root, "lamp", glow)


def cloth(root):
    # canvas for awnings and banners: broad stripes of cream and brick red,
    # the weave showing, soft folds
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    stripes = 8
    sx = (x / (N / stripes)) % 1.0
    red = smooth(0.47, 0.5, sx) * smooth(1.0, 0.97, sx) + smooth(0.03, 0.0, sx)
    weave = 0.5 + 0.25 * np.sin(x * math.pi / 2.5) * np.sin(y * math.pi / 2.5)
    folds = noise(241, 1, 5, 1.0, aniso=(0.4, 1.0))
    cream = np.array([236, 224, 198], float)
    brick = np.array([188, 82, 62], float)
    col = mix(cream, brick, red)
    col = col * (0.94 + 0.08 * weave + 0.10 * folds)[..., None]
    col = paint(col, 242, 0.04)
    h = np.clip(0.5 + 0.12 * weave + 0.25 * folds, 0, 1)
    spec = 0.05 + 0.04 * weave
    save(root, "cloth", col, h, spec, 3.0)


def ice(root):
    # pale blue ice, clouded white in it, a few long straight cracks that
    # catch the light, and its surface glossy
    ident, edge, off = voronoi(251, 3, 3, 0.45)
    crack = smooth(2.0, 0.0, edge + 1.5 * np.abs(noise(252, 6, 40)))
    crack = crack * smooth(0.0, 0.5, noise(253, 1, 4) * 0.5 + 0.5)
    fine = smooth(1.2, 0.0, np.abs(noise(254, 4, 30, aniso=(1.0, 0.4))) * 60)
    cloud = noise(255, 1, 8) * 0.5 + 0.5
    deep = noise(256, 2, 14) * 0.5 + 0.5
    col = palette([[150, 196, 222], [190, 222, 238], [226, 240, 248]], 0.3 + 0.6 * cloud)
    col = mix(col, [120, 170, 204], 0.3 * smooth(0.5, 0.9, deep))
    col = mix(col, [246, 250, 252], 0.75 * crack + 0.35 * fine)
    col = paint(col, 257, 0.03)
    h = np.clip(0.55 + 0.05 * cloud - 0.35 * crack - 0.1 * fine, 0, 1)
    h = blur(h, 0.8)
    spec = 0.75 + 0.2 * cloud - 0.3 * crack
    save(root, "ice", col, h, spec, 4.0)


def mud(root):
    # thick mud, warm chocolate, in lumps and folds, wet and shining in the
    # hollows where water stands
    lumps = 0.6 * noise(261, 3, 16) + 0.4 * noise(262, 10, 50)
    folds = np.sin(noise(263, 2, 10, aniso=(1.0, 0.5)) * 8.0) * 0.5 + 0.5
    h = np.clip(0.5 + 0.30 * lumps + 0.10 * folds, 0, 1)
    h = blur(h, 1.2)
    puddle = smooth(0.38, 0.30, h)
    col = palette([[84, 56, 36], [108, 74, 46], [128, 92, 58]], 0.25 + 0.7 * smooth(0.3, 0.8, h))
    col = col * (0.78 + 0.40 * smooth(0.35, 0.75, h))[..., None]     # the lumps lit, the folds in shade
    col = mix(col, [64, 46, 34], 0.6 * puddle)
    col = paint(col, 264, 0.05)
    spec = 0.10 + 0.25 * folds * (1 - puddle) + 0.75 * puddle
    save(root, "mud", col, h, spec, 7.0)


def quicksand(root):
    # wet sand, darker and golden, in soft swirling ripples, a wet sheen
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    swirl = 80 * noise(271, 1, 4)
    phase = (y * 0.6 + x * 0.4 + swirl) * (2 * math.pi / (N / 14))
    ripple = 0.5 + 0.5 * np.sin(phase)
    h = np.clip(0.4 + 0.25 * ripple + 0.08 * noise(272, 3, 24), 0, 1)
    h = blur(h, 1.5)
    col = palette([[142, 112, 70], [164, 132, 84], [182, 150, 98]], noise(273, 1, 6) * 0.5 + 0.5)
    col = col * (0.92 + 0.12 * ripple)[..., None]
    col = paint(col, 274, 0.04)
    spec = 0.35 + 0.35 * (1 - ripple) + 0.2 * smooth(0.5, 0.9, noise(275, 2, 12) * 0.5 + 0.5)
    save(root, "quicksand", col, h, spec, 4.0)


def embers(root):
    # lumps of soft grey ash and charcoal, glowing orange and yellow in the
    # cracks between them, warmer at the edges of the lumps
    ident, edge, off = voronoi(281, 7, 7, 0.45)
    cells = 49
    e = edge - 3.5 + 2.0 * noise(282, 6, 40)
    lump = smooth(0, 14, e)
    h = np.where(e > 0, 0.35 + 0.45 * lump + 0.05 * noise(283, 20, 100), 0.15)
    h = np.clip(blur(h, 1.0), 0, 1)
    ash = palette([[92, 86, 82], [124, 116, 108], [150, 142, 132], [70, 64, 62]], per_id(ident, 284, cells))
    ash = ash * (0.88 + 0.16 * lump)[..., None]
    rim = smooth(10, 0, e) * (e > 0)
    col = mix(ash, [176, 92, 52], 0.5 * rim)
    col = np.where((e > 0)[..., None], col, np.array([220, 120, 50], float))
    col = paint(col, 285, 0.05)
    spec = 0.04 + 0.04 * lump
    save(root, "embers", col, h, spec, 7.0)
    # the glow: bright yellow deep in the cracks, orange out to the rims
    hot = smooth(1.0, -3.0, e)
    warm = smooth(12.0, 0.0, e) * 0.4
    glow = mix(np.array([230, 100, 30], float) * warm[..., None], [255, 214, 120], hot)
    glow = glow * np.maximum(hot, warm)[..., None] / np.maximum(np.maximum(hot, warm), 1e-3)[..., None]
    save_glow(root, "embers", glow)


def resin(root):
    # resin, thick and sticky: deep amber, lighter where it is thin and the
    # light comes through, drops standing on it, glossy
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    flow = noise(291, 1, 6, aniso=(0.5, 1.0)) * 0.5 + 0.5
    ident, edge, off = voronoi(292, 6, 6, 0.5)
    r = np.linalg.norm(off, axis=-1)
    size = 18 + 20 * per_id(ident, 293, 36)
    keep = per_id(ident, 294, 36) > 0.45
    drop = np.clip(1 - (r / size) ** 2, 0, 1) * keep
    h = np.clip(0.4 + 0.15 * flow + 0.4 * np.sqrt(drop), 0, 1)
    h = blur(h, 1.0)
    col = palette([[120, 58, 14], [170, 92, 22], [214, 142, 46]], 0.2 + 0.6 * flow)
    col = mix(col, [236, 176, 76], 0.5 * drop)
    # a bright glint on each drop, up and to the left
    g = np.hypot(off[..., 0] + size * 0.3, off[..., 1] + size * 0.3)
    col = mix(col, [255, 236, 190], smooth(size * 0.25, 0.0, g) * keep * 0.8)
    col = paint(col, 295, 0.03)
    spec = 0.7 + 0.25 * drop
    save(root, "resin", col, h, spec, 5.0)


def mushroom(root):
    # a mushroom's cap: warm red, soft cream spots raised on it, each its
    # own size, the skin a little satiny
    ident, edge, off = voronoi(301, 5, 5, 0.45)
    r = np.linalg.norm(off, axis=-1)
    size = 30 + 34 * per_id(ident, 302, 25)
    wob = 1 + 0.18 * noise(303, 10, 60)
    spot = smooth(size * wob, size * wob - 6, r) * (per_id(ident, 304, 25) > 0.2)
    dome = np.clip(1 - (r / np.maximum(size, 1)) ** 2, 0, 1) * spot
    skin = noise(305, 2, 16) * 0.5 + 0.5
    h = np.clip(0.45 + 0.08 * skin + 0.35 * dome, 0, 1)
    h = blur(h, 1.0)
    red = palette([[176, 44, 32], [206, 64, 42], [226, 92, 56]], skin)
    col = mix(red, np.array([240, 228, 204]) * (0.92 + 0.1 * dome)[..., None], spot)
    col = paint(col, 306, 0.04)
    spec = 0.25 + 0.15 * skin - 0.15 * spot
    save(root, "mushroom", col, h, spec, 6.0)


def window(root):
    # a window: a frame of painted wood, soft green as the shutters, four
    # panes of old glass reflecting the sky, a light streak across them;
    # lit from inside (window_g), the panes glow warm, brightest in the
    # middle
    y, x = np.mgrid[0:N, 0:N].astype(float) + 0.5
    rim = np.minimum(np.minimum(x, N - x), np.minimum(y, N - y))
    bar = np.minimum(np.abs(x - N / 2), np.abs(y - N / 2))
    frame_w, bar_w = 96, 26
    wood = (rim < frame_w) | (bar < bar_w)
    bev = np.minimum(rim - frame_w, bar - bar_w)              # inside a pane: > 0
    grain = noise(311, 30, 300, 0.7, aniso=(1.0, 0.05))
    paint_c = np.array([110, 146, 116], float) * (0.94 + 0.1 * grain)[..., None]
    frame_h = 0.75 + 0.1 * smooth(0, 20, np.minimum(rim, frame_w * 2 - rim)) + 0.03 * grain
    wave = noise(312, 2, 12)
    streak = smooth(0.12, 0.0, np.abs(((x + y) / N * 1.5) % 1.0 - 0.35)) * 0.6
    sky = palette([[86, 108, 124], [120, 146, 162], [168, 190, 200]], 0.35 + 0.3 * (1 - y / N) + 0.1 * wave)
    glass_c = mix(sky, [226, 236, 238], streak)
    col = np.where(wood[..., None], paint_c, glass_c)
    # the putty and shadow round each pane
    col = np.where(((bev > 0) & (bev < 8))[..., None], col * 0.7, col)
    col = paint(col, 313, 0.03)
    h = np.where(wood, frame_h, 0.3 + 0.02 * wave)
    h = np.clip(blur(h, 1.2), 0, 1)
    spec = np.where(wood, 0.2, 0.9)
    save(root, "window", col, h, spec, 5.0)
    cx, cy = (x - N / 2) / (N / 2), (y - N / 2) / (N / 2)
    light = np.clip(1.0 - 0.6 * (cx * cx + cy * cy), 0, 1)
    glow = np.where(wood[..., None], 0.0, np.array([255, 200, 130], float) * (0.5 + 0.5 * light)[..., None])
    save_glow(root, "window", glow)


def grass_blades(root):
    """The blades of the grass that grows on a material (texgrass): a strip
    of 512 by 128, seen from the side, repeating left to right, the ground
    at the bottom, transparent where there is none. Sage and yellowing
    greens, as the lawn."""
    from PIL import ImageDraw
    rnd = np.random.default_rng(321)
    W, H = 512, 128
    big = 4
    im = Image.new("RGBA", (W * big, H * big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    greens = [(92, 116, 64), (112, 136, 72), (134, 150, 80), (150, 156, 86), (166, 160, 92)]
    for _ in range(240):
        x = rnd.uniform(0, W)
        h = rnd.uniform(0.45, 1.0) * H
        w = rnd.uniform(2.5, 5.0)
        lean = rnd.uniform(-0.35, 0.35) * h
        tipc = np.array(greens[rnd.integers(0, len(greens))], float)
        basec = tipc * 0.55
        steps = 12
        for k in range(steps):
            t0, t1 = k / steps, (k + 1) / steps
            def at(t, side):
                cx = x + lean * t * t
                half = w * (1 - t) * 0.5
                return ((cx + side * half) * big, (H - h * t) * big)
            c = basec + (tipc - basec) * t1
            fill = tuple(int(v) for v in c) + (255,)
            for dx in (-W, 0, W):
                pts = [at(t0, -1), at(t0, 1), at(t1, 1), at(t1, -1)]
                d.polygon([(px + dx * big, py) for px, py in pts], fill=fill)
    out = os.path.join(root, "media", "textures", "elseways")
    im.resize((W, H), Image.LANCZOS).save(os.path.join(out, "grass_blades.png"), optimize=True)


MATERIALS = {"cobbles": cobbles, "brick": brick, "planks": planks, "roof_tiles": roof_tiles,
             "grass": grass, "dirt": dirt, "stone": stone, "wall": wall, "old_wood": old_wood,
             "varnished_wood": varnished_wood, "bark": bark, "rock": rock, "scree": scree, "sand": sand,
             "snow": snow, "metal": metal, "tiles": tiles, "marble": marble,
             "concrete": concrete, "glass": glass, "shutters": shutters, "lamp": lamp, "cloth": cloth, "ice": ice, "mud": mud,
             "quicksand": quicksand, "embers": embers, "resin": resin, "mushroom": mushroom,
             "window": window, "grass_blades": grass_blades}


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
