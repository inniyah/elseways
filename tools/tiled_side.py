#!/usr/bin/env python3
"""A level seen from the side, drawn in Tiled, made into a map for the
platformer: a path from west to east, drawn as the player sees it, left to
right and bottom to top, in tiles of the named materials (materiales.tsx).

    python3 tools/tiled_side.py LEVEL.tmx [ROOT] [mapname] [--watch]

writes, under ROOT (the repository, or your home folder for the engine):
  games/platformer/maps/<mapname>.ogz          the map
  games/platformer/maps/<mapname>-art.cfg      its materials and its path

and adds the map to games/platformer.cfg if it isn't there; mapname is the
map's nombre, or the file's name. In the game: /map <mapname>, and F8 loads
it again. With --watch, it makes the level again whenever it is saved.

Depth is in the layers, from the back to the front (names in Spanish or
English):

  fondo (back)       behind the path: walls, façades, the rock of a cave
  atras (behind)     the back half of the path
  centro (middle)    the whole path, from the back wall to a little in front:
                     the ground, floors, platforms
  delante (ahead)    the front half of the path
  frente (front)     in front of the path: columns, the front wall of a
                     house; when the player is indoors (under a roof) the
                     view is cut open in front of the path, and it goes

Where nothing is under a column's ground, the ground (centro's tiles up from
the bottom row) goes on towards the camera and behind, so that it isn't a
thin shelf. A tile is of the material of its property material, with the
one of arriba (on top) on its top face, if it has one.

  map properties  celda (cell): units of the game a tile is, 16; ancho
                  (width): how far the player can move across the path, 64;
                  hora (hour): the hour the level starts at, for day and
                  night (lamps and lit windows, see tools/README.md); nombre
                  (name); relleno (fill): the material under everything, roca
  objetos         points by their class: inicio (start), moneda (coin), luz
  (objects)       (light: radio, color, grupo); and for all of them,
                  profundidad (depth): atras, centro (by default), delante,
                  fondo, frente, or a number from -1 (back) to 1 (front)
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lamiaemap as lm
import materials
import tiled
import tiled_world as tw
from tiled_world import Problem, es, prop

BASE = 64           # the bottom row stands on this
MARGIN = 32         # world before the first column
SYNONYMS = {"back": "fondo", "behind": "atras", "middle": "centro", "ahead": "delante", "front": "frente",
            "cell": "celda", "hour": "hora", "fill": "relleno", "depth": "profundidad", "light": "luz",
            "radius": "radio", "colour": "color", "group": "grupo", "top": "arriba"}
LAYERS = ("centro", "atras", "delante", "fondo", "frente")


def sp(word):
    w = es(word)
    return SYNONYMS.get(w, w)


def sprop(props, name, default=None):
    for k, v in props.items():
        if sp(k) == name:
            return v
    return default


def colour(value, default=(255, 210, 160)):
    """A colour from Tiled (#aarrggbb or #rrggbb) or "r g b"."""
    if value is None or value == "":
        return default
    v = str(value).strip()
    if v.startswith("#"):
        v = v[1:]
        if len(v) == 8:
            v = v[2:]
        return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))
    parts = v.replace(",", " ").split()
    return tuple(int(float(p)) for p in parts[:3])


def build(path, root, name=None, out=print):
    src = tiled.load(path)
    props = src.properties
    name = name or sprop(props, "nombre") or os.path.splitext(os.path.basename(path))[0]
    cell = int(sprop(props, "celda", 16))
    width = int(sprop(props, "ancho", 64))
    hour = sprop(props, "hora")
    if cell % 8 or cell < 8:
        raise Problem("celda is a multiple of 8 (16, 32 ...)")
    if width % 16 or width < 16:
        raise Problem("ancho is a multiple of 16")
    if src.tilewidth != src.tileheight:
        raise Problem("the tiles must be square")
    unit = cell / float(src.tilewidth)        # units of the game a pixel is
    W, H = src.width, src.height

    # the world: the smallest that holds the level, with the camera 520 in
    # front of the path; the path along y = Y
    long = MARGIN * 2 + W * cell
    size = 1024
    while size < long or size < BASE + H * cell + 64:
        size *= 2
    Y = 384 if size == 1024 else size // 2
    BACK, FRONT = Y - width // 2, Y + width // 2
    bands = {                       # each layer, from y to y
        "fondo": (BACK - 48, BACK - 8),
        "atras": (BACK, Y),
        "centro": (BACK - 8, FRONT + 16),
        "delante": (Y, FRONT),
        "frente": (FRONT + 16, FRONT + 32),
    }

    with open(os.path.join(HERE, "..", "games", "platformer", "maps", "side-art.cfg")) as f:
        art = f.read()
    pal = materials.Palette(art)
    known = set(materials.names())

    def material(n, where):
        n = es(n)
        if n not in known:
            raise Problem("%s: no material '%s' (config/materials.cfg has %s)"
                          % (where, n, ", ".join(sorted(known))))
        return pal(n)

    def tex(tile, where):
        """The slots of a tile: (sides, top), or None for none."""
        if tile is None:
            return None
        m = sprop(tile.properties, "material") or tile.kind
        if not m:
            raise Problem("%s: a tile with no material" % where)
        sides = material(m, where)
        top = sprop(tile.properties, "arriba")
        return (sides, material(top, where)) if top else (sides, sides)

    def zof(row):
        return BASE + (H - 1 - row) * cell

    def xof(col):
        return MARGIN + col * cell

    layers = {}
    for l in src.layers:
        if isinstance(l, tiled.TileLayer):
            k = sp(l.name)
            if k not in LAYERS:
                out("aviso: a tile layer '%s' is none of %s, and left out" % (l.name, ", ".join(LAYERS)))
                continue
            layers[k] = l
    if "centro" not in layers:
        raise Problem("no tile layer 'centro', with the ground and what the player stands on")

    fill = material(sprop(props, "relleno", "roca"), "relleno")
    m = lm.Map.new(size)
    m.fill((0, 0, 0), (size, size, BASE), tex=fill)

    # the ground goes on in front and behind, as high as each column's
    # ground: the tiles of centro up from the bottom row
    centro = layers["centro"]
    for i in range(W):
        top, j = None, H - 1
        while j >= 0 and centro.tile(i, j) is not None:
            top, j = j, j - 1
        if top is None:
            continue
        t = tex(centro.tile(i, top), "centro (%d, %d)" % (i, top))
        z1 = zof(top) + cell
        m.fill((xof(i), FRONT + 16, BASE), (xof(i) + cell, size, z1), tex=t)
        m.fill((xof(i), 0, BASE), (xof(i) + cell, BACK - 8, z1), tex=t)
    # and before the first column and after the last, as they
    for i, x0, x1 in ((0, 0, MARGIN), (W - 1, xof(W), size)):
        j = H - 1
        while j >= 0 and centro.tile(i, j) is not None:
            j -= 1
        if j < H - 1:
            m.fill((x0, 0, BASE), (x1, size, zof(j + 1) + cell), tex=tex(centro.tile(i, j + 1), "centro"))

    # the layers, each row in runs of the same tile
    count = 0
    for k in LAYERS:
        l = layers.get(k)
        if l is None:
            continue
        y0, y1 = bands[k]
        for j in range(H):
            i = 0
            while i < W:
                t = l.tile(i, j)
                if t is None:
                    i += 1
                    continue
                n = i + 1
                while n < W and l.gid(n, j) == l.gid(i, j):
                    n += 1
                m.fill((xof(i), y0, zof(j)), (xof(n), y1, zof(j) + cell), tex=tex(t, "%s (%d, %d)" % (k, i, j)))
                count += n - i
                i = n

    # the objects: where in the world a point of Tiled is
    def where(o):
        px, py = o.points()[0]
        x = MARGIN + px * unit
        z = BASE + (H * src.tileheight - py) * unit
        d = sp(o.get("profundidad", "centro") or "centro")
        if d in bands:
            y = (bands[d][0] + bands[d][1]) / 2.0
        else:
            try:
                y = Y + max(-1.0, min(1.0, float(d))) * width / 2.0
            except ValueError:
                raise Problem("object %d: profundidad is atras, centro, delante, fondo, frente or a number" % o.id)
        return x, y, z

    start, coins, lights = None, 0, 0
    for l in src.layers:
        if not isinstance(l, tiled.ObjectLayer):
            continue
        for o in l.objects:
            kind = sp(o.kind or o.name)
            x, y, z = where(o)
            if kind == "inicio":
                start = (x, y, z)
            elif kind == "moneda":
                m.add_entity("item", (x, y, z), [0, 1], name="coin")
                coins += 1
            elif kind == "luz":
                r, g, b = colour(sprop(o.properties, "color"))
                m.add_entity("light", (x, y, z), [int(sprop(o.properties, "radio", 96)), r, g, b, 0,
                                                    int(sprop(o.properties, "grupo", 0))])
                lights += 1
            elif kind:
                out("aviso: object %d: no class '%s' (inicio, moneda, luz)" % (o.id, o.kind or o.name))
    if start is None:
        # on the ground of the first column that has some
        for i in range(W):
            for j in range(H - 1, -1, -1):
                if centro.tile(i, j) is not None and (j == 0 or centro.tile(i, j - 1) is None):
                    start = (xof(i) + cell / 2.0, Y, zof(j) + cell)
                    break
            if start:
                break
        else:
            start = (MARGIN, Y, BASE)
    m.add_entity("playerstart", (start[0], start[1], start[2] + 4), [270])
    # something for shiny materials to reflect, every so often
    for x in range(MARGIN + 128, xof(W), 384):
        m.add_entity("envmap", (x, Y, BASE + H * cell // 2), [256])
    m.optimize()
    m.vars.update({"atmo": 1, "skylight": 0x505868, "sunlight": 0xE0D0A0,
                   "sunlightpitch": 40.0, "sunlightyaw": 300.0})

    mapdir = os.path.join(root, "games", "platformer", "maps")
    os.makedirs(mapdir, exist_ok=True)
    m.save(os.path.join(mapdir, name + ".ogz.new"))
    art += pal.cfg()
    art += "\n// made by tools/tiled_side.py from %s\n" % os.path.basename(path)
    art += "// the path to move along (mapscripts/pathlevel.lua)\n"
    art += 'mappath = "%d %d %d %d"\n' % (MARGIN + cell // 2, Y, xof(W) - cell // 2, Y)
    art += "mappathwidth = %d\n" % width
    if hour not in (None, ""):
        art += "maphour = %s\n" % float(hour)
    with open(os.path.join(mapdir, name + "-art.cfg.new"), "w") as f:
        f.write(art)
    os.replace(os.path.join(mapdir, name + "-art.cfg.new"), os.path.join(mapdir, name + "-art.cfg"))
    os.replace(os.path.join(mapdir, name + ".ogz.new"), os.path.join(mapdir, name + ".ogz"))
    tw.register(root, name, out)
    out("wrote %s: %d tiles, %d coins, %d lights" % (os.path.join(mapdir, name + ".ogz"), count, coins, lights))
    return name


def main(argv):
    return tw.run(build, argv, __doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
