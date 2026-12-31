#!/usr/bin/env python3
"""Make the map models of ews that are made of simple shapes: windows to
put on walls, with a wooden frame, a stone sill and lintel, and panes that
glow (lit windows at night: the day and night script turns their glow up
and down with daynight_modelglow).

    python3 tools/make_models.py

writes media/models/elseways/<name>/ (tris.obj, obj.cfg) for each model, and
their textures, media/models/elseways/windows_skin.png and _masks.png, made
from the textures of the named materials (varnished_wood, stone,
metal). A window's middle is the model's origin and its back is on the
wall: placed on a wall's face, facing out, it stands out of it.

  window            a window of four panes, 16 wide, 22 high
  window_arch       the same with a round top
  window_shutters   with open shutters, 32 wide
  <window>_always   the same window under another name, which the day and
                    night script leaves lit (indoors)
  lantern           a lantern on an iron arm out of the wall
  streetlamp        a street lamp: an iron post with a lantern on top, 67 high
  <lamp>_lit        the glass and the floor of a lamp's lantern, in the same
                    place, which cast no shadows: its light is inside
  hand_lantern      a lantern carried in the hand, hanging from its handle;
                    hand_lantern_dark the same, not lit
  key               a big old key, held by its bow
"""

import math
import os
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import materials

MEDIA = os.path.join(HERE, "..", "media")
OUT = os.path.join(MEDIA, "models", "elseways")
ATLAS = 256
# where each material is in the textures: u0, v0, u1, v1 (v down)
REGIONS = {"wood": (0, 0, 0.5, 0.5), "stone": (0.5, 0, 1, 0.5),
           "glass": (0, 0.5, 0.5, 1), "iron": (0.5, 0.5, 1, 1)}
# the masks: red is how shiny, green how much it glows, blue reflection
MASKS = {"wood": (40, 0, 0), "stone": (25, 0, 0), "glass": (200, 255, 0), "iron": (160, 0, 0)}
SOURCES = {"wood": "varnished_wood", "stone": "stone", "iron": "metal"}
GLOW = 450      # percent; the glass is dark by day and glows warm at night


class Mesh:
    """Triangles in the game's axes (x east, y north: out of the wall, z
    up), each with its material."""

    def __init__(self):
        self.tris = []   # (material, [(pos, uv)] * 3)

    def quad(self, mat, a, b, c, d, scale=32.0):
        """A four-sided face a b c d, its texture by size: 32 units across
        is all of its material's part of the textures."""
        def uv(p, o, du, dv):
            rel = [p[i] - o[i] for i in range(3)]
            return (sum(rel[i] * du[i] for i in range(3)) / scale, sum(rel[i] * dv[i] for i in range(3)) / scale)
        e1 = [b[i] - a[i] for i in range(3)]
        e2 = [d[i] - a[i] for i in range(3)]
        l1 = math.sqrt(sum(v * v for v in e1)) or 1
        l2 = math.sqrt(sum(v * v for v in e2)) or 1
        du = [v / l1 for v in e1]
        dv = [v / l2 for v in e2]
        pts = [(p, uv(p, a, du, dv)) for p in (a, b, c, d)]
        self.tris.append((mat, [pts[0], pts[1], pts[2]]))
        self.tris.append((mat, [pts[0], pts[2], pts[3]]))

    def box(self, mat, x0, y0, z0, x1, y1, z1, skip=()):
        """A box, all but the face on the wall (y0) and those in skip ("top",
        "bottom"): a face against another's, in the same place, flickers
        between the two as the camera moves."""
        self.quad(mat, (x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1))     # front
        if "top" not in skip:
            self.quad(mat, (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1))
        if "bottom" not in skip:
            self.quad(mat, (x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0))
        self.quad(mat, (x0, y0, z0), (x0, y1, z0), (x0, y1, z1), (x0, y0, z1))     # west
        self.quad(mat, (x1, y1, z0), (x1, y0, z0), (x1, y0, z1), (x1, y1, z1))     # east

    def solid(self, mat, x0, y0, z0, x1, y1, z1):
        """A box with all its faces, standing free."""
        self.box(mat, x0, y0, z0, x1, y1, z1)
        self.quad(mat, (x1, y0, z0), (x0, y0, z0), (x0, y0, z1), (x1, y0, z1))     # back

    def obj(self):
        """The OBJ, whose axes the engine reads as (z, -x, y)."""
        lines, n = [], 0
        for mat, tri in self.tris:
            a, b, c = [p for p, _ in tri]
            e1 = [b[i] - a[i] for i in range(3)]
            e2 = [c[i] - a[i] for i in range(3)]
            nx, ny, nz = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
            ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1
            u0, v0, u1, v1 = REGIONS[mat]
            for p, (u, v) in tri:
                lines.append("v %.4f %.4f %.4f" % (-p[1], p[2], p[0]))
                # in its part of the textures, repeated by folding back and
                # forth so that it doesn't run into the next part
                fu, fv = u % 2.0, v % 2.0
                fu = fu if fu <= 1 else 2 - fu
                fv = fv if fv <= 1 else 2 - fv
                fu = 0.02 + 0.96 * fu
                fv = 0.02 + 0.96 * fv
                lines.append("vt %.5f %.5f" % (u0 + (u1 - u0) * fu, 1 - (v0 + (v1 - v0) * fv)))
                lines.append("vn %.4f %.4f %.4f" % (-ny / ln, nz / ln, nx / ln))
            lines.append("f %d/%d/%d %d/%d/%d %d/%d/%d" % (n + 1, n + 1, n + 1, n + 2, n + 2, n + 2, n + 3, n + 3, n + 3))
            n += 3
        return "g window\n" + "\n".join(lines) + "\n"


def frame(m, w, h, top_round=False):
    """The window's frame, panes, sill and lintel: w wide, h high, its
    middle at the origin."""
    x0, x1, z0, z1 = -w / 2.0, w / 2.0, -h / 2.0, h / 2.0
    t = 2.0          # the frame's width
    r = w / 2.0      # the round top's radius
    zr = z1 - r if top_round else z1     # where the straight sides end
    # the sides and the bottom of the frame
    # (their bottoms are on the sill, their tops under the lintel or the arch)
    m.box("wood", x0, 0, z0, x0 + t, 1.5, zr, skip=("top", "bottom"))
    m.box("wood", x1 - t, 0, z0, x1, 1.5, zr, skip=("top", "bottom"))
    m.box("wood", x0 + t, 0, z0, x1 - t, 1.5, z0 + t, skip=("bottom",))
    glass_top = zr if top_round else z1 - t
    if top_round:
        # an arch of short pieces, and the glass under it a fan
        n = 10
        for i in range(n):
            a0, a1 = math.pi * i / n, math.pi * (i + 1) / n
            p = [(math.cos(a) * rr, math.sin(a) * rr + zr) for a in (a0, a1) for rr in (r, r - t)]
            (ox0, oz0), (ix0, iz0), (ox1, oz1), (ix1, iz1) = p
            m.quad("wood", (ox0, 1.5, oz0), (ix0, 1.5, iz0), (ix1, 1.5, iz1), (ox1, 1.5, oz1))
            m.quad("wood", (ox0, 0, oz0), (ox0, 1.5, oz0), (ox1, 1.5, oz1), (ox1, 0, oz1))
            g = [(math.cos(a) * (r - t), math.sin(a) * (r - t) + zr) for a in (a0, a1)]
            m.tris.append(("glass", [((0, 0.75, zr), (0.5, 0.5)),
                                     ((g[0][0], 0.75, g[0][1]), (0.5 + g[0][0] / 32, 0.5 - g[0][1] / 32)),
                                     ((g[1][0], 0.75, g[1][1]), (0.5 + g[1][0] / 32, 0.5 - g[1][1] / 32))]))
        # the stone of the arch round it
        for i in range(n):
            a0, a1 = math.pi * i / n, math.pi * (i + 1) / n
            p = [(math.cos(a) * rr, math.sin(a) * rr + zr) for a in (a0, a1) for rr in (r + 2.5, r)]
            (ox0, oz0), (ix0, iz0), (ox1, oz1), (ix1, iz1) = p
            m.quad("stone", (ix0, 1.0, iz0), (ix1, 1.0, iz1), (ox1, 1.0, oz1), (ox0, 1.0, oz0))
            m.quad("stone", (ox0, 0, oz0), (ox0, 1.0, oz0), (ox1, 1.0, oz1), (ox1, 0, oz1))
    else:
        m.box("wood", x0 + t, 0, z1 - t, x1 - t, 1.5, z1, skip=("top",))
        m.box("stone", x0 - 1, 0, z1, x1 + 1, 1.5, z1 + 1.5)               # the lintel
    # the glass, a little in, and the bars across it: the glass 0.75 out
    # from the wall, not less (closer, far from the origin of a big world,
    # the two fight for the same depth and flicker)
    m.quad("glass", (x0 + t, 0.75, z0 + t), (x1 - t, 0.75, z0 + t), (x1 - t, 0.75, glass_top), (x0 + t, 0.75, glass_top))
    bar = 0.5
    m.box("wood", -bar, 0, z0 + t, bar, 1.0, (zr + r - t) if top_round else z1 - t)
    mid = (z0 + t + glass_top) / 2.0
    m.box("wood", x0 + t, 0, mid - bar, x1 - t, 0.9, mid + bar)       # behind the other
    m.box("stone", x0 - 1.5, 0, z0 - 1.5, x1 + 1.5, 3.0, z0)                 # the sill


def shutters(m, w, h):
    """Two shutters, open against the wall on each side."""
    x0, x1, z0, z1 = -w / 2.0, w / 2.0, -h / 2.0 + 1, h / 2.0 - 1
    for a, b in ((x0 - w / 2.0 - 0.5, x0 - 0.5), (x1 + 0.5, x1 + w / 2.0 + 0.5)):
        m.box("wood", a, 0, z0, b, 0.75, z1)
        # boards across, hardly standing out: thin edges catch the light a
        # pixel at a time, and shimmer as the camera moves
        for k in range(4):
            z = z0 + (k + 0.5) * (z1 - z0) / 4.0
            m.quad("wood", (a + 0.5, 0.85, z - 0.6), (b - 0.5, 0.85, z - 0.6), (b - 0.5, 0.85, z + 0.6), (a + 0.5, 0.85, z + 0.6))
    m.box("iron", x0 - 2, 0, z0 + 2, x0 - 1, 1.0, z0 + 3)                  # their hinges
    m.box("iron", x1 + 1, 0, z0 + 2, x1 + 2, 1.0, z0 + 3)


def lantern(m, lit, cx, cy, z0, w=7.0, h=9.0):
    """A lantern of iron and glowing glass, its bottom at z0: four panes,
    iron at its corners, a floor and a roof with a knob. Its light is in
    it: what of it is round the light, the glass, the corners and the floor,
    goes in lit, a model that casts no shadows (so near the light, the
    corners cast wide wedges of shadow across the ground); the roof casts
    its shadow up the wall."""
    hw = w / 2.0
    x0, x1, y0, y1 = cx - hw, cx + hw, cy - hw, cy + hw
    z1 = z0 + h
    # the glass, a little inside the corners
    g = 0.4
    lit.quad("glass", (x0 + g, y1 - g, z0 + 1), (x1 - g, y1 - g, z0 + 1), (x1 - g, y1 - g, z1 - 1), (x0 + g, y1 - g, z1 - 1))
    lit.quad("glass", (x1 - g, y0 + g, z0 + 1), (x0 + g, y0 + g, z0 + 1), (x0 + g, y0 + g, z1 - 1), (x1 - g, y0 + g, z1 - 1))
    lit.quad("glass", (x0 + g, y0 + g, z0 + 1), (x0 + g, y1 - g, z0 + 1), (x0 + g, y1 - g, z1 - 1), (x0 + g, y0 + g, z1 - 1))
    lit.quad("glass", (x1 - g, y1 - g, z0 + 1), (x1 - g, y0 + g, z0 + 1), (x1 - g, y0 + g, z1 - 1), (x1 - g, y1 - g, z1 - 1))
    c = 0.8
    for x, y in ((x0, y0), (x1 - c, y0), (x0, y1 - c), (x1 - c, y1 - c)):
        lit.solid("iron", x, y, z0 + 1, x + c, y + c, z1 - 1)
    lit.solid("iron", x0 - 0.5, y0 - 0.5, z0, x1 + 0.5, y1 + 0.5, z0 + 1)          # floor
    m.solid("iron", x0 - 1, y0 - 1, z1 - 1, x1 + 1, y1 + 1, z1)                    # roof
    m.solid("iron", x0 + 1, y0 + 1, z1, x1 - 1, y1 - 1, z1 + 1.5)
    m.solid("iron", cx - 0.75, cy - 0.75, z1 + 1.5, cx + 0.75, cy + 0.75, z1 + 3)  # knob


def wall_lantern(m, lit):
    """lantern: a lantern on an iron arm out of the wall; its middle is 12
    out of the wall and the origin, at the wall, is level with it."""
    m.box("iron", -2, 0, -1, 2, 0.75, 7)                      # the plate on the wall
    m.box("iron", -0.6, 0.75, 4.5, 0.6, 12, 5.7)              # the arm
    m.solid("iron", -0.4, 11.6, 0.0, 0.4, 12.4, 5.7)          # down to the lantern
    lantern(m, lit, 0, 12, -10, 6, 8)


def street_lamp(m, lit):
    """streetlamp: an iron post with a lantern on top; the origin is at its
    foot. The lantern's middle is 62 up."""
    m.solid("iron", -3, -3, 0, 3, 3, 4)                        # the foot
    m.solid("iron", -2, -2, 4, 2, 2, 7)
    m.solid("iron", -1, -1, 7, 1, 1, 54)                       # the post
    lit.solid("iron", -2.5, -2.5, 54, 2.5, 2.5, 56)            # under the lantern
    lantern(m, lit, 0, 0, 56, 8, 11)


def hand_lantern(m):
    """hand_lantern: a lantern carried by its handle: the origin is where the
    hand holds it, the lantern hangs under it (as held: up is up, and it
    faces where the one who carries it faces, +y)."""
    m.solid("iron", -1.2, -0.25, -0.5, 1.2, 0.25, 0)            # the handle
    m.solid("iron", -1.2, -0.25, -2.2, -0.8, 0.25, -0.5)         # and its sides
    m.solid("iron", 0.8, -0.25, -2.2, 1.2, 0.25, -0.5)
    lantern(m, m, 0, 0, -7.2, 2.4, 3.0)                          # its knob's top at -1.2


def key(m):
    """key: a big old key held by its bow: the origin is in the hand, the
    shaft points ahead (+y)."""
    m.solid("iron", -1.0, -1.0, -0.3, 1.0, -0.6, 0.3)            # the bow: a ring of four bars
    m.solid("iron", -1.0, 0.6, -0.3, 1.0, 1.0, 0.3)
    m.solid("iron", -1.0, -0.6, -0.3, -0.6, 0.6, 0.3)
    m.solid("iron", 0.6, -0.6, -0.3, 1.0, 0.6, 0.3)
    m.solid("iron", -0.25, 1.0, -0.25, 0.25, 6.0, 0.25)          # the shaft
    m.solid("iron", 0.25, 4.6, -0.25, 1.3, 5.2, 0.25)            # the bit
    m.solid("iron", 0.25, 5.4, -0.25, 1.0, 6.0, 0.25)


MODELS = {
    "hand_lantern": hand_lantern,
    "key": key,
    "window": lambda m: frame(m, 16, 22),
    "window_arch": lambda m: frame(m, 16, 26, top_round=True),
    "window_shutters": lambda m: (frame(m, 16, 22), shutters(m, 16, 22)),
}
# lamps: their light is in them; <name>_lit is the part that would hide it
# (its glass, its floor), which casts no shadows
LAMPS = {
    "lantern": wall_lantern,
    "streetlamp": street_lamp,
}


def textures():
    skin = Image.new("RGB", (ATLAS, ATLAS))
    masks = Image.new("RGB", (ATLAS, ATLAS))
    half = ATLAS // 2
    for mat, (u0, v0, u1, v1) in REGIONS.items():
        box = (int(u0 * ATLAS), int(v0 * ATLAS))
        if mat in SOURCES:
            im = Image.open(os.path.join(MEDIA, materials.textures(SOURCES[mat])[0])).convert("RGB")
            w, h = im.size
            im = im.crop((0, 0, min(w, h) // 2, min(w, h) // 2)).resize((half, half), Image.LANCZOS)
        else:
            # glass: dark and warm, a little lighter in the middle; by night
            # its glow (its colour times GLOW percent) is a warm light
            im = Image.new("RGB", (half, half))
            px = im.load()
            for y in range(half):
                for x in range(half):
                    d = math.hypot(x - half / 2, y - half / 2) / half
                    k = 1.0 - 0.5 * d
                    px[x, y] = (int(64 * k), int(48 * k), int(28 * k))
        skin.paste(im, box)
        masks.paste(Image.new("RGB", (half, half), MASKS[mat]), box)
    skin.save(os.path.join(OUT, "windows_skin.png"))
    masks.save(os.path.join(OUT, "windows_masks.png"))


def write(name, m, shadow=True):
    d = os.path.join(OUT, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "tris.obj"), "w") as f:
        f.write(m.obj())
    with open(os.path.join(d, "obj.cfg"), "w") as f:
        f.write("objload tris.obj\n"
                "objskin * ../windows_skin.png ../windows_masks.png\n"
                "mdlglow %d 0 0\n"
                "mdlbrightglow 1\n"
                "mdlcullface 0\n"
                "mdlcollide 0\n" % GLOW + ("" if shadow else "mdlshadow 0\n"))
    print("wrote %s: %d triangles" % (d, len(m.tris)))


def main():
    os.makedirs(OUT, exist_ok=True)
    textures()
    for name, make in LAMPS.items():
        m, lit = Mesh(), Mesh()
        make(m, lit)
        write(name, m)
        write(name + "_lit", lit, shadow=False)
    for name, make in MODELS.items():
        m = Mesh()
        make(m)
        d = os.path.join(OUT, name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "tris.obj"), "w") as f:
            f.write(m.obj())
        with open(os.path.join(d, "obj.cfg"), "w") as f:
            f.write("objload tris.obj\n"
                    "objskin * ../windows_skin.png ../windows_masks.png\n"
                    "mdlglow %d 0 0\n"
                    "mdlbrightglow 1\n"
                    "mdlcullface 0\n"
                    "mdlcollide 0\n" % GLOW)
        print("wrote %s: %d triangles" % (d, len(m.tris)))
        if name == "hand_lantern":
            # the same lantern, not lit: its glass doesn't glow
            d = os.path.join(OUT, name + "_dark")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "obj.cfg"), "w") as f:
                f.write("objload ../%s/tris.obj\n"
                        "objskin * ../windows_skin.png ../windows_masks.png\n"
                        "mdlglow 0 0 0\n"
                        "mdlcullface 0\n"
                        "mdlcollide 0\n" % name)
        if name.startswith("window"):
            # the same window, under another name: always lit (indoors),
            # as the day and night script lights by model
            d = os.path.join(OUT, name + "_always")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "obj.cfg"), "w") as f:
                f.write("objload ../%s/tris.obj\n"
                        "objskin * ../windows_skin.png ../windows_masks.png\n"
                        "mdlglow %d 0 0\n"
                        "mdlbrightglow 1\n"
                        "mdlcullface 0\n"
                        "mdlcollide 0\n" % (name, GLOW))


if __name__ == "__main__":
    main()
