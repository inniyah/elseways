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
                  fondo, frente, or a number from -1 (back) to 1 (front).
                  ventana (window), a point: a window's model (modelo:
                  ventana, ventana_arco, ventana_postigos, or any model;
                  escala) on the face of the wall at its profundidad (fondo),
                  its middle at the point, with a small light (luz, true)
                  lit at night, as its glass glows (tools/make_models.py).
                  Rectangles: arco (arch: of material, piedra, grosor
                  (thickness) 8, with an opening of a round top, at
                  profundidad fondo; at centro, a gate to walk through), viga
                  (beam: across, from behind the back wall to the front, of
                  material, madera_vieja), columna (column: of material,
                  piedra, with a base and a capital, at profundidad frente).
                  Lamps, points: antorcha (a torch on the wall: a flame and
                  a light that flickers, lit always), farol (a lantern on the
                  wall), farola (a street lamp on the ground under the
                  point, at profundidad atras); lanterns light at night, as
                  windows. With escala, radio and color.
                  puerta (door), a point on the ground at the door: to the
                  level destino (its name, or its .tmx); against it at the
                  back of the path (profundidad fondo, or frente for the
                  front), the player goes through to the door there of the
                  same name: nombre, by default both levels' names, so that
                  two doors that lead to each other find each other. ancho,
                  how wide it is, 32
"""

import math
import os
import sys
import zlib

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
            "radius": "radio", "colour": "color", "group": "grupo", "top": "arriba", "window": "ventana",
            "arch": "arco", "beam": "viga", "column": "columna", "model": "modelo", "scale": "escala",
            "thickness": "grosor", "lit": "luz", "torch": "antorcha", "lantern": "farol",
            "streetlamp": "farola", "door": "puerta", "destination": "destino", "name": "nombre",
            "width": "ancho"}
WINDOW_YAW = 0      # the window models face north (+y) as they are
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


def door_tag(key):
    """The number of a door's arrival, the same in both levels: from its
    name."""
    return zlib.crc32(key.encode("utf-8")) % 32000 + 1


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
        # to just short of where the view is cut indoors (8 in front of the
        # path): floors, platforms and beams aren't cut open, which would
        # show them hollow, with what is behind them through them
        "centro": (BACK - 8, FRONT + 4),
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
        m.fill((xof(i), bands["centro"][1], BASE), (xof(i) + cell, size, z1), tex=t)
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
    def depth(o, default):
        d = sp(sprop(o.properties, "profundidad", default) or default)
        if d not in bands:
            raise Problem("object %d: profundidad is atras, centro, delante, fondo or frente here" % o.id)
        return d

    def box(o):
        """A rectangle of Tiled in the world: x0, z0, x1, z1, on the grid of 4."""
        if o.shape != "rectangle":
            raise Problem("object %d (%s) is a rectangle" % (o.id, o.kind or o.name))
        g = lambda v: int(round(v / 4.0)) * 4
        x0, x1 = g(MARGIN + o.x * unit), g(MARGIN + (o.x + o.width) * unit)
        z1, z0 = g(BASE + (H * src.tileheight - o.y) * unit), g(BASE + (H * src.tileheight - o.y - o.height) * unit)
        if x1 <= x0 or z1 <= z0:
            raise Problem("object %d (%s) is too small" % (o.id, o.kind or o.name))
        return x0, z0, x1, z1

    def stuff(o, default, where):
        return material(sprop(o.properties, "material", default), "object %d %s" % (o.id, where))

    def where(o):
        px, py = o.points()[0]
        x = MARGIN + px * unit
        z = BASE + (H * src.tileheight - py) * unit
        d = sp(sprop(o.properties, "profundidad", "centro") or "centro")
        if d in bands:
            y = (bands[d][0] + bands[d][1]) / 2.0
        else:
            try:
                y = Y + max(-1.0, min(1.0, float(d))) * width / 2.0
            except ValueError:
                raise Problem("object %d: profundidad is atras, centro, delante, fondo, frente or a number" % o.id)
        return x, y, z

    start, coins, lights, built = None, 0, 0, 0
    props = lm.Props()
    glows = set()        # models that glow at night
    doors, arrivals = [], []

    def ground_under(x, z):
        """The top of the ground (centro's tiles) under (x, z), or BASE."""
        col = int((x - MARGIN) // cell)
        row = H - 1 - int((z - BASE) // cell)
        if 0 <= col < W:
            for j in range(max(row, 0), H):
                if centro.tile(col, j) is not None:
                    return zof(j) + cell
        return BASE

    for l in src.layers:
        if not isinstance(l, tiled.ObjectLayer):
            continue
        for o in l.objects:
            kind = sp(o.kind or o.name)
            if kind == "arco":
                # the rectangle of stone, with an opening of a round top
                x0, z0, x1, z1 = box(o)
                y0, y1 = bands[depth(o, "fondo")]
                t = int(sprop(o.properties, "grosor", 8))
                m.fill((x0, y0, z0), (x1, y1, z1), tex=stuff(o, "piedra", "arco"))
                ox0, ox1, top = x0 + t, x1 - t, z1 - t
                r = (ox1 - ox0) / 2.0
                cx, spring = (ox0 + ox1) / 2.0, top - r
                if ox1 > ox0 and spring > z0:
                    m.carve((ox0, y0, z0), (ox1, y1, int(spring)))
                    for x in range(ox0, ox1, 4):
                        for z in range(int(spring), top, 4):
                            if math.hypot(x + 2 - cx, z + 2 - spring) <= r:
                                m.carve((x, y0, z), (x + 4, y1, z + 4))
                built += 1
                continue
            if kind == "viga":
                # across, from behind the back wall to in front of the path:
                # a model, which the view cut indoors leaves whole, rather
                # than cut open in the middle, as it would cubes
                x0, z0, x1, z1 = box(o)
                y0, y1 = bands["fondo"][0], bands["frente"][1]
                mat = es(sprop(o.properties, "material", "madera_vieja") or "madera_vieja")
                stuff(o, mat, "viga")                    # a known material
                diffuse, normal = materials.textures(mat)
                beam = lm.box_model(root, "generated/vigas/%s_%dx%dx%d" % (mat, x1 - x0, y1 - y0, z1 - z0),
                                    (x1 - x0, y1 - y0, z1 - z0), diffuse, normal)
                props.place(beam, (x0 + x1) / 2.0, (y0 + y1) / 2.0, z0, yaw=0)
                built += 1
                continue
            if kind == "columna":
                # a shaft, with a base and a capital a little wider
                x0, z0, x1, z1 = box(o)
                y0, y1 = bands[depth(o, "frente")]
                t = stuff(o, "piedra", "columna")
                m.fill((x0, y0, z0), (x1, y1, z1), tex=t)
                if z1 - z0 >= 24:
                    m.fill((x0 - 4, y0 - 4, z0), (x1 + 4, y1 + 4, z0 + 4), tex=t)
                    m.fill((x0 - 4, y0 - 4, z1 - 4), (x1 + 4, y1 + 4, z1), tex=t)
                built += 1
                continue
            x, y, z = where(o)
            if kind == "ventana":
                # a window's model, on the face of a wall, towards the camera
                d = depth(o, "fondo")
                model = sprop(o.properties, "modelo", "ventana") or "ventana"
                if "/" not in model:
                    model = "lamiae/" + model
                if not os.path.exists(os.path.join(root, "media", "models", model)) and \
                        not os.path.exists(os.path.join(HERE, "..", "media", "models", model)):
                    out("aviso: object %d: no model %s (python3 tools/make_models.py makes the windows)" % (o.id, model))
                face = bands[d][1]
                # lit at night, or always: indoors (a front wall in front of
                # it), or as its property encendida says
                col, row = int((x - MARGIN) // cell), H - 1 - int((z - BASE) // cell)
                indoors = "frente" in layers and 0 <= col < W and \
                    any(layers["frente"].tile(col, j) is not None for j in range(max(row, 0), H))
                when = sp(str(sprop(o.properties, "encendida", "") or ""))
                always = when in ("siempre", "always") or (indoors and when not in ("noche", "night"))
                if always and model.startswith("lamiae/ventana"):
                    model += "_siempre"
                props.place(model, x, face, z, yaw=WINDOW_YAW, scale=float(sprop(o.properties, "escala", 100)))
                if not always:
                    glows.add(model)
                lit = sprop(o.properties, "luz", True)
                if lit not in (False, "false", "0", 0, "no"):
                    # no shadows: the frame's would shimmer; group 2, lit at night
                    m.add_entity("light", (x, face + 4, z), [96, 255, 190, 110, 1, 0 if always else 2])
                    lights += 1
                built += 1
                continue
            if kind in lm.LAMPS:
                # a lamp: its model, its light, and a torch's flame
                L = lm.LAMPS[kind]
                d = depth(o, L["depth"])
                if L["on"] == "wall":
                    at = bands[d][1]          # on the face of the wall, towards the camera
                else:
                    at = y
                    z = ground_under(x, z)    # standing on the ground under the point
                c = sprop(o.properties, "color")
                lm.place_lamp(m, props, kind, x, at, z, float(sprop(o.properties, "escala", 100)) / 100.0,
                              colour(c) if c else None, sprop(o.properties, "radio"))
                lights += 1
                if L["night"]:
                    glows.add(L["model"])
                built += 1
                continue
            if kind == "puerta":
                # a door to another level: against it at the edge of the
                # path, the player goes through, to the door there that
                # has the same name (by default, the two levels' names)
                dest = str(sprop(o.properties, "destino", "") or "")
                if not dest:
                    raise Problem("object %d: a puerta needs its destino: the level it leads to" % o.id)
                dest = os.path.splitext(os.path.basename(dest))[0]
                key = str(sprop(o.properties, "nombre", "") or "") or "|".join(sorted([name, dest]))
                tag = door_tag(key)
                d = depth(o, "fondo")
                half = float(sprop(o.properties, "ancho", 32)) / 2.0
                ground = ground_under(x, z)
                if d in ("fondo", "atras"):
                    edge, side = BACK + 6, -1
                else:
                    edge, side = FRONT - 6, 1
                doors.append("%d %d %d %d %s %d" % (x - half, x + half, edge, side, dest, tag))
                # where who comes in through it appears: before it, in the
                # middle of the path
                m.add_entity("teledest", (x, Y, ground + 4), [270, tag])
                arrivals.append(key)
                built += 1
                continue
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
                out("aviso: object %d: no class '%s' (inicio, moneda, luz, ventana, arco, viga, columna, antorcha, farol, farola, puerta)"
                    % (o.id, o.kind or o.name))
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
    m.add_props(props)
    # something for shiny materials to reflect, every so often
    for x in range(MARGIN + 128, xof(W), 384):
        m.add_entity("envmap", (x, Y, BASE + H * cell // 2), [256])
    m.optimize()
    m.vars.update({"atmo": 1, "skylight": 0x505868, "sunlight": 0xE0D0A0,
                   "sunlightpitch": 40.0, "sunlightyaw": 300.0})

    mapdir = os.path.join(root, "games", "platformer", "maps")
    os.makedirs(mapdir, exist_ok=True)
    m.save(os.path.join(mapdir, name + ".ogz.new"))
    art = art.replace("mapmodelreset\n", "mapmodelreset\n" + props.mapmodel_cfg(), 1)
    art += pal.cfg()
    if glows:
        art += "\n// lit windows and lamps: their glow, at night (mapscripts/pathlevel.lua)\nmapglows = \"%s\"\n" % " ".join(sorted(glows))
    art += "\n// made by tools/tiled_side.py from %s\n" % os.path.basename(path)
    art += "// the path to move along (mapscripts/pathlevel.lua)\n"
    art += 'mappath = "%d %d %d %d"\n' % (MARGIN + cell // 2, Y, xof(W) - cell // 2, Y)
    art += "mappathwidth = %d\n" % width
    if hour not in (None, ""):
        art += "maphour = %s\n" % float(hour)
    art += "// doors to other levels: x1 x2 y side level arrival (mapscripts/pathlevel.lua)\n"
    art += 'mapdoors = "%s"\n' % "; ".join(doors)
    with open(os.path.join(mapdir, name + "-art.cfg.new"), "w") as f:
        f.write(art)
    os.replace(os.path.join(mapdir, name + "-art.cfg.new"), os.path.join(mapdir, name + "-art.cfg"))
    os.replace(os.path.join(mapdir, name + ".ogz.new"), os.path.join(mapdir, name + ".ogz"))
    tw.register(root, name, out)
    out("wrote %s: %d tiles, %d coins, %d lights, %d windows, arches, beams and columns"
        % (os.path.join(mapdir, name + ".ogz"), count, coins, lights, built))
    return name


def main(argv):
    return tw.run(build, argv, __doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
