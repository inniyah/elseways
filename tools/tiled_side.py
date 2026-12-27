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

Two layers more, not of depth: especial, with the tiles of especiales.tsx
(water, lava, glass, what kills, invisible walls, kinds by name, in each
tile's cell), and suelo, with those of suelos.tsx: floors that behave (ice,
mud, quicksand, sticky, bouncing, embers: config/suelos.cfg), painted on
the ground they are, as one stands on it.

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
                  profundidad fondo; at centro, a gate across the path to
                  walk through, twice grosor thick, in the middle of the
                  rectangle and as high as it), viga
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
                  how wide it is, 32.
                  plaza (square), a point on the path: a square there, as
                  wide as radio (the path's ancho by default), the camera
                  in it level, from the side, as on the streets (vista
                  lateral), or up, looking down on it (alta), from which
                  other streets leave, in the same map: atras, the .tmx of
                  the one behind (away from the camera), delante, the one in
                  front. Each is a side level as this one, built turned a
                  quarter round, its start at the square, its front (where
                  its camera is) to its left as it goes; leave its first
                  columns and the square's free of walls. The levels are
                  joined as squares and paths (mapgraph), and the view is
                  cut always above the ground, as the streets stand between
                  the camera and each other
                  edificio (building), a point: a building of
                  tools/tiled_building.py, plano (plan) its .tmx, built
                  behind the path, its door puerta (which of its doors to
                  the outside on floor 0; 0, the one nearest the middle of
                  its bottom edge) on the back of the path at the point;
                  up into the door the player walks in it freely, by
                  storeys, and out of it, back on the path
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

BASE = 64           # the bottom row stands on this (a level in a world map: its own, ctx["base"])
MARGIN = 32         # world before the first column
SYNONYMS = {"view": "vista", "high": "alta", "side": "lateral", "back": "fondo", "behind": "atras", "middle": "centro", "ahead": "delante", "front": "frente",
            "cell": "celda", "hour": "hora", "fill": "relleno", "depth": "profundidad", "light": "luz",
            "radius": "radio", "colour": "color", "group": "grupo", "top": "arriba", "window": "ventana",
            "arch": "arco", "beam": "viga", "column": "columna", "model": "modelo", "scale": "escala",
            "thickness": "grosor", "lit": "luz", "torch": "antorcha", "lantern": "farol",
            "streetlamp": "farola", "door": "puerta", "destination": "destino", "name": "nombre",
            "width": "ancho", "particles": "particulas", "kind": "tipo", "height": "altura", "rays": "rayos",
            "fog": "niebla", "density": "densidad", "tall": "alto"}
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


def particle_colour(c):
    """A colour property as an 0xRRGGBB, or None."""
    if c in (None, ""):
        return None
    r, g, b = colour(c)
    return (r << 16) | (g << 8) | b


def low_fog(props, base):
    """The fog on the ground of the map's properties niebla (how thick, 1:
    100 units of it let a third of the light through), niebla_altura (how
    high it rises, thinning out, 24) and niebla_color; base, the ground's
    height. None if there is none."""
    d = sprop(props, "niebla")
    if d in (None, "", 0, "0"):
        return None
    return (float(d), float(base), float(sprop(props, "niebla_altura") or 24), particle_colour(sprop(props, "niebla_color")))


def door_tag(key):
    """The number of a door's arrival, the same in both levels: from its
    name."""
    return zlib.crc32(key.encode("utf-8")) % 32000 + 1


class Frame:
    """Where a level goes in the world: its path along dir from origin, its
    front (where the camera is) along dir turned left. Levels are built in
    their own frame, x along the path and y across it, and turned by a
    quarter turn at a time, so that cubes stay cubes."""

    def __init__(self, ox=0, oy=0, dx=1, dy=0):
        self.ox, self.oy, self.dx, self.dy = ox, oy, dx, dy
        self.yaw = int(round(math.degrees(math.atan2(dy, dx)))) % 360

    def pt(self, x, y):
        return (self.ox + x * self.dx - y * self.dy, self.oy + x * self.dy + y * self.dx)

    def box(self, lo, hi):
        (ax, ay), (bx, by) = self.pt(lo[0], lo[1]), self.pt(hi[0], hi[1])
        return (min(ax, bx), min(ay, by), lo[2]), (max(ax, bx), max(ay, by), hi[2])


class FrameMap:
    """A map as a level in its frame sees it."""

    def __init__(self, m, frame):
        self.m, self.f = m, frame

    def fill(self, lo, hi, tex=None):
        lo, hi = self.f.box(lo, hi)
        self.m.fill(lo, hi, tex=tex)

    def carve(self, lo, hi):
        lo, hi = self.f.box(lo, hi)
        self.m.carve(lo, hi)

    def set_material(self, lo, hi, material):
        lo, hi = self.f.box(lo, hi)
        self.m.set_material(lo, hi, material)

    def add_entity(self, type, pos, attrs=(), name=None):
        x, y = self.f.pt(pos[0], pos[1])
        attrs = list(attrs)
        if type in ("teledest", "playerstart") and attrs:
            attrs[0] = (attrs[0] + self.f.yaw) % 360
        return self.m.add_entity(type, (x, y, pos[2]), attrs, name=name)


class FrameProps:
    """Props as a level in its frame places them."""

    def __init__(self, props, frame):
        self.p, self.f = props, frame

    def place(self, model, x, y, z, yaw=0, scale=100, room=0):
        wx, wy = self.f.pt(x, y)
        return self.p.place(model, wx, wy, z, yaw=(int(yaw or 0) + self.f.yaw) % 360, scale=scale, room=room)


class Level:
    """A level's Tiled map, read, and what it is made of."""

    def __init__(self, path):
        self.path = path
        self.src = src = tiled.load(path)
        props = src.properties
        self.name = sprop(props, "nombre") or os.path.splitext(os.path.basename(path))[0]
        self.cell = int(sprop(props, "celda", 16))
        self.width = int(sprop(props, "ancho", 64))
        self.hour = sprop(props, "hora")
        if self.cell % 8 or self.cell < 8:
            raise Problem("%s: celda is a multiple of 8 (16, 32 ...)" % path)
        if self.width % 16 or self.width < 16:
            raise Problem("%s: ancho is a multiple of 16" % path)
        if src.tilewidth != src.tileheight:
            raise Problem("%s: the tiles must be square" % path)
        self.unit = self.cell / float(src.tilewidth)
        self.length = MARGIN * 2 + src.width * self.cell
        # its squares, and the levels that leave them: [x, radius, cut,
        # {"atras": Level, "delante": Level}]
        self.plazas = []
        # its buildings, behind the path, walked into through their doors:
        # [x, Building, which door]
        self.buildings = []
        here = os.path.dirname(os.path.abspath(path))
        for l in src.layers:
            if not isinstance(l, tiled.ObjectLayer):
                continue
            for o in l.objects:
                if sp(o.kind or o.name) == "edificio":
                    import tiled_building
                    f = str(sprop(o.properties, "plano", "") or "")
                    if not f:
                        raise Problem("%s: edificio %d needs its plano: the building's .tmx" % (path, o.id))
                    if not f.endswith(".tmx"):
                        f += ".tmx"
                    b = tiled_building.Building(os.path.join(here, f))
                    which = int(sprop(o.properties, "puerta", 0) or 0)
                    if which >= len(b.outer_doors()):
                        raise Problem("%s: edificio %d: %s has %d doors to the outside on floor 0 (puerta tiles in its "
                                      "outer wall), not a door %d" % (path, o.id, f, len(b.outer_doors()), which))
                    self.buildings.append([MARGIN + o.points()[0][0] * self.unit, b, which])
                    continue
                if sp(o.kind or o.name) != "plaza":
                    continue
                px = MARGIN + o.points()[0][0] * self.unit
                px = int(round(px / 8.0)) * 8
                exits = {}
                for side in ("atras", "delante"):
                    f = sprop(o.properties, side)
                    if f:
                        f = str(f)
                        if not f.endswith(".tmx"):
                            f += ".tmx"
                        exits[side] = Level(os.path.join(here, f))
                radius = int(sprop(o.properties, "radio", 0) or 0) or self.width
                # the camera in it: level, from the side, as on the streets
                # (lateral), or up, looking down on it (alta)
                view = sp(str(sprop(o.properties, "vista", "lateral") or "lateral"))
                if view not in ("lateral", "alta"):
                    raise Problem("%s: plaza %d: vista is lateral or alta" % (path, o.id))
                self.plazas.append([px, radius, str(sprop(o.properties, "corte", "") or ""), exits, view == "lateral"])
        self.plazas.sort(key=lambda p: p[0])

    def depth(self):
        """How far its buildings go back from the back of its path, at most."""
        far = 0
        for x, b, which in self.buildings:
            (i0, j0, i1, j1), (di, dj) = b.outer_doors()[which]
            e = b.extent()
            far = max(far, ((e[3] - e[1]) if dj else (e[2] - e[0])) * b.cell)
        return far

    def reach(self):
        """How far its branches go from its path, at most."""
        far = 0
        for px, radius, cut, exits, level in self.plazas:
            for b in exits.values():
                far = max(far, radius + b.length + b.reach())
        return far


EXT_FRONT, EXT_BACK = 512, 128   # how far the ground goes on, in front and behind
DEFAULT_BASE, DEFAULT_EXT_FRONT, DEFAULT_EXT_BACK = BASE, EXT_FRONT, EXT_BACK


def build_level(lv, ctx, frame, Y):
    """Build a level in its frame, its path along x at y = Y (in its frame);
    what it says goes into ctx: its bottom row at ctx["base"] (BASE), its
    ground on in front and behind as far as ctx["ext"] says (EXT_FRONT,
    EXT_BACK)."""
    BASE = ctx.get("base", DEFAULT_BASE)
    EXT_FRONT, EXT_BACK = ctx.get("ext", (DEFAULT_EXT_FRONT, DEFAULT_EXT_BACK))
    src, out, root = lv.src, ctx["out"], ctx["root"]
    name, cell, width, unit = ctx["name"], lv.cell, lv.width, lv.unit
    W, H = src.width, src.height
    m = FrameMap(ctx["map"], frame)
    props = FrameProps(ctx["props"], frame)
    material = ctx["material"]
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
    near, far = BACK - 8 - EXT_BACK, FRONT + 4 + EXT_FRONT

    def tex(tile, where):
        """The slots of a tile: (sides, top), or None for none."""
        if tile is None:
            return None
        mt = sprop(tile.properties, "material") or tile.kind
        if not mt:
            raise Problem("%s: a tile with no material" % where)
        sides = material(mt, where)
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
            if k in ("especial", "suelo"):
                layers[k] = l
                continue
            if k not in LAYERS:
                out("aviso: %s: a tile layer '%s' is none of %s, and left out" % (lv.name, l.name, ", ".join(LAYERS)))
                continue
            layers[k] = l
    if "centro" not in layers:
        raise Problem("%s: no tile layer 'centro', with the ground and what the player stands on" % lv.path)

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
        m.fill((xof(i), bands["centro"][1], BASE), (xof(i) + cell, far, z1), tex=t)
        m.fill((xof(i), near, BASE), (xof(i) + cell, BACK - 8, z1), tex=t)
    # and before the first column and after the last, as they
    for i, x0, x1 in ((0, 0, MARGIN), (W - 1, xof(W), xof(W) + MARGIN)):
        j = H - 1
        while j >= 0 and centro.tile(i, j) is not None:
            j -= 1
        if j < H - 1:
            m.fill((x0, near, BASE), (x1, far, zof(j + 1) + cell), tex=tex(centro.tile(i, j + 1), "centro"))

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
    ctx["count"] += count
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
    # special materials (the layer especial, tiles of especiales.tsx): water,
    # lava, glass, what kills, invisible walls, kinds by name, in each tile's
    # cell, across the whole depth of the path
    if "especial" in layers:
        esp = layers["especial"]
        for j in range(H):
            for i in range(W):
                t = esp.tile(i, j)
                if t is None:
                    continue
                name = sprop(t.properties, "especial") or t.kind
                try:
                    mat = lm.special_material(es(str(name or "")))
                except lm.MapError as e:
                    raise Problem("%s: especial (%d, %d): %s" % (lv.name, i, j, e))
                m.set_material((xof(i), near, zof(j)), (xof(i) + cell, far, zof(j) + cell), mat)

    # floors that behave (the layer suelo, tiles of suelos.tsx): ice, mud,
    # quicksand... painted on the ground they are, in runs along each row,
    # across the whole depth of the path; one is on them standing on top
    if "suelo" in layers:
        sl = layers["suelo"]
        for j in range(H):
            i = 0
            while i < W:
                t = sl.tile(i, j)
                if t is None:
                    i += 1
                    continue
                name = es(str(sprop(t.properties, "suelo") or t.kind or ""))
                n = i + 1
                while n < W and sl.tile(n, j) is not None and \
                        es(str(sprop(sl.tile(n, j).properties, "suelo") or sl.tile(n, j).kind or "")) == name:
                    n += 1
                try:
                    ctx["suelos"].append(lm.suelo_zone(name, (xof(i), near, zof(j)), (xof(n), far, zof(j) + cell)))
                except lm.MapError as e:
                    raise Problem("%s: suelo (%d, %d): %s" % (lv.name, i, j, e))
                i = n

    glows, doors = ctx["glows"], ctx["doors"]

    def column_ground(x):
        """The ground at x: the top of centro's tiles up from the bottom row."""
        col = min(max(int((x - MARGIN) // cell), 0), W - 1)
        j = H - 1
        while j >= 0 and centro.tile(col, j) is not None:
            j -= 1
        return zof(j + 1) + cell if j < H - 1 else BASE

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
            if kind in ("plaza", "edificio"):
                continue                           # read with the level (Level)
            if kind == "arco":
                # the rectangle of stone, with an opening of a round top
                x0, z0, x1, z1 = box(o)
                d = depth(o, "fondo")
                y0, y1 = bands[d]
                t = int(sprop(o.properties, "grosor", 8))
                if d == "centro":
                    # a gate across the path, walked through along it, seen
                    # from the side: as thick as grosor, twice, in the
                    # middle of the rectangle, as high as it; its opening
                    # goes through it along the path, between pillars at the
                    # back and the front of the path, under a round vault
                    mid = (x0 + x1) // 2
                    x0, x1 = mid - t, mid + t
                    m.fill((x0, y0, z0), (x1, y1, z1), tex=stuff(o, "piedra", "arco"))
                    oy0, oy1, top = y0 + t, y1 - t, z1 - t
                    r = (oy1 - oy0) / 2.0
                    cy, spring = (oy0 + oy1) / 2.0, top - r
                    if oy1 > oy0 and spring > z0:
                        m.carve((x0, oy0, z0), (x1, oy1, int(spring)))
                        for y in range(oy0, oy1, 4):
                            for z in range(int(spring), top, 4):
                                if math.hypot(y + 2 - cy, z + 2 - spring) <= r:
                                    m.carve((x0, y, z), (x1, y + 4, z + 4))
                    built += 1
                    continue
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
                # (its end a little out of the front wall, not in its face:
                # seen from afar the two fought, flickering)
                y0, y1 = bands["fondo"][0], bands["frente"][1] + 3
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
                    out("aviso: %s: object %d: no model %s (python3 tools/make_models.py makes the windows)" % (lv.name, o.id, model))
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
                              colour(c) if c else None, sprop(o.properties, "radio"), sprop(o.properties, "rayos"))
                lights += 1
                if L["night"]:
                    glows.update(lm.lamp_models(kind))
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
                # where the player is, against it: at the edge of the path
                if d in ("fondo", "atras"):
                    y0, y1 = BACK - 32, BACK + 6
                else:
                    y0, y1 = FRONT - 6, FRONT + 32
                lo, hi = frame.box((x - half, y0, 0), (x + half, y1, 0))
                doors.append("%d %d %d %d %s %d" % (lo[0], lo[1], hi[0], hi[1], dest, tag))
                # where who comes in through it appears: before it, in the
                # middle of the path
                m.add_entity("teledest", (x, Y, ground + 4), [270, tag])
                built += 1
                continue
            if kind == "inicio":
                start = (x, y, z)
            elif kind == "moneda":
                m.add_entity("item", (x, y, z), [0, 1], name="coin")
                coins += 1
            elif kind == "luz":
                r, g, b = colour(sprop(o.properties, "color"))
                m.add_entity("light", (x, y, z), [int(sprop(o.properties, "radio", 96)), r, g, b,
                                                    lm.L_VOLUMETRIC if lm.rays_wanted(sprop(o.properties, "rayos"), False) else 0,
                                                    int(sprop(o.properties, "grupo", 0))])
                lights += 1
            elif kind == "particulas":
                # fire, smoke, steam, a fountain on the ground under the
                # point; snow or leaves falling round it
                tipo = es(str(sprop(o.properties, "tipo", "humo") or "humo"))
                c = sprop(o.properties, "color")
                lm.add_particles(m, tipo, x, y, ground_under(x, z) if tipo != "humo" else z,
                                 float(sprop(o.properties, "escala", 100)) / 100.0, sprop(o.properties, "radio"),
                                 particle_colour(c), sprop(o.properties, "altura"))
            elif kind == "niebla":
                # a bank of fog over the ground under the point
                h = float(sprop(o.properties, "alto", 32))
                ctx["fog"].append(lm.fog_volume(x, y, ground_under(x, z) + h * 0.3, sprop(o.properties, "radio", 96), h,
                                                float(sprop(o.properties, "densidad", 2)),
                                                particle_colour(sprop(o.properties, "color"))))
            elif kind:
                out("aviso: %s: object %d: no class '%s' (inicio, moneda, luz, ventana, arco, viga, columna, "
                    "antorcha, farol, farola, puerta, plaza, particulas, niebla)" % (lv.name, o.id, o.kind or o.name))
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
    # something for shiny materials to reflect, every so often
    for x in range(MARGIN + 128, xof(W), 384):
        m.add_entity("envmap", (x, Y, BASE + H * cell // 2), [256])
    ctx["coins"] += coins
    ctx["lights"] += lights
    ctx["built"] += built
    # the floor along the path: each column's ground (centro's tiles up from
    # the bottom row) without crates and dips (lamiaemap.floor_profile)
    heights = []
    for i in range(W):
        j = H - 1
        while j >= 0 and centro.tile(i, j) is not None:
            j -= 1
        heights.append(zof(j + 1) + cell if j < H - 1 else None)
    for i, z in enumerate(lm.floor_profile(heights)):
        if z is not None:
            fx, fy = frame.pt(xof(i) + cell / 2.0, Y)
            ctx["floors"].append((fx, fy, z))
    sx, sy = frame.pt(start[0], start[1])
    return {"start": (sx, sy, start[2]), "from": frame.pt(MARGIN + cell // 2, Y),
            "to": frame.pt(xof(W) - cell // 2, Y), "ground": column_ground}


def build_building(lv, ctx, frame, Y, x, b, which, base):
    """A building of tools/tiled_building.py behind lv's path (in its frame,
    the path along x at y = Y), its door which (of b.outer_doors()) at x on
    the back of the path, facing it, its floor 0 at base; and the place it
    is, off the path (movezone): returns that place's box in the world."""
    import tiled_building
    cell, H = b.cell, b.src.height
    (i0, j0, i1, j1), (di, dj) = b.outer_doors()[which]
    ei0, ej0, ei1, ej1 = b.extent()
    # in the building's own frame, as tiled_building builds it from (0, 0):
    # tile (i, j) from x = i * cell, y = (H - 1 - j) * cell; the middle of
    # the door's outer face, and which way it faces out
    if dj:
        fx = (i0 + i1) / 2.0 * cell
        fy = (H - (j1 - 1) - 1) * cell if dj > 0 else (H - j0) * cell
    else:
        fy = (H - (j0 + j1) / 2.0) * cell
        fx = i1 * cell if di > 0 else i0 * cell
    ux, uy = di, -dj
    # turned so that it faces the path (+y in the level's frame)
    a = math.radians(90 - math.degrees(math.atan2(uy, ux)))
    dx, dy = int(round(math.cos(a))), int(round(math.sin(a)))
    BACK = Y - lv.width // 2
    # on the grid of its tiles, the door's middle as near x as that lets it
    ox = int(round((x - (fx * dx - fy * dy)) / float(cell))) * cell
    bf = Frame(ox, BACK - (fx * dy + fy * dx), dx, dy)
    inner = FrameMap(FrameMap(ctx["map"], frame), bf)
    props = FrameProps(FrameProps(ctx["props"], frame), bf)
    world = lambda px, py: frame.pt(*bf.pt(px, py))
    # its ground: up to its floor 0, and nothing of the level's over it
    x0, x1 = ei0 * cell, ei1 * cell
    y0, y1 = (H - ej1) * cell, (H - ej0) * cell
    material = ctx["material"]
    fill = material(sprop(b.src.properties, "relleno", "roca") or "roca", "relleno")
    top = material(sprop(b.src.properties, "terreno", "hierba") or "hierba", "terreno")
    inner.fill((x0, y0, 0), (x1, y1, base), tex=(fill, top))
    inner.carve((x0, y0, base), (x1, y1, b.tops[-1] + 64))
    got = tiled_building.build_into(b, inner, props, material, 0, 0, name=ctx["name"], world=world, out=ctx["out"])
    ctx["floors"] += got["floors"]
    ctx["fog"] += got["fogs"]
    ctx["glows"].update(got["glows"])
    ctx["doors"] += got["doors"]
    ctx["count"] += got["count"]
    ctx["coins"] += got["coins"]
    ctx["lights"] += got["lights"]
    ctx["built"] += got["built"]
    (ax, ay), (bx, by) = world(x0, y0), world(x1, y1)
    return ((min(ax, bx), min(ay, by), base - 16), (max(ax, bx), max(ay, by), b.tops[-1] + 64), got["storey"])


def build(path, root, name=None, out=print):
    main = Level(path)
    name = name or main.name
    cell, width = main.cell, main.width
    reach = main.reach()
    back = main.depth()

    # the world: the smallest that holds the levels, the main one along x
    # at y = Y, those that leave its squares across it, with room for the
    # camera, 520 in front of a path
    size = 1024
    while size < main.length or size < BASE + main.src.height * cell + 64 or \
            (reach and size < 2 * (reach + 640)):
        size *= 2
    Y = 384 if size == 1024 and not reach else size // 2
    # room behind for its buildings
    while back and Y < width // 2 + back + 64:
        size *= 2
        Y = size // 2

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

    m = lm.Map.new(size)
    # under everything, as high as the main level's lowest ground (where
    # every column has some), so that the ground has no edge to fall off
    low = BASE
    ground = []
    for l in main.src.layers:
        if isinstance(l, tiled.TileLayer) and sp(l.name) == "centro":
            Hm = main.src.height
            for i in range(main.src.width):
                j = Hm - 1
                while j >= 0 and l.tile(i, j) is not None:
                    j -= 1
                ground.append(Hm - 1 - j)
    if ground and min(ground) > 0:
        low = BASE + min(ground) * cell
    m.fill((0, 0, 0), (size, size, low), tex=material(sprop(main.src.properties, "relleno", "roca"), "relleno"))
    ctx = {"out": out, "root": root, "name": name, "map": m, "props": lm.Props(), "material": material,
           "glows": set(), "doors": [], "floors": [], "fog": [], "suelos": [], "count": 0, "coins": 0, "lights": 0, "built": 0}

    # the levels, and the squares and paths between them
    nodes, edges, zones = [], [], []

    def place(lv, frame, Yl, start_node):
        """Build lv in frame; its path from start_node (-1: its own start),
        through its squares, to its end."""
        got = build_level(lv, ctx, frame, Yl)
        for bx, b, which in lv.buildings:
            import tiled_building
            base = got["ground"](bx)
            b = tiled_building.Building(b.path, base=base)
            zones.append(build_building(lv, ctx, frame, Yl, bx, b, which, base))
        pts = [got["from"]] if start_node < 0 else [nodes[start_node - 1][:2]]
        prev = start_node
        for px, radius, cut, exits, level in lv.plazas:
            cx, cy = frame.pt(px, Yl)
            nodes.append((cx, cy, radius, cut, level))
            nid = len(nodes)
            edges.append((prev, nid, pts + [(cx, cy)], lv.width))
            pts, prev = [(cx, cy)], nid
            for side, branch in exits.items():
                # across: behind the path (atras), or in front of it
                # (delante); its own front, where its camera is, to its left
                bdx, bdy = (frame.dy, -frame.dx) if side == "atras" else (-frame.dy, frame.dx)
                ox = cx + bdx * (radius - MARGIN)
                oy = cy + bdy * (radius - MARGIN)
                place(branch, Frame(ox, oy, bdx, bdy), 0, nid)
        edges.append((prev, -1, pts + [got["to"]], lv.width))
        return got

    got = place(main, Frame(), Y, -1)
    start = got["start"]
    m.add_entity("playerstart", (start[0], start[1], start[2] + 4), [270])
    m.add_props(ctx["props"])
    m.optimize()
    m.vars.update({"atmo": 1, "skylight": 0x505868, "sunlight": 0xE0D0A0,
                   "sunlightpitch": 40.0, "sunlightyaw": 300.0})

    mapdir = os.path.join(root, "games", "platformer", "maps")
    os.makedirs(mapdir, exist_ok=True)
    m.save(os.path.join(mapdir, name + ".ogz.new"))
    art = art.replace("mapmodelreset\n", "mapmodelreset\n" + ctx["props"].mapmodel_cfg(), 1)
    art += pal.cfg()
    if ctx["glows"]:
        art += "\n// lit windows and lamps: their glow, at night (mapscripts/pathlevel.lua)\nmapglows = \"%s\"\n" \
            % " ".join(sorted(ctx["glows"]))
    art += "\n// made by tools/tiled_side.py from %s\n" % os.path.basename(path)
    zonecmds = ["movezone %d %d %d %d %d %d %d -60 190" % (lo[0], lo[1], lo[2], hi[0], hi[1], hi[2], storey)
                for lo, hi, storey in zones]
    if nodes or zones:
        # the camera on the left of each street, as it goes, where its front
        # is; and the view cut always, above the ground: the streets that
        # leave a square stand between the camera and the others
        graph = ["movepathclear", "movecamleft %d" % (1 if nodes else 0)]
        for i, (x, y, r, cut, level) in enumerate(nodes):
            graph.append("movenode %d %.1f %.1f %d %s %d" % (i + 1, x, y, r, '"%s"' % (cut or "always"), level))
        for a, b, pts, w in edges:
            graph.append('moveedge %d %d "%s" %d "%s"' % (a, b, " ".join("%.1f %.1f" % p for p in pts), w,
                                                          "always" if nodes else ""))
        # the buildings, off the paths: walked freely, by storeys
        graph += zonecmds
        art += "// the streets, and the squares where they meet; the buildings off\n"
        art += "// them (mapscripts/pathlevel.lua)\n"
        art += "mapgraph = [\n\t" + "\n\t".join(graph) + "\n]\n"
    else:
        art += "// the path to move along (mapscripts/pathlevel.lua)\n"
        art += 'mapgraph = ""\n'
        art += 'mappath = "%d %d %d %d"\n' % (got["from"][0], Y, got["to"][0], Y)
    art += "mappathwidth = %d\n" % width
    art += lm.floor_cfg(ctx["floors"])
    art += lm.fog_cfg(ctx["fog"], low_fog(main.src.properties, low))
    art += lm.suelo_cfg(ctx["suelos"])
    if main.hour not in (None, ""):
        art += "maphour = %s\n" % float(main.hour)
    art += "// doors to other levels: x1 y1 x2 y2 level arrival (mapscripts/pathlevel.lua)\n"
    art += 'mapdoors = "%s"\n' % "; ".join(ctx["doors"])
    with open(os.path.join(mapdir, name + "-art.cfg.new"), "w") as f:
        f.write(art)
    os.replace(os.path.join(mapdir, name + "-art.cfg.new"), os.path.join(mapdir, name + "-art.cfg"))
    os.replace(os.path.join(mapdir, name + ".ogz.new"), os.path.join(mapdir, name + ".ogz"))
    tw.register(root, name, out)
    out("wrote %s: %d tiles, %d coins, %d lights, %d windows, arches, beams and columns%s"
        % (os.path.join(mapdir, name + ".ogz"), ctx["count"], ctx["coins"], ctx["lights"], ctx["built"],
           ", %d squares" % len(nodes) if nodes else ""))
    return name


def main(argv):
    return tw.run(build, argv, __doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
