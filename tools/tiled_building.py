#!/usr/bin/env python3
"""A building drawn by floors in Tiled, seen from above, made into a map of
the platformer: a castle, a dungeon, a mansion, with its walls, floors,
doors, windows, stairs and battlements.

    python3 tools/tiled_building.py BUILDING.tmx [ROOT] [mapname] [--watch]

writes, under ROOT (the repository, or your home folder for the engine):
  games/platformer/maps/<mapname>.ogz          the map
  games/platformer/maps/<mapname>-art.cfg      its materials and the rest

and adds the map to games/platformer/game.lua if it isn't there; mapname is the
map's name, or the file's name. In the game: /map <mapname>, and F8 loads
it again. With --watch, it makes the level again whenever it is saved.

Each floor of the building, from 0 at the bottom, is two tile layers:

  storey_N   what stands on floor N, as high as the floor: a tile of
             materials.tsx is a wall of its material; the pieces of
             plan.tsx are
               door: an opening, with the wall above it
               window: a wall with a window on each side of it, lit always
                 on the inside, at night on the outside (the side with no
                 roof over it)
               stairs: steps up to the next floor, towards where the
                 tile's arrow points (turn it in Tiled with Z); next tiles
                 of stairs the same way are one flight, as long and wide as
                 they are. A flight goes up one unit for each it goes along
                 at most: for floors 64 high, 4 tiles of 16 long. The floor
                 above it is opened over it
               battlement: a low wall, and every other tile higher
               column: with its base and its capital
               empty: nothing
  floor_N    the floor of floor N, of the material of its tiles; it is the
             ceiling of floor N - 1 too. Where there is none, there is a
             hole: a courtyard, a well, a moat (on floor 0, empty digs into
             the ground). floor_M, for M the floor above the last, is the
             roof

The pieces take the material of the walls next to them, or the layer's
property material, or the map's wall.

  layer properties   height of storey_N: how high floor N is, the map's
                     height, 64
  map properties     cell: units of the game a tile is, 16; height, 64;
                     thickness of floors, 8; door: how high doors are, 40;
                     wall: the material of pieces with none, stone;
                     terrain: the ground round the building, grass; fill:
                     under it, rock; hour: the hour it starts at (day and
                     night); name; materials: the set of materials,
                     elseways (by default) or legacy
  objects            points, each on the floor of its property storey, or
                     of the layer's (objects_N), or 0: start, light
                     (radius, colour, group, height above the floor, 40);
                     on the wall next to the point, as in the levels seen
                     from the side: torch, lantern, at height 36; streetlamp
                     (a street lamp), standing at the point; door, to the
                     level destination, the player going through against
                     the wall next to the point (name, width, as in
                     tools/tiled_side.py); rectangles: yard (or area), a
                     place open to the sky on its floor, a courtyard, seen
                     as an area (the chase camera, nothing cut) rather than
                     by storeys

For now the player walks freely in it, with a chase camera on a leash
(freecam); paths, squares and free zones, with their heights, come later.
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harmosmap as lm
import materials
import tiled
import tiled_world as tw
import tiled_actors
from tiled_world import Problem, norm
from tiled_side import Frame, FrameMap, FrameProps, colour, door_tag, particle_colour

BASE = 128          # the ground round the building; floor 0 is on it
MARGIN = 256        # world round the building, for the camera
STEP = 4            # how high a step is: the player climbs 4.1 at most
PIECES = ("door", "window", "stairs", "battlement", "column", "empty")
NEAR = ((1, 0), (-1, 0), (0, 1), (0, -1))           # in tiles: right, left, down, up


def nprop(props, name, default=None):
    for k, v in props.items():
        if norm(k) == name:
            return v
    return default


def numbered(name):
    """('storey', 2) for storey_2, or None."""
    base, _, n = str(name).rpartition("_")
    if base and n.isdigit():
        return norm(base), int(n)
    return None


class Building:
    """A building's Tiled map, read: its floors, from the bottom."""

    def __init__(self, path, base=BASE):
        self.path = path
        self.src = src = tiled.load(path)
        props = src.properties
        self.name = nprop(props, "name") or os.path.splitext(os.path.basename(path))[0]
        self.cell = int(nprop(props, "cell", 16))
        self.height = int(nprop(props, "height", 64))
        self.thick = int(nprop(props, "thickness", 8))
        self.door = int(nprop(props, "door", 40))
        self.hour = nprop(props, "hour")
        if self.cell % 8 or self.cell < 8:
            raise Problem("%s: cell is a multiple of 8 (16, 32 ...)" % path)
        if self.thick % 4 or not 4 <= self.thick < self.height:
            raise Problem("%s: thickness is a multiple of 4, less than height" % path)
        if src.tilewidth != src.tileheight:
            raise Problem("%s: the tiles must be square" % path)
        self.unit = self.cell / float(src.tilewidth)
        self.storeys, self.floors, self.objects, self.specials = {}, {}, [], {}
        for l in src.layers:
            if isinstance(l, tiled.TileLayer):
                n = numbered(l.name)
                if n and n[0] == "storey":
                    self.storeys[n[1]] = l
                elif n and n[0] == "floor":
                    self.floors[n[1]] = l
                elif n and n[0] in ("special", "special"):
                    self.specials[n[1]] = l
                else:
                    raise Problem("%s: a tile layer '%s' is none of storey_N, floor_N, special_N" % (path, l.name))
            elif isinstance(l, tiled.ObjectLayer):
                n = numbered(l.name)
                k = n[1] if n and n[0] == "objects" else 0
                self.objects += [(o, k) for o in l.objects]
        if not self.storeys and not self.floors:
            raise Problem("%s: no layers storey_0, floor_0 ..." % path)
        self.count = max(list(self.storeys) + [k - 1 for k in self.floors]) + 1
        # where each floor is: tops[k], up to the roof's, tops[count]
        self.tops, z = [], base
        for k in range(self.count + 1):
            self.tops.append(z)
            l = self.storeys.get(k)
            h = int(nprop(l.properties, "height", self.height)) if l else self.height
            if h % STEP or h <= self.thick:
                raise Problem("%s: storey_%d: height is a multiple of %d, more than thickness" % (path, k, STEP))
            z += h

    def piece(self, t):
        if t is None:
            return None
        p = nprop(t.properties, "piece") or (t.kind if norm(t.kind or "") in PIECES else None)
        return norm(p) if p else None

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
                if c is not None and self.piece(l.tile(*c)) == "door":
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
        n = norm(n)
        if n not in known:
            raise Problem("%s: no material '%s' (%s has %s)"
                          % (where, n, materials.source(), ", ".join(sorted(known))))
        return pal(n)
    return pal, material


def build(path, root, name=None, out=print):
    b = Building(path)
    tw.use_materials(b.src.properties)
    src, cell = b.src, b.cell
    name = name or b.name
    W, H = src.width, src.height
    size = 1024
    while size < W * cell + 2 * MARGIN or size < H * cell + 2 * MARGIN or size < b.tops[-1] + 256:
        size *= 2
    ox, oy = (size - W * cell) // 2, (size - H * cell) // 2
    ox, oy = ox - ox % cell, oy - oy % cell

    art = tw.base_art()
    pal, material = palette(art)

    m = lm.Map.new(size)
    props = lm.Props()
    material(norm(nprop(src.properties, "wall", "stone") or "stone"), "wall")
    # the ground round it, and under it
    m.fill((0, 0, 0), (size, size, BASE),
           tex=(material(nprop(src.properties, "fill", "rock") or "rock", "fill"),
                material(nprop(src.properties, "terrain", "grass") or "grass", "terrain")))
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
    if got["yards"]:
        # its yards: areas, seen by the chase camera, nothing cut
        graph = ["movepathclear"] + ['movezone %d %d %d %d %d %d 0 0 0 "area"' % (lo[0], lo[1], lo[2], hi[0], hi[1], hi[2])
                                     for lo, hi in got["yards"]]
        art += "// its yards, open to the sky, seen as areas (src/rpggame/rpgview.cpp, the view's modes)\n"
        art += "mapgraph = [\n\t" + "\n\t".join(graph) + "\n]\n"
    else:
        art += 'mapgraph = ""\n'
    art += 'mappath = ""\nmappathwidth = 64\n'
    art += 'mapview = "storey"\nmapstorey = %d\n' % got["storey"]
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
    # where its characters walk (tools/tiled_ways.py): what its doors lead to
    got["ways"].write(os.path.join(mapdir, name + ".wpt"))
    tw.register(root, name, out)
    out("wrote %s: %d floors, %d tiles, %d pieces, %d lights, %d actors"
        % (os.path.join(mapdir, name + ".ogz"), b.count, got["count"], got["built"], got["lights"], got["actors"]))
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
    wall_default = norm(nprop(src.properties, "wall", "stone") or "stone")
    material(wall_default, "wall")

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
        p = nprop(t.properties, "piece") or (t.kind if norm(t.kind or "") in PIECES else None)
        return norm(p) if p else None

    def stuff_of(t, where):
        """The material of a tile of materials.tsx: (sides, top)."""
        mt = nprop(t.properties, "material") or t.kind
        if not mt:
            raise Problem("%s: a tile with no material" % where)
        sides = material(mt, where)
        top = nprop(t.properties, "top")
        return (sides, material(top, where)) if top else (sides, sides)

    def near_stuff(l, i, j):
        """The material of the walls next to a piece: the most of them."""
        seen = {}
        for di, dj in NEAR + ((1, 1), (1, -1), (-1, 1), (-1, -1)):
            t = l.tile(i + di, j + dj)
            if t is not None and piece_of(t) is None:
                mt = norm(nprop(t.properties, "material") or t.kind or "")
                if mt:
                    seen[mt] = seen.get(mt, 0) + 1
        mt = max(sorted(seen), key=lambda k: seen[k]) if seen else \
            norm(nprop(l.properties, "material", wall_default) or wall_default)
        return material(mt, "%s (%d, %d)" % (l.name, i, j))

    def floored(k, i, j):
        l = b.floors.get(k)
        if l is None:
            return False
        t = l.tile(i, j)
        return t is not None and piece_of(t) != "empty"

    def indoors(k, i, j):
        """(i, j) on floor k has a floor, and a floor above it: a roof."""
        return floored(k, i, j) and any(floored(n, i, j) for n in range(k + 1, b.count + 1))

    def walled(k, i, j):
        """A wall stands at (i, j) on floor k, that something can hang on."""
        l = b.storeys.get(k)
        if l is None:
            return False
        t = l.tile(i, j)
        return t is not None and piece_of(t) in (None, "window", "battlement")

    # the floors: slabs of thickness under each floor's top; floor 0 is the
    # ground's top, and its empty digs into it
    count = 0
    for k, l in sorted(b.floors.items()):
        if k > b.count:
            raise Problem("%s: floor_%d is above the roof, floor_%d" % (path, k, b.count))
        z = b.tops[k]
        for j in range(H):
            for i in range(W):
                t = l.tile(i, j)
                if t is None:
                    continue
                p = piece_of(t)
                if p == "empty":
                    m.carve(*box(i, j, max(z - 64, 0) if k == 0 else z - b.thick, z))
                elif p is None:
                    m.fill(*box(i, j, z - b.thick, z), tex=stuff_of(t, "%s (%d, %d)" % (l.name, i, j)))
                    count += 1
                else:
                    raise Problem("%s (%d, %d): a %s on a floor: only materials and empty" % (l.name, i, j, p))

    # special materials (special_N, tiles of specials.tsx) on floor N:
    # water and lava fill what empty dug into the floor, up to a little under
    # it (a pool, a moat); what kills and invisible walls, the whole storey
    for k, l in sorted(b.specials.items()):
        if k > b.count:
            raise Problem("%s: special_%d is above the roof" % (path, k))
        z = b.tops[k]
        for j in range(H):
            for i in range(W):
                t = l.tile(i, j)
                if t is None:
                    continue
                name = norm(str(nprop(t.properties, "special") or t.kind or ""))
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
                if (i, j) in seen or piece_of(l.tile(i, j)) != "stairs":
                    continue
                up = l.turn(i, j, (0, -1))
                todo, cells = [(i, j)], []
                seen.add((i, j))
                while todo:
                    c = todo.pop()
                    cells.append(c)
                    for di, dj in NEAR:
                        n = (c[0] + di, c[1] + dj)
                        if n not in seen and piece_of(l.tile(*n)) == "stairs" and l.turn(n[0], n[1], (0, -1)) == up:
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
                if t is None or p == "empty" or p == "stairs":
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
                if p == "door":
                    m.fill(*box(i, j, min(z0 + b.door, z1 - STEP), z1), tex=s)
                elif p == "window":
                    m.fill(*box(i, j, z0, z1), tex=s)
                    windows.append((k, i, j))
                elif p == "battlement":
                    m.fill(*box(i, j, z0, z0 + 12), tex=s)
                    if (i + j) % 2 == 0:
                        m.fill(*box(i, j, z0 + 12, z0 + 28), tex=s)
                elif p == "column":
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
            model = "elseways/window" + ("_always" if inside else "")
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
    start, doors, yards = None, [], []
    H_px = H * src.tileheight
    actors = tiled_actors.Actors(m, nprop, Problem)
    for o, layer_k in b.objects:
        kind = norm(o.kind or o.name)
        k = int(nprop(o.properties, "storey", layer_k))
        if not 0 <= k <= b.count:
            raise Problem("object %d: storey %d: the building has floors 0 to %d" % (o.id, k, b.count))
        px, py = o.points()[0]
        x, y = ox + px * unit, oy + (H_px - py) * unit
        z = b.tops[k]
        i, j = int((px * unit) // cell), int((py * unit) // cell)

        def wall_next():
            """The wall next to the point: the face of it, and which way it faces."""
            best = None
            for di, dj in NEAR:
                if walled(k, i + di, j + dj) or (b.storeys.get(k) and piece_of(b.storeys[k].tile(i + di, j + dj)) == "door"):
                    dx, dy = di, -dj
                    fx = X(i) + cell / 2.0 + dx * cell / 2.0 if dx else x
                    fy = Y(j) + cell / 2.0 + dy * cell / 2.0 if dy else y
                    d = math.hypot(fx - x, fy - y)
                    if best is None or d < best[0]:
                        best = (d, fx, fy, -dx, -dy)
            if best is None:
                raise Problem("object %d (%s): no wall next to it, on floor %d" % (o.id, kind, k))
            return best[1:]

        if kind == "platform" and o.shape in ("polyline", "polygon"):
            # along its way on its storey (tiled_actors.py)
            actors.route(o, [(ox + qx * unit, oy + (H_px - qy) * unit, z) for qx, qy in o.points()])
        elif tiled_actors.is_actor(kind):
            actors.place(o, kind, (x, y, z + (12 if kind == "item" else 0)))
        elif kind == "start":
            start = (x, y, z)
        elif kind == "light":
            r, g, bl = colour(nprop(o.properties, "colour"))
            m.add_entity("light", (x, y, z + float(nprop(o.properties, "height", 40))),
                         [int(nprop(o.properties, "radius", 96)), r, g, bl,
                          lm.L_VOLUMETRIC if lm.rays_wanted(nprop(o.properties, "rays"), False) else 0,
                          int(nprop(o.properties, "group", 0))])
            lights += 1
        elif kind in lm.LAMPS:
            L = lm.LAMPS[kind]
            c = nprop(o.properties, "colour")
            sc = float(nprop(o.properties, "scale", 100)) / 100.0
            if L["on"] == "wall":
                fx, fy, dx, dy = wall_next()
                fr = Frame(fx, fy, *facing(dx, dy))
                lm.place_lamp(FrameMap(m, fr), FrameProps(props, fr), kind, 0, 0,
                              z + float(nprop(o.properties, "height", 36)), sc, colour(c) if c else None,
                              nprop(o.properties, "radius"), nprop(o.properties, "rays"))
            else:
                lm.place_lamp(m, props, kind, x, y, z, sc, colour(c) if c else None, nprop(o.properties, "radius"),
                              nprop(o.properties, "rays"))
            if L["night"]:
                glows.update(lm.lamp_models(kind))
            lights += 1
        elif kind == "particles":
            pkind = norm(str(nprop(o.properties, "kind", "smoke") or "smoke"))
            lm.add_particles(m, pkind, x, y, z, float(nprop(o.properties, "scale", 100)) / 100.0,
                             nprop(o.properties, "radius"), particle_colour(nprop(o.properties, "colour")),
                             nprop(o.properties, "height"))
        elif kind == "fog":
            h = float(nprop(o.properties, "tall", 32))
            fogs.append(lm.fog_volume(*world(x, y), b.tops[k] + h * 0.3, nprop(o.properties, "radius", 96), h,
                                      float(nprop(o.properties, "density", 2)),
                                      particle_colour(nprop(o.properties, "colour"))))
        elif kind in ("yard", "area"):
            # a place open to the sky on its floor (a courtyard), seen as an
            # area: the chase camera, nothing cut (the view's modes)
            if o.shape != "rectangle":
                raise Problem("object %d: a yard is a rectangle" % o.id)
            corners = [world(ox + qx * unit, oy + (H_px - qy) * unit) for qx, qy in o.points()]
            xs, ys = [c[0] for c in corners], [c[1] for c in corners]
            top = b.tops[k + 1] if k + 1 < len(b.tops) else z + 256
            yards.append(((min(xs), min(ys), z - 32), (max(xs), max(ys), top - 4)))
        elif kind == "door":
            dest = str(nprop(o.properties, "destination", "") or "")
            if not dest:
                raise Problem("object %d: a door needs its destination: the level it leads to" % o.id)
            dest = os.path.splitext(os.path.basename(dest))[0]
            key = str(nprop(o.properties, "name", "") or "") or "|".join(sorted([name, dest]))
            tag = door_tag(key)
            half = float(nprop(o.properties, "width", 32)) / 2.0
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
            out("aviso: %s: object %d: no class '%s' (start, light, torch, lantern, streetlamp, door, yard, particles, fog, "
                "critter, item, obstacle, container, platform, trigger)"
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

    ways, spot = walkways(b, flights, X, Y, world, piece_of, floored)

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
            "actors": actors.count, "yards": yards, "storey": int(nprop(src.properties, "cut", max(24, b.height - 20))),
            "ways": ways, "spot": spot}


def walkways(b, flights, X, Y, world, piece_of, floored):
    """Where its characters walk (tools/tiled_ways.py): a waypoint in the
    middle of each tile one can stand on, on each floor, linked to those
    next to it (across a corner only if both sides are free too), up each
    flight of stairs, and out of its doors to the outside, a tile out of
    each door and another beyond. Only what the doors lead to is kept.
    Returns the ways, in the world, with the waypoints out of the doors as
    ways.exits; and a place inside, on floor 0, under its roof (the
    middle of where one walks there), or None."""
    import tiled_ways
    cell = b.cell
    i0, j0, i1, j1 = b.extent()
    stairs, opened = set(), set()
    for k, l, a0, c0, a1, c1, up, t in flights:
        for i in range(a0, a1):
            for j in range(c0, c1):
                stairs.add((k, i, j))
                opened.add((k + 1, i, j))

    def free(k, i, j):
        if not (i0 <= i < i1 and j0 <= j < j1) or (k, i, j) in stairs or (k, i, j) in opened:
            return False
        if k == 0:
            l = b.floors.get(0)
            t = l.tile(i, j) if l is not None else None
            if t is not None and piece_of(t) == "empty":
                return False                     # dug into the ground: a well, a moat
        elif not floored(k, i, j):
            return False
        sp = b.specials.get(k)
        if sp is not None and sp.tile(i, j) is not None:
            return False                         # water, lava, what kills
        l = b.storeys.get(k)
        t = l.tile(i, j) if l is not None else None
        return t is None or piece_of(t) in ("door", "empty")

    def at(k, i, j, z=None):
        x, y = world(X(i) + cell / 2.0, Y(j) + cell / 2.0)
        return (x, y, b.tops[k] if z is None else z)

    w = tiled_ways.Ways()
    idx = {}
    for k in range(b.count + 1):
        for j in range(j0, j1):
            for i in range(i0, i1):
                if free(k, i, j):
                    idx[(k, i, j)] = w.add(at(k, i, j))
    for (k, i, j), n in idx.items():
        for di, dj in ((1, 0), (0, 1), (1, 1), (1, -1)):
            m = idx.get((k, i + di, j + dj))
            if m is None:
                continue
            if di and dj and ((k, i + di, j) not in idx or (k, i, j + dj) not in idx):
                continue
            w.link(n, m)
    # up the stairs: along the middle of each flight, from the tile before
    # its first step on its floor to the tile after its last on the next
    for k, l, a0, c0, a1, c1, up, t in flights:
        di, dj = up
        if di:
            j = (c0 + c1 - 1) // 2
            cells = [(i, j) for i in (range(a0, a1) if di > 0 else range(a1 - 1, a0 - 1, -1))]
        else:
            i = (a0 + a1 - 1) // 2
            cells = [(i, j) for j in (range(c0, c1) if dj > 0 else range(c1 - 1, c0 - 1, -1))]
        first, last = cells[0], cells[-1]
        below = idx.get((k, first[0] - di, first[1] - dj))
        above = idx.get((k + 1, last[0] + di, last[1] + dj))
        if below is None or above is None:
            continue
        z0, z1 = b.tops[k], b.tops[k + 1]
        prev = below
        for s, (i, j) in enumerate(cells):
            n = w.add(at(k, i, j, z0 + (z1 - z0) * (s + 0.5) / len(cells)))
            w.link(prev, n)
            prev = n
        w.link(prev, above)
    # out of its doors: a tile out of each tile of a door, and one beyond
    exits = []
    for (a0, c0, a1, c1), (di, dj) in b.outer_doors():
        for i in range(a0, a1):
            for j in range(c0, c1):
                inside = idx.get((0, i, j))
                if inside is None:
                    continue
                o1 = w.add(at(0, i + di, j + dj))
                o2 = w.add(at(0, i + 2 * di, j + 2 * dj))
                w.link(inside, o1)
                w.link(o1, o2)
                exits.append(o2)
    for a, bb in [(a, bb) for a in exits for bb in exits if a < bb]:
        if math.dist(w.nodes[a][:2], w.nodes[bb][:2]) <= cell * 1.5:
            w.link(a, bb)
    if not exits:
        w.exits = []
        return w, None
    # only what the doors lead to
    new = w.keep(w.reached(exits))
    w.exits = [new[e] for e in exits]
    # a place inside: under the roof on floor 0, the nearest to the middle
    # of those tiles
    inner = [(i, j) for (k, i, j), n in idx.items() if k == 0 and n in new
             and any(floored(m, i, j) for m in range(1, b.count + 1))]
    spot = None
    if inner:
        mi = sum(c[0] for c in inner) / float(len(inner))
        mj = sum(c[1] for c in inner) / float(len(inner))
        i, j = min(inner, key=lambda c: (c[0] - mi) ** 2 + (c[1] - mj) ** 2)
        spot = at(0, i, j)
    return w, spot

def main(argv):
    return tw.run(build, argv, __doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
