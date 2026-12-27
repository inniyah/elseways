#!/usr/bin/env python3
"""A building drawn by floors in Tiled, seen from above, made into a map of
the platformer: a castle, a dungeon, a mansion, with its walls, floors,
doors, windows, stairs and battlements.

    python3 tools/tiled_building.py BUILDING.tmx [ROOT] [mapname] [--watch]

writes, under ROOT (the repository, or your home folder for the engine):
  games/platformer/maps/<mapname>.ogz          the map
  games/platformer/maps/<mapname>-art.cfg      its materials and the rest

and adds the map to games/platformer.cfg if it isn't there; mapname is the
map's nombre, or the file's name. In the game: /map <mapname>, and F8 loads
it again. With --watch, it makes the level again whenever it is saved.

Each floor of the building, from 0 at the bottom, is two tile layers (names
in Spanish or English):

  planta_N (storey_N)  what stands on floor N, as high as the floor: a tile
                       of materiales.tsx is a wall of its material; the
                       pieces of plano.tsx are
                         puerta (door): an opening, with the wall above it
                         ventana (window): a wall with a window on each side
                           of it, lit always on the inside, at night on the
                           outside (the side with no roof over it)
                         escalera (stairs): steps up to the next floor,
                           towards where the tile's arrow points (turn it in
                           Tiled with Z); next tiles of stairs the same way
                           are one flight, as long and wide as they are. A
                           flight goes up one unit for each it goes along at
                           most: for floors 64 high, 4 tiles of 16 long. The
                           floor above it is opened over it
                         almena (battlement): a low wall, and every other
                           tile higher
                         columna (column): with its base and its capital
                         vacio (empty): nothing
  suelo_N (floor_N)    the floor of floor N, of the material of its tiles;
                       it is the ceiling of floor N - 1 too. Where there is
                       none, there is a hole: a courtyard, a well, a moat (on
                       floor 0, vacio digs into the ground). suelo_M, for M
                       the floor above the last, is the roof

The pieces take the material of the walls next to them, or the layer's
property material, or the map's muro.

  layer properties   altura (height) of planta_N: how high floor N is, the
                     map's altura, 64
  map properties     celda (cell): units of the game a tile is, 16; altura,
                     64; grosor (thickness) of floors, 8; puerta: how high
                     doors are, 40; muro (wall): the material of pieces with
                     none, piedra; terreno: the ground round the building,
                     hierba; relleno (fill): under it, roca; hora (hour): the
                     hour it starts at (day and night); nombre (name)
  objetos (objects)  points, each on the floor of its property planta, or of
                     the layer's (objetos_N), or 0: inicio (start), moneda
                     (coin), luz (light: radio, color, grupo, altura above
                     the floor, 40); on the wall next to the point, as in
                     the levels seen from the side: antorcha (torch), farol
                     (lantern), at altura 36; farola (street lamp), standing
                     at the point; puerta (door), to the level destino, the
                     player going through against the wall next to the point
                     (nombre, ancho, as in tools/tiled_side.py)

For now the player walks freely in it, with a chase camera on a leash
(freecam); paths, squares and free zones, with their
heights, come later.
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
from tiled_world import Problem, es
from tiled_side import Frame, FrameMap, FrameProps, colour, door_tag, particle_colour

BASE = 128          # the ground round the building; floor 0 is on it
MARGIN = 256        # world round the building, for the camera
STEP = 4            # how high a step is: the player climbs 4.1 at most
SYNONYMS = {"storey": "planta", "floor": "suelo", "objects": "objetos", "cell": "celda", "height": "altura",
            "thickness": "grosor", "wall": "muro", "terrain": "terreno", "fill": "relleno", "hour": "hora",
            "name": "nombre", "door": "puerta", "window": "ventana", "stairs": "escalera",
            "battlement": "almena", "column": "columna", "empty": "vacio", "piece": "pieza",
            "start": "inicio", "coin": "moneda", "light": "luz", "torch": "antorcha", "lantern": "farol",
            "streetlamp": "farola", "radius": "radio", "colour": "color", "group": "grupo",
            "destination": "destino", "width": "ancho", "scale": "escala", "particles": "particulas",
            "kind": "tipo", "rays": "rayos"}
PIECES = ("puerta", "ventana", "escalera", "almena", "columna", "vacio")
NEAR = ((1, 0), (-1, 0), (0, 1), (0, -1))           # in tiles: right, left, down, up


def sp(word):
    w = es(word)
    return SYNONYMS.get(w, w)


def sprop(props, name, default=None):
    for k, v in props.items():
        if sp(k) == name:
            return v
    return default


def numbered(name):
    """('planta', 2) for planta_2, or None."""
    base, _, n = str(name).rpartition("_")
    if base and n.isdigit():
        return sp(base), int(n)
    return None


class Building:
    """A building's Tiled map, read: its floors, from the bottom."""

    def __init__(self, path, base=BASE):
        self.path = path
        self.src = src = tiled.load(path)
        props = src.properties
        self.name = sprop(props, "nombre") or os.path.splitext(os.path.basename(path))[0]
        self.cell = int(sprop(props, "celda", 16))
        self.height = int(sprop(props, "altura", 64))
        self.thick = int(sprop(props, "grosor", 8))
        self.door = int(sprop(props, "puerta", 40))
        self.hour = sprop(props, "hora")
        if self.cell % 8 or self.cell < 8:
            raise Problem("%s: celda is a multiple of 8 (16, 32 ...)" % path)
        if self.thick % 4 or not 4 <= self.thick < self.height:
            raise Problem("%s: grosor is a multiple of 4, less than altura" % path)
        if src.tilewidth != src.tileheight:
            raise Problem("%s: the tiles must be square" % path)
        self.unit = self.cell / float(src.tilewidth)
        self.storeys, self.floors, self.objects, self.specials = {}, {}, [], {}
        for l in src.layers:
            if isinstance(l, tiled.TileLayer):
                n = numbered(l.name)
                if n and n[0] == "planta":
                    self.storeys[n[1]] = l
                elif n and n[0] == "suelo":
                    self.floors[n[1]] = l
                elif n and n[0] in ("especial", "special"):
                    self.specials[n[1]] = l
                else:
                    raise Problem("%s: a tile layer '%s' is none of planta_N, suelo_N, especial_N" % (path, l.name))
            elif isinstance(l, tiled.ObjectLayer):
                n = numbered(l.name)
                k = n[1] if n and n[0] == "objetos" else 0
                self.objects += [(o, k) for o in l.objects]
        if not self.storeys and not self.floors:
            raise Problem("%s: no layers planta_0, suelo_0 ..." % path)
        self.count = max(list(self.storeys) + [k - 1 for k in self.floors]) + 1
        # where each floor is: tops[k], up to the roof's, tops[count]
        self.tops, z = [], base
        for k in range(self.count + 1):
            self.tops.append(z)
            l = self.storeys.get(k)
            h = int(sprop(l.properties, "altura", self.height)) if l else self.height
            if h % STEP or h <= self.thick:
                raise Problem("%s: planta_%d: altura is a multiple of %d, more than grosor" % (path, k, STEP))
            z += h

    def piece(self, t):
        if t is None:
            return None
        p = sprop(t.properties, "pieza") or (t.kind if sp(t.kind or "") in PIECES else None)
        return sp(p) if p else None

    def used(self, i, j):
        """Something stands or lies at (i, j), on some floor."""
        return any(l.tile(i, j) is not None for l in list(self.storeys.values()) + list(self.floors.values()))

    def extent(self):
        """The tiles it takes up: (i0, j0, i1, j1), i1 and j1 past the last."""
        cells = [(i, j) for j in range(self.src.height) for i in range(self.src.width) if self.used(i, j)]
        if not cells:
            raise Problem("%s: an empty building" % self.path)
        return (min(c[0] for c in cells), min(c[1] for c in cells),
                max(c[0] for c in cells) + 1, max(c[1] for c in cells) + 1)

    def outer_doors(self):
        """Its doors to the outside on floor 0: for each, the run of door
        tiles through the outermost wall, as (i0, j0, i1, j1) in tiles and
        the way out (di, dj) in Tiled (j down), its middle first in the list
        the nearest to the middle of the bottom of the map."""
        l = self.storeys.get(0)
        if l is None:
            return []
        i0, j0, i1, j1 = self.extent()
        found = []
        sides = (((0, 1), [(i, j1 - 1) for i in range(i0, i1)]), ((0, -1), [(i, j0) for i in range(i0, i1)]),
                 ((1, 0), [(i1 - 1, j) for j in range(j0, j1)]), ((-1, 0), [(i0, j) for j in range(j0, j1)]))
        for (di, dj), cells in sides:
            run = []
            for c in cells + [None]:
                if c is not None and self.piece(l.tile(*c)) == "puerta":
                    run.append(c)
                    continue
                if run:
                    found.append(((min(r[0] for r in run), min(r[1] for r in run),
                                   max(r[0] for r in run) + 1, max(r[1] for r in run) + 1), (di, dj)))
                    run = []
        mid = ((i0 + i1) / 2.0, j1)
        found.sort(key=lambda f: math.hypot((f[0][0] + f[0][2]) / 2.0 - mid[0], (f[0][1] + f[0][3]) / 2.0 - mid[1]))
        return found


def palette(art):
    pal = materials.Palette(art)
    known = set(materials.names())

    def material(n, where):
        n = es(n)
        if n not in known:
            raise Problem("%s: no material '%s' (config/materials.cfg has %s)"
                          % (where, n, ", ".join(sorted(known))))
        return pal(n)
    return pal, material


def build(path, root, name=None, out=print):
    b = Building(path)
    src, cell = b.src, b.cell
    name = name or b.name
    W, H = src.width, src.height
    size = 1024
    while size < W * cell + 2 * MARGIN or size < H * cell + 2 * MARGIN or size < b.tops[-1] + 256:
        size *= 2
    ox, oy = (size - W * cell) // 2, (size - H * cell) // 2
    ox, oy = ox - ox % cell, oy - oy % cell

    with open(os.path.join(HERE, "..", "games", "platformer", "maps", "side-art.cfg")) as f:
        art = f.read()
    pal, material = palette(art)

    m = lm.Map.new(size)
    props = lm.Props()
    material(es(sprop(src.properties, "muro", "piedra") or "piedra"), "muro")
    # the ground round it, and under it
    m.fill((0, 0, 0), (size, size, BASE),
           tex=(material(sprop(src.properties, "relleno", "roca") or "roca", "relleno"),
                material(sprop(src.properties, "terreno", "hierba") or "hierba", "terreno")))
    got = build_into(b, m, props, material, ox, oy, name=name, out=out)
    start = got["start"] or (size / 2.0, oy - 64, BASE)
    m.add_entity("playerstart", (start[0], start[1], start[2] + 4), [0])
    m.add_props(props)
    m.optimize()
    m.vars.update({"atmo": 1, "skylight": 0x505868, "sunlight": 0xE0D0A0,
                   "sunlightpitch": 40.0, "sunlightyaw": 300.0})

    mapdir = os.path.join(root, "games", "platformer", "maps")
    os.makedirs(mapdir, exist_ok=True)
    m.save(os.path.join(mapdir, name + ".ogz.new"))
    art = art.replace("mapmodelreset\n", "mapmodelreset\n" + props.mapmodel_cfg(), 1)
    art += pal.cfg()
    if got["glows"]:
        art += "\n// lit windows and lamps: their glow, at night (mapscripts/pathlevel.lua)\nmapglows = \"%s\"\n" \
            % " ".join(sorted(got["glows"]))
    art += "\n// made by tools/tiled_building.py from %s\n" % os.path.basename(path)
    art += "// no paths: the player walks freely, seen from above by storeys, cut\n"
    art += "// at mapstorey over the floor the player is on (mapscripts/pathlevel.lua)\n"
    art += 'mapgraph = ""\nmappath = ""\nmappathwidth = 64\n'
    art += 'mapview = "planta"\nmapstorey = %d\n' % got["storey"]
    art += lm.floor_cfg(got["floors"])
    from tiled_side import low_fog
    art += lm.fog_cfg(got["fogs"], low_fog(src.properties, BASE))
    if b.hour not in (None, ""):
        art += "maphour = %s\n" % float(b.hour)
    art += "// doors to other levels: x1 y1 x2 y2 level arrival (mapscripts/pathlevel.lua)\n"
    art += 'mapdoors = "%s"\n' % "; ".join(got["doors"])
    with open(os.path.join(mapdir, name + "-art.cfg.new"), "w") as f:
        f.write(art)
    os.replace(os.path.join(mapdir, name + "-art.cfg.new"), os.path.join(mapdir, name + "-art.cfg"))
    os.replace(os.path.join(mapdir, name + ".ogz.new"), os.path.join(mapdir, name + ".ogz"))
    tw.register(root, name, out)
    out("wrote %s: %d floors, %d tiles, %d pieces, %d lights, %d coins"
        % (os.path.join(mapdir, name + ".ogz"), b.count, got["count"], got["built"], got["lights"], got["coins"]))
    return name


def build_into(b, m, props, material, ox=0, oy=0, name=None, world=None, out=print):
    """Build b into the map m (or a FrameMap), its props into props (or a
    FrameProps), its west edge at x = ox and its south edge at y = oy; what
    it says (floors, doors, fog ...) comes back with its points in the world:
    world(x, y), if given, turns them there from m's frame."""
    src, cell, unit = b.src, b.cell, b.unit
    name = name or b.name
    W, H = src.width, src.height
    path = b.path
    world = world or (lambda x, y: (x, y))
    wall_default = es(sprop(src.properties, "muro", "piedra") or "piedra")
    material(wall_default, "muro")

    def X(i):
        return ox + i * cell

    def Y(j):
        """The south edge of row j: Tiled's top row is the north."""
        return oy + (H - 1 - j) * cell

    def box(i, j, z0, z1, a=0, b=None):
        """Tile (i, j) from z0 to z1, from a to b units in from its west and
        south edges (all of it, by default)."""
        b = cell if b is None else b
        return (X(i) + a, Y(j) + a, z0), (X(i) + b, Y(j) + b, z1)

    def piece_of(t):
        if t is None:
            return None
        p = sprop(t.properties, "pieza") or (t.kind if sp(t.kind or "") in PIECES else None)
        return sp(p) if p else None

    def stuff_of(t, where):
        """The material of a tile of materiales.tsx: (sides, top)."""
        mt = sprop(t.properties, "material") or t.kind
        if not mt:
            raise Problem("%s: a tile with no material" % where)
        sides = material(mt, where)
        top = sprop(t.properties, "arriba")
        return (sides, material(top, where)) if top else (sides, sides)

    def near_stuff(l, i, j):
        """The material of the walls next to a piece: the most of them."""
        seen = {}
        for di, dj in NEAR + ((1, 1), (1, -1), (-1, 1), (-1, -1)):
            t = l.tile(i + di, j + dj)
            if t is not None and piece_of(t) is None:
                mt = es(sprop(t.properties, "material") or t.kind or "")
                if mt:
                    seen[mt] = seen.get(mt, 0) + 1
        mt = max(sorted(seen), key=lambda k: seen[k]) if seen else \
            es(sprop(l.properties, "material", wall_default) or wall_default)
        return material(mt, "%s (%d, %d)" % (l.name, i, j))

    def floored(k, i, j):
        l = b.floors.get(k)
        if l is None:
            return False
        t = l.tile(i, j)
        return t is not None and piece_of(t) != "vacio"

    def indoors(k, i, j):
        """(i, j) on floor k has a floor, and a floor above it: a roof."""
        return floored(k, i, j) and any(floored(n, i, j) for n in range(k + 1, b.count + 1))

    def walled(k, i, j):
        """A wall stands at (i, j) on floor k, that something can hang on."""
        l = b.storeys.get(k)
        if l is None:
            return False
        t = l.tile(i, j)
        return t is not None and piece_of(t) in (None, "ventana", "almena")

    # the floors: slabs of grosor under each floor's top; floor 0 is the
    # ground's top, and its vacio digs into it
    count = 0
    for k, l in sorted(b.floors.items()):
        if k > b.count:
            raise Problem("%s: suelo_%d is above the roof, suelo_%d" % (path, k, b.count))
        z = b.tops[k]
        for j in range(H):
            for i in range(W):
                t = l.tile(i, j)
                if t is None:
                    continue
                p = piece_of(t)
                if p == "vacio":
                    m.carve(*box(i, j, max(z - 64, 0) if k == 0 else z - b.thick, z))
                elif p is None:
                    m.fill(*box(i, j, z - b.thick, z), tex=stuff_of(t, "%s (%d, %d)" % (l.name, i, j)))
                    count += 1
                else:
                    raise Problem("%s (%d, %d): a %s on a floor: only materials and vacio" % (l.name, i, j, p))

    # special materials (especial_N, tiles of especiales.tsx) on floor N:
    # water and lava fill what vacio dug into the floor, up to a little under
    # it (a pool, a moat); what kills and invisible walls, the whole storey
    for k, l in sorted(b.specials.items()):
        if k > b.count:
            raise Problem("%s: especial_%d is above the roof" % (path, k))
        z = b.tops[k]
        for j in range(H):
            for i in range(W):
                t = l.tile(i, j)
                if t is None:
                    continue
                name = es(str(sprop(t.properties, "especial") or t.kind or ""))
                try:
                    mat = lm.special_material(name)
                except lm.MapError as e:
                    raise Problem("%s (%d, %d): %s" % (l.name, i, j, e))
                if mat & lm.MATF_VOLUME in (lm.MAT_WATER, lm.MAT_LAVA):
                    m.set_material(*box(i, j, max(z - 64, 0) if k == 0 else z - b.thick, z - 2), material=mat)
                else:
                    top = b.tops[k + 1] if k < b.count else z + b.height
                    m.set_material(*box(i, j, z, top), material=mat)

    # the stairs: flights, each the tiles of stairs next to each other that
    # go up the same way
    flights = []
    for k, l in sorted(b.storeys.items()):
        seen = set()
        for j in range(H):
            for i in range(W):
                if (i, j) in seen or piece_of(l.tile(i, j)) != "escalera":
                    continue
                up = l.turn(i, j, (0, -1))
                todo, cells = [(i, j)], []
                seen.add((i, j))
                while todo:
                    c = todo.pop()
                    cells.append(c)
                    for di, dj in NEAR:
                        n = (c[0] + di, c[1] + dj)
                        if n not in seen and piece_of(l.tile(*n)) == "escalera" and l.turn(n[0], n[1], (0, -1)) == up:
                            seen.add(n)
                            todo.append(n)
                i0, i1 = min(c[0] for c in cells), max(c[0] for c in cells) + 1
                j0, j1 = min(c[1] for c in cells), max(c[1] for c in cells) + 1
                if len(cells) != (i1 - i0) * (j1 - j0):
                    out("aviso: %s: the stairs at (%d, %d) are not a rectangle: made as the rectangle round them"
                        % (l.name, i, j))
                flights.append((k, l, i0, j0, i1, j1, up, near_stuff(l, i, j)))
    for k, l, i0, j0, i1, j1, up, t in flights:
        # the floor above it opened
        if k + 1 in b.floors:
            z = b.tops[k + 1]
            m.carve((X(i0), Y(j1 - 1), z - b.thick), (X(i1), Y(j0 - 1), z))

    # what stands on each floor
    lights, built, glows = 0, 0, set()
    fogs = []
    windows = []
    for k, l in sorted(b.storeys.items()):
        z0, z1 = b.tops[k], b.tops[k + 1]
        for j in range(H):
            i = 0
            while i < W:
                t = l.tile(i, j)
                p = piece_of(t)
                if t is None or p == "vacio" or p == "escalera":
                    i += 1
                    continue
                where = "%s (%d, %d)" % (l.name, i, j)
                if p is None:
                    # walls: a run of the same tile along the row, at once
                    n = i + 1
                    while n < W and l.gid(n, j) == l.gid(i, j):
                        n += 1
                    m.fill((X(i), Y(j), z0), (X(n), Y(j) + cell, z1), tex=stuff_of(t, where))
                    count += n - i
                    i = n
                    continue
                s = near_stuff(l, i, j)
                if p == "puerta":
                    m.fill(*box(i, j, min(z0 + b.door, z1 - STEP), z1), tex=s)
                elif p == "ventana":
                    m.fill(*box(i, j, z0, z1), tex=s)
                    windows.append((k, i, j))
                elif p == "almena":
                    m.fill(*box(i, j, z0, z0 + 12), tex=s)
                    if (i + j) % 2 == 0:
                        m.fill(*box(i, j, z0 + 12, z0 + 28), tex=s)
                elif p == "columna":
                    a, e = cell // 4, cell - cell // 4
                    # up to the ceiling: the floor above stays its own, not
                    # a square of the column's stone on it
                    ztop = z1 - b.thick if k + 1 in b.floors else z1
                    m.fill(*box(i, j, z0, ztop, a, e), tex=s)
                    if z1 - z0 >= 24:
                        m.fill(*box(i, j, z0, z0 + 4), tex=s)
                        m.fill(*box(i, j, z1 - b.thick - 4, z1 - b.thick), tex=s)
                built += 1
                i += 1

    stairfloors = []
    # the steps of each flight, in slices of 4 along it, each as high as it
    # has come up, to the floor above
    for k, l, i0, j0, i1, j1, up, t in flights:
        z0, z1 = b.tops[k], b.tops[k + 1]
        x0, x1, y0, y1 = X(i0), X(i1), Y(j1 - 1), Y(j0 - 1)
        dx, dy = up[0], -up[1]                       # in the world, north is +y
        run = (x1 - x0) if dx else (y1 - y0)
        rise = z1 - z0
        if rise > run:
            out("aviso: %s: the stairs at (%d, %d) go up %d in %d: too steep to climb; %d tiles long at least"
                % (l.name, i0, j0, rise, run, int(math.ceil(rise / float(cell)))))
        n = run // STEP
        for s in range(n):
            top = z0 + int(math.ceil(rise * (s + 1) / float(n) / STEP)) * STEP
            a, e = s * STEP, (s + 1) * STEP
            if dx > 0:
                lo, hi = (x0 + a, y0), (x0 + e, y1)
            elif dx < 0:
                lo, hi = (x1 - e, y0), (x1 - a, y1)
            elif dy > 0:
                lo, hi = (x0, y0 + a), (x1, y0 + e)
            else:
                lo, hi = (x0, y1 - e), (x1, y1 - a)
            m.fill((lo[0], lo[1], z0), (hi[0], hi[1], top), tex=t)
            # a floor too, for the cut by storeys: it goes up the stairs
            # with the player, step by step (a crate isn't one)
            cx, cy = (lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0
            across = (hi[1] - lo[1]) if dx else (hi[0] - lo[0])
            for w in range(cell // 2, int(across), cell):
                if dx:
                    stairfloors.append((cx, lo[1] + w, top))
                else:
                    stairfloors.append((lo[0] + w, cy, top))
        built += 1

    def facing(dx, dy):
        """A frame whose front, where the camera of a side level is, faces
        (dx, dy) in the world."""
        return dy, -dx

    # windows: on each face of the wall, as in the levels from the side:
    # lit always inside (the side under a roof), at night outside
    for k, i, j in windows:
        z0, z1 = b.tops[k], b.tops[k + 1]
        zc = z0 + (z1 - z0 - b.thick) / 2.0 + 4
        l = b.storeys[k]
        axes = []
        for (ai, aj), (bi, bj) in (((1, 0), (-1, 0)), ((0, 1), (0, -1))):
            if not walled(k, i + ai, j + aj) and not walled(k, i + bi, j + bj):
                axes.append(((ai, aj), (bi, bj)))
        if not axes:
            out("aviso: %s (%d, %d): a window with walls all round it" % (l.name, i, j))
            continue
        for di, dj in axes[0]:
            inside = indoors(k, i + di, j + dj)
            model = "lamiae/ventana" + ("_siempre" if inside else "")
            wx, wy = dx, dy = di, -dj
            cx, cy = X(i) + cell / 2.0 + dx * cell / 2.0, Y(j) + cell / 2.0 + dy * cell / 2.0
            fr = Frame(cx, cy, *facing(dx, dy))
            FrameProps(props, fr).place(model, 0, 0, zc, yaw=0)
            if not inside:
                glows.add(model)
            # no shadows: the frame's would shimmer
            FrameMap(m, fr).add_entity("light", (0, 4, zc), [96, 255, 190, 110, 1, 0 if inside else 2])
            lights += 1

    # the objects
    start, coins, doors = None, 0, []
    H_px = H * src.tileheight
    for o, layer_k in b.objects:
        kind = sp(o.kind or o.name)
        k = int(sprop(o.properties, "planta", layer_k))
        if not 0 <= k <= b.count:
            raise Problem("object %d: planta %d: the building has floors 0 to %d" % (o.id, k, b.count))
        px, py = o.points()[0]
        x, y = ox + px * unit, oy + (H_px - py) * unit
        z = b.tops[k]
        i, j = int((px * unit) // cell), int((py * unit) // cell)

        def wall_next():
            """The wall next to the point: the face of it, and which way it faces."""
            best = None
            for di, dj in NEAR:
                if walled(k, i + di, j + dj) or (b.storeys.get(k) and piece_of(b.storeys[k].tile(i + di, j + dj)) == "puerta"):
                    dx, dy = di, -dj
                    fx = X(i) + cell / 2.0 + dx * cell / 2.0 if dx else x
                    fy = Y(j) + cell / 2.0 + dy * cell / 2.0 if dy else y
                    d = math.hypot(fx - x, fy - y)
                    if best is None or d < best[0]:
                        best = (d, fx, fy, -dx, -dy)
            if best is None:
                raise Problem("object %d (%s): no wall next to it, on floor %d" % (o.id, kind, k))
            return best[1:]

        if kind == "inicio":
            start = (x, y, z)
        elif kind == "moneda":
            m.add_entity("item", (x, y, z + 12), [0, 1], name="coin")
            coins += 1
        elif kind == "luz":
            r, g, bl = colour(sprop(o.properties, "color"))
            m.add_entity("light", (x, y, z + float(sprop(o.properties, "altura", 40))),
                         [int(sprop(o.properties, "radio", 96)), r, g, bl,
                          lm.L_VOLUMETRIC if lm.rays_wanted(sprop(o.properties, "rayos"), False) else 0,
                          int(sprop(o.properties, "grupo", 0))])
            lights += 1
        elif kind in lm.LAMPS:
            L = lm.LAMPS[kind]
            c = sprop(o.properties, "color")
            sc = float(sprop(o.properties, "escala", 100)) / 100.0
            if L["on"] == "wall":
                fx, fy, dx, dy = wall_next()
                fr = Frame(fx, fy, *facing(dx, dy))
                lm.place_lamp(FrameMap(m, fr), FrameProps(props, fr), kind, 0, 0,
                              z + float(sprop(o.properties, "altura", 36)), sc, colour(c) if c else None,
                              sprop(o.properties, "radio"), sprop(o.properties, "rayos"))
            else:
                lm.place_lamp(m, props, kind, x, y, z, sc, colour(c) if c else None, sprop(o.properties, "radio"),
                              sprop(o.properties, "rayos"))
            if L["night"]:
                glows.update(lm.lamp_models(kind))
            lights += 1
        elif kind == "particulas":
            tipo = es(str(sprop(o.properties, "tipo", "humo") or "humo"))
            lm.add_particles(m, tipo, x, y, z, float(sprop(o.properties, "escala", 100)) / 100.0,
                             sprop(o.properties, "radio"), particle_colour(sprop(o.properties, "color")),
                             sprop(o.properties, "altura"))
        elif kind == "niebla":
            h = float(sprop(o.properties, "alto", 32))
            fogs.append(lm.fog_volume(*world(x, y), b.tops[k] + h * 0.3, sprop(o.properties, "radio", 96), h,
                                      float(sprop(o.properties, "densidad", 2)),
                                      particle_colour(sprop(o.properties, "color"))))
        elif kind == "puerta":
            dest = str(sprop(o.properties, "destino", "") or "")
            if not dest:
                raise Problem("object %d: a puerta needs its destino: the level it leads to" % o.id)
            dest = os.path.splitext(os.path.basename(dest))[0]
            key = str(sprop(o.properties, "nombre", "") or "") or "|".join(sorted([name, dest]))
            tag = door_tag(key)
            half = float(sprop(o.properties, "ancho", 32)) / 2.0
            # against the wall next to it, the player goes through; who comes
            # in through it appears before it
            fx, fy, dx, dy = wall_next()
            ax, ay = -dy, dx
            corners = [world(fx + ax * half - dx * 6, fy + ay * half - dy * 6),
                       world(fx - ax * half + dx * 32, fy - ay * half + dy * 32)]
            xs, ys = [c[0] for c in corners], [c[1] for c in corners]
            doors.append("%d %d %d %d %s %d" % (min(xs), min(ys), max(xs), max(ys), dest, tag))
            yaw = int(round(math.degrees(math.atan2(dy, dx)))) - 90
            m.add_entity("teledest", (fx + dx * 56, fy + dy * 56, z + 4), [yaw % 360, tag])
        elif kind:
            out("aviso: %s: object %d: no class '%s' (inicio, moneda, luz, antorcha, farol, farola, puerta, particulas, niebla)"
                % (b.name, o.id, o.kind or o.name))
    if start is None:
        # on the first floor tile of floor 0
        for j in range(H - 1, -1, -1):
            for i in range(W):
                if floored(0, i, j) and not walled(0, i, j):
                    start = (X(i) + cell / 2.0, Y(j) + cell / 2.0, b.tops[0])
                    break
            if start:
                break

    # something for shiny materials to reflect, on each floor, every so often
    for k in range(b.count):
        zc = (b.tops[k] + b.tops[k + 1]) // 2
        for j in range(2, H, 12):
            for i in range(2, W, 12):
                if floored(k, i, j) and not walled(k, i, j):
                    m.add_entity("envmap", (X(i) + cell // 2, Y(j) + cell // 2, zc), [192])

    # the floors, each at its storey's height, every other tile (the engine
    # looks 48 round the player)
    floors = []
    for k in range(b.count + 1):
        for j in range(0, H, 2):
            for i in range(0, W, 2):
                if any(floored(k, i + di, j + dj) for di in (0, 1) for dj in (0, 1)):
                    floors.append((X(i) + cell, Y(j), b.tops[k]))
    floors = [world(x, y) + (z,) for x, y, z in floors + stairfloors]
    return {"start": (world(start[0], start[1]) + (start[2],)) if start else None, "floors": floors,
            "fogs": fogs, "glows": glows, "doors": doors, "count": count, "built": built, "lights": lights,
            "coins": coins, "storey": int(sprop(src.properties, "corte", max(24, b.height - 20)))}

def main(argv):
    return tw.run(build, argv, __doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
