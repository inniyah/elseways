#!/usr/bin/env python3
"""A world of paths and squares, drawn in Tiled, made into a level of the
game: the ground from a tile layer of heights, the squares from
ellipses, the paths between them from polylines, trees and the rest from
objects. Seen from above in Tiled; in the game, the player goes along the
paths seen from the side and walks freely in the squares (moveprofile 3).

    python3 tools/tiled_world.py MAP.tmx ROOT [mapname]

writes, under ROOT (the repository, or your home folder for the engine):
  media/models/generated/<mapname>/      the ground
  games/elseways/maps/<mapname>.ogz      the map
  games/elseways/maps/<mapname>-art.cfg
  games/elseways/maps/<mapname>.wpt      where its characters walk

and adds the map to games/elseways/game.lua if it isn't there. mapname is the
map's "name" property, or the file's name. Then, in the game:
/map <mapname>, and F8 loads it again after you change it. With --watch,
it makes the level again whenever the map is saved.

What the map holds (see tools/tiled/ for an example and the tileset, and
tools/README.md):

  map properties  water: the water level, 144; width: of the paths, 32;
                  smoothing: how round the ground is, in pixels, 64;
                  scale: units of the game a pixel is, 1 (2 or 4 for a
                  bigger world); ground: the material of the ground where
                  nothing else is said, grass; ground_shore, by the water,
                  sand; ground_path, on paths and squares, dirt;
                  ground_slope, on steep slopes, scree; relief: how high
                  the gentle rises and hollows over the ground are, 16 (0:
                  none); relief_size: how far apart, 384; wild: how much
                  grows in the wild, 0 to 1, 0.5 (groves and meadows, bushes,
                  rocks, flowers by the ways; pines on snow and rock);
                  hour: the hour its day starts at (day and night go by;
                  none: always noon); ground_tile: how big the ground's
                  pieces are, 256 (a map up to 2048 a side) or 512 (bigger):
                  each a model the engine draws and culls by itself, so few
                  big ones cost less in a big world; ground_cubes: the
                  ground of cubes of that size, 16 (or 32 or 64), with their
                  corners pushed, as shaped in the editor, its materials
                  blended at their edges (the blend map) and the grass's
                  blades on the grass; 0: the ground a mesh, as above
                  (--cubes=N on the command line, whatever the map says);
                  slope_cubes: how steep the ground of cubes may be, 37
                  degrees (round plots and paths, a bank); materials: the set
                  of materials (config/materials/SET.cfg), elseways (the
                  game's, by default) or legacy (Lamiae's textures)
  terrain         a tile layer of the terrain.tsx tileset: each tile's
                  height and ground: the name of a material of the
                  map's set (grass, dirt, sand, rock, snow,
                  cobbles ...). The ground blends 4 materials at most
  squares         ellipses: places where paths meet, as big as drawn, or
                  radius units; cut: auto, never, always; view: high (or
                  area), the camera up looking down (by default), or side,
                  level from the side
  paths           polylines, smoothed into curves; an end on a square joins
                  it. width, cut; level: a level of
                  tools/tiled_side.py (its .tmx) along it, seen from the
                  side, its front (where the camera is) to the left as the
                  path goes: the path is straight then, from the square at
                  one end to the square at the other, north, south, east or
                  west, the level in the middle of it, at the height of the
                  ground there; its buildings with it, behind it. view:
                  side (from the side, as a street) or path (from beside
                  it, turning with it); left out, side along a level, path
                  if not
  objects         points and shapes by their class: start (a point), tree
                  (a point), forest (a rectangle or polygon), building (a point where its door is: plan, the
                  building's .tmx of tools/tiled_building.py; door, which
                  of its doors, 0; it faces the square or path nearest,
                  by a path with a doorstep, a little square, to it), yard
                  (a rectangle: an open place off the paths, walked freely,
                  seen as an area by the chase camera), chase (a
                  rectangle: open ground, seen from near and low behind
                  the player: round a castle, a lake to swim in),
                  location (a point:
                  a place the characters go to, by its name; radius, 24),
                  and the characters and the rest of tools/tiled_actors.py
                  (critter, item, obstacle...)

Where its characters walk (the .wpt, tools/tiled_ways.py): across the
squares, along the paths (but not along a level: its street is for the
player), and in its buildings, in and out of their doors and up their
stairs. The places they go to, by name (world.place in Lua): each square,
each building (its name, or its plan and number: inside it; and NAME door:
out of its door), and each location.

1 pixel in Tiled is scale units in the game (1 by default); the world is
the smallest the engine has that holds it (1024, 2048, ... 65536 a side),
and must be a multiple of 256 units a side; the tiles must be square.
"""

import math
import os
import random
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ewsmap as lm
import materials
import tiled
import tiled_actors

BASE = 96
GROUND_CUBES = None   # --cubes=N: the ground of cubes of N (0: a mesh), whatever the map says
STONE, WOOD, PLANK = 4, 3, 6
EXT_FRONT, EXT_BACK = 32, 48    # how far a level's ground goes on, in front and behind, in the world
TREES = ["legacy/vini/tree", "legacy/wind/trees/tree1", "legacy/wind/trees/green1", "legacy/vini/tree3"]
BUSHES = ["legacy/vini/bush", "legacy/wind/trees/shrub1"]
GRASS = ["legacy/wind/trees/grass1", "legacy/vini/grass"]
PINES = ["legacy/vini/pinetree", "legacy/ahab/background_trees/fir_1", "legacy/ahab/background_trees/fir_2"]
# bigger trees, seen from afar: they don't collide, so never by a way
FAR_TREES = ["legacy/ahab/background_trees/oak_1", "legacy/ahab/background_trees/oak_2", "legacy/ahab/background_trees/beech_1",
             "legacy/ahab/background_trees/beech_2", "legacy/ahab/background_trees/linden_1", "legacy/ahab/background_trees/linden_2"]
ROCKS = ["legacy/vini/rock", "legacy/vini/rock2", "legacy/ahab/rocks/rock_01", "legacy/ahab/rocks/rock_03", "legacy/ahab/rocks/rock_05",
         "legacy/ahab/rocks/rock_07"]
UNDERGROWTH = ["legacy/vini/mushroom", "legacy/ahab/plants1/bush1", "legacy/vini/plants/A"]
FLOWERS = ["legacy/vini/plants/A", "legacy/vini/plants/B", "legacy/vini/plants/C", "legacy/vini/plants/D"]
# the ground's materials (of the map's set) where nothing else is said:
# by the water, on paths and squares, on steep slopes, and everywhere else;
# the map's properties ground_shore, ground_path, ground_slope and ground
# change them, and the tiles' ground names one for its tile
GROUND_ROLES = (("shore", "sand"), ("path", "dirt"), ("slope", "scree"))
GROUND_BASE = "grass"
CUTS = {"": "", "auto": "", "never": "never", "always": "always", "no": "never", "yes": "always"}


def ground_materials(properties, grounds):
    """The ground's materials, in order: (name, (roles, tile names)) for each
    but the last, the rest, as (name, None). The terrain mesh blends 4 at
    most."""
    known = set(materials.names())

    def check(name, where):
        if name not in known:
            raise Problem("%s: no material '%s' (%s has %s)"
                          % (where, name, materials.source(), ", ".join(sorted(known))))
        return name

    order, uses = [], {}

    def use(name, role=None, tile=None):
        if name not in uses:
            order.append(name)
            uses[name] = (set(), set())
        if role:
            uses[name][0].add(role)
        if tile:
            uses[name][1].add(tile)

    for role, default in GROUND_ROLES:
        use(check(norm(prop(properties, "ground_" + role, default)), "ground_" + role), role=role)
    base = check(norm(prop(properties, "ground", GROUND_BASE)), "ground")
    for row in grounds:
        for g in row:
            use(check(g, "a tile's ground"), tile=g)
    if base in uses:
        order.remove(base)
    if len(order) + 1 > lm.TerrainMesh.MAXMATERIALS:
        raise Problem("the ground blends %d materials at most, and this map has %d: %s"
                      % (lm.TerrainMesh.MAXMATERIALS, len(order) + 1, ", ".join(order + [base])))
    return [(n, uses[n]) for n in order] + [(base, None)]


def waves(seed, size):
    """A smooth relief, -1 to 1, its rises about size apart: a few waves
    across each other, the same for the same seed (the map's name)."""
    rnd = random.Random(seed)
    parts = []
    for k, (wave, weight) in enumerate(((1.0, 0.5), (0.6, 0.3), (0.35, 0.2))):
        a = rnd.uniform(0, math.pi)
        parts.append((math.cos(a), math.sin(a), 2 * math.pi / (size * wave), rnd.uniform(0, 2 * math.pi),
                      rnd.uniform(0, 2 * math.pi), weight))

    def at(x, y):
        z = 0.0
        for cx, cy, f, p, q, w in parts:
            # two waves at right angles, multiplied: rises and hollows, not ridges
            z += w * math.sin((cx * x + cy * y) * f + p) * math.sin((-cy * x + cx * y) * f + q)
        return z * 1.6
    return at


def norm(word):
    """A name or value as the rest of this uses them: in lower case."""
    return str(word).strip().lower()


def prop(props, name, default=None):
    for k, v in props.items():
        if norm(k) == name:
            return v
    return default


def use_materials(props):
    """The map's set of materials (its property materials: elseways, the
    game's, or legacy, Lamiae's), for all that is made from it."""
    try:
        materials.use(str(prop(props, "materials", "") or ""))
    except ValueError as e:
        raise Problem(str(e))


def base_art():
    """The texture slots every map shares: the side level's art
    (games/elseways/maps/side-art.cfg, in the repository)."""
    path = os.path.normpath(os.path.join(HERE, "..", "games", "elseways", "maps", "side-art.cfg"))
    if not os.path.exists(path):
        raise Problem("%s is missing: the tools take the textures from it. Bring it back with\n"
                      "    git checkout games/elseways/maps/side-art.cfg" % path)
    with open(path) as f:
        return f.read()


class Problem(Exception):
    pass


def smooth(points, step=12.0):
    """A curve through the points (Catmull-Rom), a point every step or so."""
    if len(points) < 2:
        return list(points)
    out = []
    n = len(points)
    for k in range(n - 1):
        p0, p1, p2, p3 = points[max(k - 1, 0)], points[k], points[k + 1], points[min(k + 2, n - 1)]
        seg = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        parts = max(1, int(seg / step))
        for s in range(parts):
            t = s / float(parts)
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * (2 * p1[i] + (-p0[i] + p2[i]) * t + (2 * p0[i] - 5 * p1[i] + 4 * p2[i] - p3[i]) * t2
                                    + (-p0[i] + 3 * p1[i] - 3 * p2[i] + p3[i]) * t3) for i in range(2)))
    out.append(tuple(points[-1]))
    return out


def length(points):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:]))


def inside(poly, x, y):
    hit = False
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            hit = not hit
    return hit


def build(path, root, name=None, out=print):
    src = tiled.load(path)
    use_materials(src.properties)
    tw, th = src.tilewidth, src.tileheight
    if tw != th:
        raise Problem("the map's tiles must be square (they are %dx%d)" % (tw, th))
    scale = float(prop(src.properties, "scale", 1))
    if scale <= 0 or scale != int(scale):
        raise Problem("scale (units per pixel) must be a whole number: 1, 2, 4 ...")
    PW, PH = src.width * tw, src.height * th          # in Tiled's pixels
    W, H = int(PW * scale), int(PH * scale)          # in the game's units
    if W % 256 or H % 256:
        raise Problem("the map must make a multiple of 256 units a side (it makes %dx%d): with tiles of %d "
                      "pixels and scale %d, a multiple of %d tiles" % (W, H, tw, scale, max(1, int(256 // (tw * scale)))))
    worldsize = 1024
    while worldsize < max(W, H):
        worldsize *= 2
    if worldsize > 1 << 16:
        raise Problem("the world would be %d units a side; the engine's largest is 65536" % worldsize)
    T = tw * scale                                   # a tile, in units
    name = name or prop(src.properties, "name") or os.path.splitext(os.path.basename(path))[0]
    name = re.sub(r"[^A-Za-z0-9_]", "_", name)
    water = float(prop(src.properties, "water", 144))
    width = float(prop(src.properties, "width", 32))
    smoothing = float(prop(src.properties, "smoothing", 64)) * scale

    def world(px, py):
        """Tiled's pixels (y down) to the world (y up, north at the top)."""
        return (float(px) * scale, float(PH - py) * scale)

    def where(px, py):
        return "(%d, %d) in Tiled" % (px, py)

    def where_world(x, y):
        return where(x / scale, PH - y / scale)

    # --- the ground: heights and grounds from the terrain layer -------------
    layer = src.layer("terrain") or src.layer("terrain")
    if not isinstance(layer, tiled.TileLayer):
        raise Problem("no tile layer 'terrain' with the ground's heights")
    rows, grounds = [], []
    for jj in range(src.height):         # from the bottom of the map: world y up
        j = src.height - 1 - jj
        hr, gr = [], []
        for i in range(src.width):
            t = layer.tile(i, j)
            props = t.properties if t else {}
            hr.append(float(prop(props, "height", 168)))
            gr.append(norm(prop(props, "ground", "grass")))
        rows.append(hr)
        grounds.append(gr)
    # gentle relief over it (relief: how high, 16; relief_size: how far
    # apart its rises, 384), none under the water and less near it
    relief = float(prop(src.properties, "relief", 16))
    if relief > 0:
        undulate = waves(name, float(prop(src.properties, "relief_size", 384)) * 1.0)
        for jj, hr in enumerate(rows):
            for i, h in enumerate(hr):
                k = max(0.0, min(1.0, (h - water - 8) / 24.0))
                hr[i] = h + relief * k * undulate(T / 2.0 + i * T, T / 2.0 + jj * T)
    height = lm.HeightGrid(rows, origin=(T / 2.0, T / 2.0), step=T).smoothed(smoothing)

    def ground(x, y):
        i = min(max(int(x // T), 0), src.width - 1)
        j = min(max(int(y // T), 0), src.height - 1)
        return grounds[j][i]

    # the ground in pieces: each is a draw of its own (a few hundred in view
    # in a big world cost the CPU some milliseconds a frame), each culled by
    # itself (bigger ones, more of each drawn out of view); the weights of
    # its materials as fine whatever their size
    tile = int(prop(src.properties, "ground_tile", 256 if max(W, H) <= 2048 else 512))
    if tile < 64 or tile % 64:
        raise Problem("ground_tile must be a multiple of 64 units (it is %d)" % tile)
    terrain = lm.TerrainMesh(height, area=(0, 0, W, H), tile=tile, grid=8, weights=max(2, 64 * tile // 256))

    # --- squares -------------------------------------------------------------
    squares = []  # (x, y, radius, cut, label)
    sq = src.layer("squares") or src.layer("squares")
    for o in (sq.objects if isinstance(sq, tiled.ObjectLayer) else []):
        if o.shape != "ellipse":
            out("aviso: in 'squares', %s is not an ellipse: left out" % where(o.x, o.y))
            continue
        cx, cy = o.middle()
        x, y = world(cx, cy)
        r = float(prop(o.properties, "radius", 0)) or (o.width + o.height) / 4.0 * scale
        r = max(8.0, r)
        cut = CUTS.get(norm(prop(o.properties, "cut", "")), "")
        # the camera in it: up, looking down on it (high), or level, from
        # the side, as on the paths (lateral)
        view = norm(str(prop(o.properties, "view", "high") or "high"))
        if view not in ("high", "area", "side"):
            raise Problem("square %s: view is high (or area) or side" % (o.name or o.id))
        squares.append((x, y, r, cut, o.name or str(len(squares) + 1), view == "side"))
    for x, y, r, cut, label, _ in squares:
        z = sum(height(x + dx * r * 0.6, y + dy * r * 0.6) for dx in (-1, 0, 1) for dy in (-1, 0, 1)) / 9.0
        terrain.flatten((x - r, y - r), (x + r, y + r), z, margin=32)

    # --- paths ---------------------------------------------------------------
    edges = []  # (from id or -1, to id or -1, points, width, cut, level or None)
    edgeviews = []  # each one's view: "side", "path", or "" (as it is: side along a level, path if not)
    levels = []
    views = []      # in front of the levels, the camera's: no trees
    here = os.path.dirname(os.path.abspath(path))

    def place_level(f, pts, ends, o):
        """Where a level of tiled_side.py goes along the path pts: its
        frame, its ground's height, and what it takes up."""
        import tiled_side as ts
        if not f.endswith(".tmx"):
            f += ".tmx"
        lv = ts.Level(os.path.join(here, f))
        (ax, ay), (bx, by) = pts[0], pts[-1]
        dx, dy = bx - ax, by - ay
        if abs(dx) >= abs(dy):
            ux, uy, run, off = (1 if dx > 0 else -1), 0, abs(dx), abs(dy)
        else:
            ux, uy, run, off = 0, (1 if dy > 0 else -1), abs(dy), abs(dx)
        if off > 0.2 * run:
            raise Problem("the path at %s with the level %s goes neither north, south, east nor west: it runs "
                          "straight from end to end" % (where(*o.points()[0]), f))
        ra = squares[ends[0]][2] if ends[0] >= 0 else 0
        rb = squares[ends[1]][2] if ends[1] >= 0 else 0
        free = run - ra - rb
        if free < lv.length + 32:
            raise Problem("the path at %s is too short for the level %s: %d units between its squares, the level "
                          "is %d long" % (where(*o.points()[0]), f, free, lv.length))
        # in the middle of it, on the grid of the level's tiles, level with
        # the first end across
        s0 = ra + (free - lv.length) / 2.0
        g = lambda v: int(round(v / float(lv.cell))) * lv.cell
        ox, oy = g(ax + ux * s0), g(ay + uy * s0)
        if ux:
            oy = g(ay)
        else:
            ox = g(ax)
        frame = ts.Frame(ox, oy, ux, uy)
        L = lv.length
        # its ground: the height of the world at its ends, its first column
        # there; the world flattened under all of it, as low as its lowest
        # ground, from what is behind it to a little in front of it
        rows = []
        for l in lv.src.layers:
            if isinstance(l, tiled.TileLayer) and ts.norm(l.name) == "middle":
                for i in range(lv.src.width):
                    j = lv.src.height - 1
                    while j >= 0 and l.tile(i, j) is not None:
                        j -= 1
                    rows.append(lv.src.height - 1 - j)
        if not rows:
            raise Problem("%s: no tile layer 'middle'" % f)
        p0, p1 = frame.pt(0, 0), frame.pt(L, 0)
        gz = (height(*p0) + height(*p1)) / 2.0
        gz = max(gz, water + 16)
        gz = int(round(gz / float(lv.cell))) * lv.cell
        base = gz - rows[0] * lv.cell
        back = lv.width // 2 + 48 + EXT_BACK + lv.depth()
        front = lv.width // 2 + 32 + EXT_FRONT
        lo, hi = frame.box((0, -back, 0), (L, front, 0))
        # (not under the water: the world's water would flood its pits)
        terrain.flatten(lo[:2], hi[:2], max(base + min(rows) * lv.cell - 2, water + 4), margin=48)
        # and at its ends, as high as its first and last columns, for the
        # path to come up to them
        for x0, x1, r in ((-48, ts.MARGIN + lv.cell, rows[0]), (L - ts.MARGIN - lv.cell, L + 48, rows[-1])):
            elo, ehi = frame.box((x0, -lv.width // 2 - 8, 0), (x1, lv.width // 2 + 8, 0))
            terrain.flatten(elo[:2], ehi[:2], base + r * lv.cell - 1, margin=32)
        for x, y in (lo[:2], hi[:2]):
            if not (0 <= x <= W and 0 <= y <= H):
                raise Problem("the level %s along the path at %s goes out of the map" % (f, where(*o.points()[0])))
        # and in front of it, where the camera is (520 away, as on its own),
        # no trees: the camera would rise over them, to see the player
        vlo, vhi = frame.box((-64, front, 0), (L + 64, 600, 0))
        views.append((vlo[:2], vhi[:2]))
        return {"lv": lv, "frame": frame, "base": base, "box": (lo[:2], hi[:2]), "width": lv.width,
                "from": frame.pt(0, 0), "to": frame.pt(L, 0)}
    pl = src.layer("paths") or src.layer("paths")
    for o in (pl.objects if isinstance(pl, tiled.ObjectLayer) else []):
        if o.shape != "polyline":
            out("aviso: in 'paths', %s is not a polyline: left out" % where(o.x, o.y))
            continue
        pts = [world(*p) for p in o.points()]
        ends = []
        for k in (0, -1):
            px, py = pts[k]
            best = None
            for si, (x, y, r, cut, label, _) in enumerate(squares):
                d = math.hypot(px - x, py - y)
                if d <= r + 24 and (best is None or d < best[0]):
                    best = (d, si)
            ends.append(best[1] if best else -1)
        # from the middle of the square at either end
        if ends[0] >= 0:
            pts.insert(0, squares[ends[0]][:2])
        if ends[1] >= 0:
            pts.append(squares[ends[1]][:2])
        w = float(prop(o.properties, "width", width))
        cut = CUTS.get(norm(prop(o.properties, "cut", "")), "")
        pview = norm(str(prop(o.properties, "view", "") or ""))
        if pview not in ("", "side", "path"):
            raise Problem("the path at %s: view is side or path" % where(*o.points()[0]))
        if ends[0] < 0 and ends[1] < 0:
            out("aviso: the path at %s doesn't start or end on a square" % where(*o.points()[0]))
        lvfile = str(prop(o.properties, "level", "") or "")
        if lvfile:
            # a level seen from the side along it: straight, from end to end
            level = place_level(lvfile, pts, ends, o)
            curve = [pts[0], level["from"], level["to"], pts[-1]]
            levels.append(level)
            w, cut = level["width"], ""
            for seg in ([pts[0], level["from"]], [level["to"], pts[-1]]):
                terrain.path(seg, width=w + 8, grade=24)
            edges.append((ends[0], ends[1], curve, w, cut, level))
            edgeviews.append(pview)
            continue
        curve = smooth(pts)
        for x, y in curve:
            if not (8 <= x <= W - 8 and 8 <= y <= H - 8):
                raise Problem("the path at %s goes out of the map" % where(*o.points()[0]))
        edges.append((ends[0], ends[1], curve, w, cut, None))
        edgeviews.append(pview)
        terrain.path(curve, width=w + 8, grade=24)
    if not squares and not edges:
        raise Problem("no squares ('squares') and no paths ('paths')")

    # --- buildings, off the squares and the paths --------------------------
    # each a point in 'objects' where its door is: its door faces the
    # square or the path nearest to it, north, south, east or west, its
    # outer face a little into it (so that one walks from it through the
    # door), its floor 0 as high as the ground there, the ground under it
    # and in front of it flattened to that
    import tiled_building
    import tiled_side as ts
    houses = []      # (building, which door, frame, base, its box)
    housenames = []  # each one's name (the object's), for its locations
    ol = src.layer("objects")
    for o in (ol.objects if isinstance(ol, tiled.ObjectLayer) else []):
        if norm(o.kind or o.name) != "building":
            continue
        f = str(prop(o.properties, "plan", "") or "")
        if not f:
            raise Problem("building %d at %s needs its plan: the building's .tmx" % (o.id, where(o.x, o.y)))
        if not f.endswith(".tmx"):
            f += ".tmx"
        bpath = os.path.join(here, f)
        if not os.path.exists(bpath):
            raise Problem("building %d at %s: no %s" % (o.id, where(o.x, o.y), bpath))
        which = int(prop(o.properties, "door", 0))
        px, py = world(*o.points()[0])
        # the nearest edge of a square, or of a path (not one with a level)
        best = None
        for x, y, r, cut, label, _ in squares:
            d = math.hypot(px - x, py - y)
            if best is None or d - r < best[0]:
                best = (d - r, (x, y), r, "the square %s" % label)
        for a, b, curve, w, cut, lvl in edges:
            if lvl:
                continue
            for (ax, ay), (bx, by) in zip(curve, curve[1:]):
                seg = math.hypot(bx - ax, by - ay) or 1.0
                t = max(0.0, min(1.0, ((px - ax) * (bx - ax) + (py - ay) * (by - ay)) / (seg * seg)))
                mx, my = ax + (bx - ax) * t, ay + (by - ay) * t
                if any(math.hypot(mx - x, my - y) < r + 4 for x, y, r, _, _, _ in squares):
                    continue        # the part of it in a square: the square
                d = math.hypot(px - mx, py - my)
                if best is None or d - w / 2 < best[0]:
                    best = (d - w / 2, (mx, my), w / 2, "a path")
        if best is None:
            raise Problem("building %d at %s: no square or path for its door to face" % (o.id, where(o.x, o.y)))
        gap, (cx, cy), r, what = best
        if gap > 160:
            out("aviso: building %d at %s is %d units from %s, the nearest: it is moved up to it"
                % (o.id, where(o.x, o.y), gap, what))
        vx, vy = cx - px, cy - py
        if abs(vx) >= abs(vy):
            fx, fy = (1 if vx > 0 else -1), 0
        else:
            fx, fy = 0, (1 if vy > 0 else -1)
        # across the way it faces, where it is; along it, its face that far
        # into the square or the path (from its middle, there)
        lat = (px - cx) * -fy + (py - cy) * fx
        if what != "a path" and abs(lat) > r - 12:
            raise Problem("building %d at %s is too far to the side of %s for its door to face it: move it in front of it"
                          % (o.id, where(o.x, o.y), what))
        if what == "a path":
            # across the path: where it is nearest, its face a little into it
            lat, into = 0.0, r - 4
        else:
            into = math.sqrt(r * r - lat * lat) - 8
        b = tiled_building.Building(bpath)
        cell = b.cell
        g = lambda v: int(round(v / float(cell))) * cell

        def placed(back):
            """Its frame, its face back units back from where it'd be."""
            dxw, dyw = cx + -fy * lat - fx * (into + back), cy + fx * lat - fy * (into + back)
            # on the grid of its tiles, its face rounded into the square or path
            along = dxw * fx + dyw * fy
            along = int(math.ceil(along / float(cell))) * cell if (fx + fy) > 0 \
                else int(math.floor(along / float(cell))) * cell
            if fx:
                dxw, dyw = along * fx, g(dyw)
            else:
                dxw, dyw = g(dxw), along * fy
            frame = ts.Frame(dxw, dyw, fy, -fx)      # +y: out of its door, to the square or path
            got = ts.building_frame(frame, 0, 0, b, which)
            return frame, got[2], got[3]

        def crosses(lo, hi):
            """A path (or a square, but the one it faces) goes over the box."""
            for a, bb, curve, w, cut, lvl in edges:
                for (ax, ay), (bx, by) in zip(curve, curve[1:]):
                    n = max(1, int(math.hypot(bx - ax, by - ay) // 4))
                    for k in range(n + 1):
                        x, y = ax + (bx - ax) * k / n, ay + (by - ay) * k / n
                        if any(math.hypot(x - sx, y - sy) < sr for sx, sy, sr, _, _, _ in squares):
                            continue
                        e = w / 2 + 4
                        if lo[0] - e < x < hi[0] + e and lo[1] - e < y < hi[1] + e:
                            return True
            # a level along a path, with its buildings, or another building
            for (alo, ahi) in [l["box"] for l in levels] + [h[4] for h in houses]:
                if lo[0] < ahi[0] + 8 and alo[0] < hi[0] + 8 and lo[1] < ahi[1] + 8 and alo[1] < hi[1] + 8:
                    raise Problem("building %d at %s would be over a level or another building: move it"
                                  % (o.id, where(o.x, o.y)))
            for sx, sy, sr, _, label, _ in squares:
                if (sx, sy) == (cx, cy):
                    continue
                if math.hypot(sx - min(max(sx, lo[0]), hi[0]), sy - min(max(sy, lo[1]), hi[1])) < sr:
                    return True
            return False

        # back from the path, if it'd be over it (a path that isn't straight
        # north, south, east or west): a way of its own from the path to
        # its door, then
        back = 0
        frame, (lo, hi), door = placed(0)
        while crosses(lo, hi):
            back += cell
            if back > 256:
                raise Problem("building %d at %s: there is no room for it by %s: it would be over a path or a "
                              "square" % (o.id, where(o.x, o.y), what))
            frame, (lo, hi), door = placed(back)
        if back:
            if what != "a path":
                raise Problem("building %d at %s: by %s, it would be over a path: move it" % (o.id, where(o.x, o.y), what))
            # a doorstep: a little square from the path's middle to a
            # little inside the door, walked across freely, the camera up
            dx0, dy0 = frame.pt(door[0], door[1] - 8)
            sx0, sy0 = (cx, dy0) if fx else (dx0, cy)
            rr = math.hypot(dx0 - sx0, dy0 - sy0) / 2.0
            sx, sy = (sx0 + dx0) / 2.0, (sy0 + dy0) / 2.0
            # (as a square in a level: the camera stays as on the path, rather
            # than rising over it on the way to the door, and then coming down
            # into the building)
            squares.append((sx, sy, max(rr, 24.0), "", "doorstep %d" % o.id, True))
            terrain.flatten((sx - rr, sy - rr), (sx + rr, sy + rr), terrain.height(cx, cy), margin=24)
        # as high as the square or the path there, as flattened
        z = terrain.height(cx, cy)
        base = int(round(max(z, water + 8) / 4.0)) * 4
        b = tiled_building.Building(bpath, base=base)
        for x, y in (lo, hi):
            if not (0 <= x <= W and 0 <= y <= H):
                raise Problem("building %d at %s goes out of the map" % (o.id, where(o.x, o.y)))
        # going back to the ground round it as gently as it is far from it
        # (a slope of 1 in 3 at most), for the paths by it to stay walkable
        off = max(abs(height(x, y) - base) for x in (lo[0] - 40, (lo[0] + hi[0]) / 2, hi[0] + 40)
                  for y in (lo[1] - 40, (lo[1] + hi[1]) / 2, hi[1] + 40))
        terrain.flatten(lo, hi, base - 1, margin=max(40, min(160, 3 * off)))
        houses.append((b, which, frame, base, (lo, hi), o.id))
        housenames.append(str(o.name or "").strip() or "%s %d" % (os.path.splitext(f)[0], o.id))

    # how steep the paths are, once the ground is cut level across them
    for a, b, curve, w, cut, lvl in edges:
        steep = None
        for (ax, ay), (bx, by) in zip(curve, curve[1:]):
            run = math.hypot(bx - ax, by - ay)
            if run > 0:
                angle = math.degrees(math.atan(abs(terrain.height(bx, by) - terrain.height(ax, ay)) / run))
                if angle > 30 and (steep is None or angle > steep[0]):
                    steep = (angle, ax, ay)
        if steep:
            out("aviso: a path is too steep to walk (%d degrees) at %s" % (steep[0], where_world(steep[1], steep[2])))

    # --- grounds ---------------------------------------------------------------
    def insquare(x, y, extra=0):
        return any(math.hypot(x - sx, y - sy) <= r + extra for sx, sy, r, _, _, _ in squares)

    role_when = {
        "shore": lambda x, y, z, slope: z < water + 6,
        "path": lambda x, y, z, slope: terrain.near_path(x, y) or insquare(x, y, 4),
        "slope": lambda x, y, z, slope: slope > 34,
    }
    for gname, layer_ground in ground_materials(src.properties, grounds):
        diffuse, normal = materials.textures(gname)
        if layer_ground is None:
            terrain.material(diffuse, normalmap=normal)       # the rest
            continue
        roles, tiles = layer_ground

        def when(x, y, z, slope, roles=roles, tiles=tiles):
            return ground(x, y) in tiles or any(role_when[r](x, y, z, slope) for r in roles)
        terrain.material(diffuse, when, normalmap=normal)
    # each time in a folder of its own: the game keeps the models it has
    # loaded, and would show the ground made before under the same names
    # (removing the one before only at the end, once the map uses the new:
    # the game may load the map while this one is being made)
    gendir = os.path.join(root, "media", "models", "generated", name)
    build = "b%d" % int(time.time() * 1000)
    cubes = int(GROUND_CUBES if GROUND_CUBES is not None else prop(src.properties, "ground_cubes", 16))
    ground_corners = []   # where three grounds meet still: (x, y, on a slope), to cover
    if cubes and cubes not in (16, 32, 64):
        raise Problem("ground_cubes is 0 (a mesh), 16, 32 or 64 (it is %d)" % cubes)
    models = [] if cubes else terrain.write(root, "generated/%s/%s" % (name, build), bottom=BASE + 1)

    m = lm.Map.new(worldsize)
    m.fill((0, 0, 0), (worldsize, worldsize, BASE), tex=STONE)

    # the levels along the paths, and their buildings, of cubes on the
    # flattened ground; their props, materials, floors and the rest with
    # the world's
    sideart = base_art()
    pal, material = tiled_building.palette(sideart)

    if cubes:
        # the ground of cubes. Its materials (those of the mesh, in the same
        # order: shore, path, slope, tiles painted, and the rest) on a grid
        # of 16 units; a column on one material has its slot; one where two
        # meet, the first (the rest, if it is one of them) with the other as
        # its layer, and the blend map, at 2 units, says which shows where:
        # soft edges as the mesh's, and the grass's blades only where the
        # grass is. The sides of the slope's material, where steps show them
        import numpy as np
        gnames = [g for g, _ in ground_materials(src.properties, grounds)]
        rest_k = len(gnames) - 1
        side_slot = pal(norm(prop(src.properties, "ground_slope", "scree")))
        G = 16
        nx, ny = W // G + 1, H // G + 1
        cls = np.array([[terrain.pick(i * G, j * G) for i in range(nx)] for j in range(ny)], dtype=np.int16)
        # a column shows two materials at most (its own and its layer's):
        # where three met (a path cut into a bank, a slope by the shore),
        # the third's edge was a column's, square. The slope's ground
        # (scree) gives way a cell round paths and shores to theirs: trodden
        # earth along a path over a bank, sand by the water
        roles = [set((u or ((), ()))[0]) for _, u in ground_materials(src.properties, grounds)]
        slope_ks = [k for k, r in enumerate(roles) if "slope" in r and k != rest_k]

        def around(ks):
            m = np.isin(cls, ks)
            p = np.pad(m, 1)
            return m | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:] \
                | p[:-2, :-2] | p[:-2, 2:] | p[2:, :-2] | p[2:, 2:]
        for role in ("path", "shore"):
            ks = [k for k, r in enumerate(roles) if role in r and k != rest_k and k not in slope_ks]
            if slope_ks and ks:
                cls[np.isin(cls, slope_ks) & around(ks)] = ks[0]
        # the map's own ground (the rest: grass, snow in the mountains, sand
        # in a desert) comes between any two others: a column blends two
        # materials, its own and its layer's, and where three met the
        # third's corner showed square. Where two others touch, the lesser
        # gives way a cell to it: a path's earth over the shore's sand, the
        # shore's over what the tiles paint, those over the slope's scree.
        # But a path and the scree of the slope it climbs touch (a strip of
        # grass along it up a bank looked like a garden): where they meet
        # the grass too, a stone or a bush covers the corner (below)
        path_ks = [k for k, r in enumerate(roles) if "path" in r and k != rest_k]
        order = [k for role in ("path", "shore") for k, r in enumerate(roles) if role in r and k != rest_k]
        order += [k for k in range(len(roles)) if k not in order and k != rest_k and k not in slope_ks]
        order += [k for k in slope_ks if k not in order]
        seen = []
        for k in order:
            if k in seen:
                continue
            if seen:
                keep_by = [q for q in seen if not (k in slope_ks and q in path_ks)]
                if keep_by:
                    cls[(cls == k) & around(keep_by)] = rest_k
            seen.append(k)
        # a little unevenness for the edges, on a grid of 8 units
        rng = np.random.default_rng(11)
        rough = rng.random((H // 64 + 2, W // 64 + 2))
        threes = {}      # (column x, y) -> the materials of a column where three meet
        ground_corners.clear()
        tops = {}
        blends = {}      # (column x, y) -> the index of its top material, where two meet
        plain = {}       # (column x, y) -> the index of its one material
        for cy in range(0, H, cubes):
            for cx in range(0, W, cubes):
                i0, j0 = cx // G, cy // G
                # the samples its blend is made of (at its corners, and
                # between them): not the neighbours', whose third material
                # it need not blend, and then had shown square
                win = cls[j0:min(j0 + cubes // G + 1, ny), i0:min(i0 + cubes // G + 1, nx)]
                ks, counts = np.unique(win, return_counts=True)
                if len(ks) == 1:
                    tops[(cx, cy)] = pal(gnames[int(ks[0])])
                    plain[(cx, cy)] = int(ks[0])
                    continue
                # the two most there (three: where a path comes to a shore,
                # the two it blends rather than the grass beside)
                if len(ks) >= 3:
                    threes[(cx, cy)] = [int(k) for k in ks]
                    # the corner away from the path, for what covers it
                    off = [(a, b) for b in range(win.shape[0]) for a in range(win.shape[1])
                           if int(win[b, a]) not in path_ks]
                    ax = sum(a for a, _ in off) / float(len(off)) if off else 0.5
                    ay = sum(b for _, b in off) / float(len(off)) if off else 0.5
                    ground_corners.append((i0 * G + ax * G, j0 * G + ay * G,
                                           any(int(k) in slope_ks for k in ks)))
                order = [int(k) for k in ks[np.argsort(-counts, kind="stable")]][:2]
                top = rest_k if rest_k in order else order[0]
                under = next(k for k in order if k != top)
                tops[(cx, cy)] = pal.layered(gnames[top], gnames[under])
                blends[(cx, cy)] = top

        def column(x, y):
            c = (int(x) // cubes * cubes, int(y) // cubes * cubes)
            return (side_slot, tops.get(c, pal(gnames[rest_k])))

        # the heights at the cubes' corners, no steeper than slope_cubes
        # degrees (37) between them: cubes can't lean more than 45 without a
        # step, and the ground round a flattened plot or a path cut into a
        # slope would be a wall. What is built on stays (the plots, squares
        # and streets flattened for it); the ground round it comes to it,
        # up as a bank where it is lower, down as a cutting where higher;
        # then what is still too steep rises a little
        rise = cubes * math.tan(math.radians(float(prop(src.properties, "slope_cubes", 37))))
        diag = rise * math.sqrt(2)
        cxs, cys = W // cubes + 1, H // cubes + 1
        Hc = np.array([[terrain.height(i * cubes, j * cubes) for i in range(cxs)] for j in range(cys)])
        fixed = np.zeros_like(Hc, dtype=bool)
        for j in range(cys):
            for i in range(cxs):
                x, y = i * cubes, j * cubes
                if any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1, _, _ in terrain.pads):
                    fixed[j, i] = True

        # the bottom of lakes and ponds goes down from the shore at once, as
        # deep as the world lets it (the ground is no lower than BASE): a
        # gentle bed made shelves just under the water, the ground's layers
        # being every cube, and the shallow water over them foamed in
        # squares. The slope limit below makes the bank from the shore
        deep = max(water - (BASE + 8), 0.0)
        Hc = np.where(~fixed & (Hc < water), water - np.minimum((water - Hc) * 3.0, deep), Hc)

        def spread(a, op, d1, d2, fill):
            # a cone from each fixed corner: d1 each cube along, d2 across
            for _ in range(cxs + cys):
                pad = np.pad(a, 1, mode="constant", constant_values=fill)
                new = op.reduce([a, pad[1:-1, :-2] + d1, pad[1:-1, 2:] + d1, pad[:-2, 1:-1] + d1, pad[2:, 1:-1] + d1,
                                 pad[:-2, :-2] + d2, pad[:-2, 2:] + d2, pad[2:, :-2] + d2, pad[2:, 2:] + d2])
                if np.array_equal(new, a):
                    break
                a = new
            return a
        if fixed.any():
            hi_ = spread(np.where(fixed, Hc, np.inf), np.minimum, rise, diag, np.inf)
            lo_ = spread(np.where(fixed, Hc, -np.inf), np.maximum, -rise, -diag, -np.inf)
            # two plots too close for a slope between them: halfway
            Hc = np.where(fixed, Hc, np.where(lo_ > hi_, (lo_ + hi_) / 2, np.clip(Hc, lo_, hi_)))
        for _ in range(256):
            pad = np.pad(Hc, 1, mode="edge")
            lift = np.maximum.reduce([pad[1:-1, :-2] - rise, pad[1:-1, 2:] - rise, pad[:-2, 1:-1] - rise, pad[2:, 1:-1] - rise,
                                      pad[:-2, :-2] - diag, pad[:-2, 2:] - diag, pad[2:, :-2] - diag, pad[2:, 2:] - diag])
            new = np.where(fixed, Hc, np.maximum(Hc, lift))
            if np.allclose(new, Hc):
                break
            Hc = new

        # each cube's corners within one layer of cubes: where the ground
        # went through a layer's floor inside a cube, the cube above could
        # only slope from its own floor, over the whole cube, and the ground
        # came out in steps. The corners nearest that floor go onto it (those
        # of the side that moves less; not those of a plot): the line where
        # the ground crosses a layer goes along the cubes' edges
        Hc = np.round(Hc * 8.0 / cubes) * cubes / 8.0    # the engine's eighths
        for _ in range(16):
            moved = False
            for j in range(cys - 1):
                for i in range(cxs - 1):
                    cs = [(j, i), (j, i + 1), (j + 1, i), (j + 1, i + 1)]
                    hs = [Hc[c] for c in cs]
                    lo_l = math.floor((min(hs) - BASE) / cubes)
                    if max(hs) <= BASE + (lo_l + 1) * cubes:
                        continue
                    b = BASE + (lo_l + 1) * cubes    # the lowest floor it goes through
                    under = [c for c in cs if Hc[c] < b]
                    over = [c for c in cs if Hc[c] > b]
                    can_u = not any(fixed[c] for c in under)
                    can_o = not any(fixed[c] for c in over)
                    if not (can_u or can_o):
                        continue
                    cost_u = sum(b - Hc[c] for c in under)
                    cost_o = sum(Hc[c] - b for c in over)
                    for c in (under if can_u and (cost_u <= cost_o or not can_o) else over):
                        Hc[c] = b
                    moved = True
            if not moved:
                break

        def ground_height(x, y):
            fx = min(max(x / float(cubes), 0.0), cxs - 1.000001)
            fy = min(max(y / float(cubes), 0.0), cys - 1.000001)
            i, j = int(fx), int(fy)
            ax, ay = fx - i, fy - j
            return float(Hc[j, i] * (1 - ax) * (1 - ay) + Hc[j, i + 1] * ax * (1 - ay)
                         + Hc[j + 1, i] * (1 - ax) * ay + Hc[j + 1, i + 1] * ax * ay)

        # from here on the ground is the cubes' ground: water, trees, people
        terrain.height = ground_height
        top_z = float(Hc.max()) + 96
        top_z = min(worldsize, -(-int(top_z) // cubes) * cubes)
        m.heightfield((0, 0, BASE), (W, H, top_z), ground_height, tex=column, size=cubes)

        # where three materials meet a column can't blend them (a face has
        # its own and one layer): its corner of the third showed square. It
        # is made again of small cubes (2, 4 or 8), each of the two materials of its
        # own corner, the third's square that small. Its corners stay on
        # the big cube's edges (the neighbours' sides), and each small cube
        # within a layer of its own size, or it would show a step: where
        # the ground is too steep for that, the column stays as it was
        fine = {}        # (small column x, y) -> (top, under) or (k,)
        finecols = []
        rng_f = np.random.default_rng(12)

        def weights(ks, x, y):
            # each material's share at a point, as the blend map's texels
            # take it (between the samples of the grid of G), a little uneven
            fx, fy = x / float(G), y / float(G)
            i, j = min(int(fx), nx - 2), min(int(fy), ny - 2)
            ax, ay = fx - i, fy - j
            return {k: (float(cls[j, i] == k) * (1 - ax) * (1 - ay) + float(cls[j, i + 1] == k) * ax * (1 - ay)
                        + float(cls[j + 1, i] == k) * (1 - ax) * ay + float(cls[j + 1, i + 1] == k) * ax * ay)
                    for k in ks}
        finesize = {}    # (column x, y) -> the size of its small cubes

        def fine_heights(cx, cy, FINE):
            # the small columns' corners, on the big cube's surface; None
            # where one of them would cross a layer of its own size
            c00, c10 = Hc[cy // cubes, cx // cubes], Hc[cy // cubes, cx // cubes + 1]
            c01, c11 = Hc[cy // cubes + 1, cx // cubes], Hc[cy // cubes + 1, cx // cubes + 1]
            n_ = cubes // FINE
            hs = {}
            for b in range(n_ + 1):
                for a in range(n_ + 1):
                    u, v = a / float(n_), b / float(n_)
                    z = c00 * (1 - u) * (1 - v) + c10 * u * (1 - v) + c01 * (1 - u) * v + c11 * u * v
                    hs[(cx + a * FINE, cy + b * FINE)] = round(z * 8.0 / FINE) * FINE / 8.0
            for b in range(n_):
                for a in range(n_):
                    q = [hs[(cx + (a + da) * FINE, cy + (b + db) * FINE)] for db in (0, 1) for da in (0, 1)]
                    layer = math.floor((min(q) - BASE) / FINE)
                    if max(q) > BASE + (layer + 1) * FINE:
                        return None
            return hs
        for (cx, cy), ks in sorted(threes.items()):
            # as small as the slope lets: 2 (a texel of the blend map each,
            # its own two materials), 4, or 8 where steeper
            for FINE in (2, 4, 8):
                if FINE < cubes:
                    hs = fine_heights(cx, cy, FINE)
                    if hs is not None:
                        break
            else:
                continue
            if hs is None:
                continue
            finesize[(cx, cy)] = FINE
            n_ = cubes // FINE
            c00, c10 = Hc[cy // cubes, cx // cubes], Hc[cy // cubes, cx // cubes + 1]
            c01, c11 = Hc[cy // cubes + 1, cx // cubes], Hc[cy // cubes + 1, cx // cubes + 1]
            for b in range(n_):
                for a in range(n_):
                    x, y = cx + a * FINE, cy + b * FINE
                    share = {k: 0.0 for k in ks}
                    # how much of each there is over it (its corners and
                    # middle): the two most, blended, so that even a small
                    # cube of one has the soft edge of the next
                    for t in range(9):
                        w = weights(ks, x + (t % 3) * FINE * 0.5, y + (t // 3) * FINE * 0.5)
                        for k in ks:
                            share[k] += w[k]
                    two = [k for k in sorted(share, key=lambda k: -share[k]) if share[k] > 0.05][:2]
                    if len(two) == 1:
                        fine[(x, y)] = (two[0],)
                    else:
                        top = rest_k if rest_k in two else two[0]
                        fine[(x, y)] = (top, two[1] if two[0] == top else two[0])
            lo_z = BASE + math.floor((min(c00, c10, c01, c11) - BASE) / cubes) * cubes
            finecols.append(((cx, cy), lo_z, hs))

        def fine_at(x, y):
            fs = finesize[(int(x) // cubes * cubes, int(y) // cubes * cubes)]
            return fine[(int(x) // fs * fs, int(y) // fs * fs)]

        def fine_tex(x, y):
            f = fine_at(x, y)
            if len(f) == 1:
                return (side_slot, pal(gnames[f[0]]))
            return (side_slot, pal.layered(gnames[f[0]], gnames[f[1]]))
        # (the column's big cube is made over: cut into, it turns solid,
        # and the small ones are shaped in it)
        straight = getattr(m, "straighten", False)
        m.straighten = True
        for (cx, cy), lo_z, hs in finecols:
            m.heightfield((cx, cy, lo_z), (cx + cubes, cy + cubes, lo_z + cubes),
                          lambda x, y, hs=hs: hs.get((int(x), int(y)), ground_height(x, y)), tex=fine_tex,
                          size=finesize[(cx, cy)])
        m.straighten = straight

        # the blend map: 255 where the column's own material, 0 where its
        # layer's, soft between, over the texels (2 units) of each column
        # where two meet
        blocks = {}
        n = cubes // 2
        t = (np.arange(n) * 2 + 1.0)
        for (cx, cy), top in blends.items():
            fx = (cx + t) / G
            fy = (cy + t) / G
            ix = np.clip(np.floor(fx).astype(int), 0, nx - 2)
            iy = np.clip(np.floor(fy).astype(int), 0, ny - 2)
            ax, ay = fx - ix, fy - iy
            ind = (cls == top).astype(np.float32)
            w = (ind[iy[:, None], ix[None, :]] * (1 - ax[None, :]) * (1 - ay[:, None])
                 + ind[iy[:, None], ix[None, :] + 1] * ax[None, :] * (1 - ay[:, None])
                 + ind[iy[:, None] + 1, ix[None, :]] * (1 - ax[None, :]) * ay[:, None]
                 + ind[iy[:, None] + 1, ix[None, :] + 1] * ax[None, :] * ay[:, None])
            # uneven, as trodden ground is
            gx, gy = (cx + t) / 64.0, (cy + t) / 64.0
            rx, ry = np.floor(gx).astype(int), np.floor(gy).astype(int)
            bx_, by_ = gx - rx, gy - ry
            r = (rough[ry[:, None], rx[None, :]] * (1 - bx_[None, :]) * (1 - by_[:, None])
                 + rough[ry[:, None], rx[None, :] + 1] * bx_[None, :] * (1 - by_[:, None])
                 + rough[ry[:, None] + 1, rx[None, :]] * (1 - bx_[None, :]) * by_[:, None]
                 + rough[ry[:, None] + 1, rx[None, :] + 1] * bx_[None, :] * by_[:, None])
            w = w + 0.35 * (r - 0.5)
            v = np.clip((w - 0.3) / 0.4, 0, 1)
            v = (v * v * (3 - 2 * v) * 255 + 0.5).astype(np.uint8)
            key = (cx // 128, cy // 128)
            block = blocks.get(key)
            if block is None:
                block = blocks[key] = np.full((64, 64), 255, np.uint8)
            ox, oy = (cx % 128) // 2, (cy % 128) // 2
            block[oy:oy + n, ox:ox + n] = v
        # the columns of one material in those blocks: as a column where two
        # meet would have them, the rest its own texture and the others its
        # layer's; the blend map is filtered from one texel to the next, and
        # a blending column beside one would take the wrong side of it
        for (cx, cy), k in plain.items():
            block = blocks.get((cx // 128, cy // 128))
            if block is not None:
                ox, oy = (cx % 128) // 2, (cy % 128) // 2
                block[oy:oy + n, ox:ox + n] = 255 if k == rest_k else 0
        # the columns made finer: each texel its small column's two
        # materials, as much of each as they have there
        for (cx, cy), lo_z, hs in finecols:
            key = (cx // 128, cy // 128)
            block = blocks.get(key)
            if block is None:
                block = blocks[key] = np.full((64, 64), 255, np.uint8)
            ks = threes[(cx, cy)]
            for ty in range(cubes // 2):
                for tx in range(cubes // 2):
                    x, y = cx + tx * 2 + 1.0, cy + ty * 2 + 1.0
                    f = fine_at(x, y)
                    if len(f) == 1:
                        val = 255 if f[0] == rest_k else 0
                    else:
                        w = weights(ks, x, y)
                        tot = w[f[0]] + w[f[1]]
                        r = rough[int(y) // 64, int(x) // 64]
                        a = (w[f[0]] / tot if tot > 0 else 0.5) + 0.35 * (r - 0.5)
                        a = min(max((a - 0.3) / 0.4, 0.0), 1.0)
                        val = int(a * a * (3 - 2 * a) * 255 + 0.5)
                    block[(cy % 128) // 2 + ty, (cx % 128) // 2 + tx] = val
        m.set_blendmap({k: b.tobytes() for k, b in blocks.items()})
        out("the ground: %d columns where three materials meet, made of cubes of %s"
            % (len(threes), ", ".join("%d: %d" % (f, sum(1 for v in finesize.values() if v == f)) for f in (2, 4, 8))))
        m.straighten = True    # the streets and buildings are cut into it
    if cubes:
        # the ground of cubes hides the water under it: flooded wherever it
        # comes near the water's level at all, the shore is where the ground
        # meets the water, not the edge of a cell. By whole cubes of the
        # ground: a cube's top is two triangles, not the curve between its
        # corners, and a cell going by that curve left the water's side
        # standing over the sand where the triangle was lower
        # (not where it was flattened to build on: a street or a house lower
        # than the water is dry)
        def wet(x, y):
            if any(x0 - 4 <= x <= x1 + 4 and y0 - 4 <= y <= y1 + 4 for x0, y0, x1, y1, _, _ in terrain.pads):
                return water + 1
            i = min(max(int(x // cubes), 0), cxs - 2)
            j = min(max(int(y // cubes), 0), cys - 2)
            return float(Hc[j:j + 2, i:i + 2].min()) - 2
        m.flood(wet, water, floor=BASE)
    else:
        m.flood(terrain.height, water, floor=BASE)
    props = lm.Props(seed=7)
    # a stone (on a slope) or a bush over each corner where three grounds
    # meet, which a column can't blend: where a path climbs a bank of scree
    # out of the grass
    for n, (x, y, steep) in enumerate(ground_corners):
        names = ROCKS if steep else BUSHES
        props.place(names[n % len(names)], x, y, terrain.height(x, y) - 2,
                    scale=(26 + 4 * (n % 4)) if steep else (45 + 6 * (n % 4)), room=28)
    lctx = {"out": out, "root": root, "name": name, "map": m, "props": props, "material": material,
            "glows": set(), "doors": [], "floors": [], "fog": [], "surfaces": [], "count": 0,
            "lights": 0, "built": 0, "ext": (EXT_FRONT, EXT_BACK)}
    zones = []
    for lvl in levels:
        lctx["base"] = lvl["base"]
        got = ts.build_level(lvl["lv"], lctx, lvl["frame"], 0)
        for bx, b, which in lvl["lv"].buildings:
            bbase = got["ground"](bx)
            b = tiled_building.Building(b.path, base=bbase)
            zones.append(ts.build_building(lvl["lv"], lctx, lvl["frame"], 0, bx, b, which, bbase))
        ts.finish_lamps(lctx)
    homes = []      # each building's ways and the place inside it
    for b, which, frame, base, box, oid in houses:
        zones.append(ts.place_building(lctx, frame, 0, 0, b, which, base))
        homes.append(lctx["ways"][-1])

    # special materials (the layer special, tiles of specials.tsx), each
    # tile over its cell of the terrain: kinds of water (a river, a swamp)
    # and lava in place of the water there; what kills, from the bottom up
    # a little over the ground or the water; invisible walls, up high
    esp = src.layer("special") or src.layer("special")
    if isinstance(esp, tiled.TileLayer):
        for jj in range(src.height):
            j = src.height - 1 - jj
            for i in range(src.width):
                t = esp.tile(i, j)
                if t is None:
                    continue
                ename = norm(str(prop(t.properties, "special", None) or t.kind or ""))
                try:
                    mat = lm.special_material(ename)
                except lm.MapError as e:
                    raise Problem("special (%d, %d): %s" % (i, j, e))
                x0, y0 = i * T, jj * T
                top = max(height(x0 + T / 2.0, y0 + T / 2.0), water)
                vol = mat & lm.MATF_VOLUME
                if vol in (lm.MAT_WATER, lm.MAT_LAVA):
                    m.set_material((x0, y0, BASE), (x0 + T, y0 + T, water), mat)
                elif mat == lm.MAT_CLIP:
                    m.set_material((x0, y0, BASE), (x0 + T, y0 + T, top + 256), mat)
                else:
                    m.set_material((x0, y0, BASE), (x0 + T, y0 + T, top + 8), mat)

    # --- objects -----------------------------------------------------------------
    start = None
    forests = []
    yards = []
    places = []     # (name, (x, y, z), radius): the locations
    fogs = []
    ol = src.layer("objects") or src.layer("objects")
    actors = tiled_actors.Actors(m, prop, Problem)
    for o in (ol.objects if isinstance(ol, tiled.ObjectLayer) else []):
        kind = norm(o.kind or o.name)
        if kind == "platform" and o.shape in ("polyline", "polygon"):
            # along its way, height over the ground under each point
            up = float(prop(o.properties, "height", 0))
            actors.route(o, [world(*p) + (terrain.height(*world(*p)) + up,) for p in o.points()])
        elif tiled_actors.is_actor(kind):
            x, y = world(*o.points()[0])
            actors.place(o, kind, (x, y, terrain.height(x, y) + (6 if kind == "item" else 0)))
        elif kind == "building":
            pass        # above, with the squares and the paths
        elif kind in ("yard", "area", "chase"):
            # an open place off the paths, walked freely: an area, the chase
            # camera from above; a path goes into it, or a square is by it.
            # chase: open ground seen from near and low behind the player
            # (round a castle's walls, a lake to swim in)
            if o.shape not in ("rectangle", "polygon"):
                raise Problem("the yard at %s is a rectangle" % where(*o.points()[0]))
            corners = [world(*p) for p in o.points()]
            xs, ys = [c[0] for c in corners], [c[1] for c in corners]
            hs = [terrain.height(x, y) for x in (min(xs), max(xs), sum(xs) / len(xs)) for y in (min(ys), max(ys), sum(ys) / len(ys))]
            yards.append(((min(xs), min(ys), min(hs) - 32), (max(xs), max(ys), max(hs) + 256),
                          "chase" if kind == "chase" else "area"))
        elif kind == "start":
            start = world(*o.points()[0])
        elif kind == "location":
            # a place the characters go to, by its name (world.place in Lua)
            if not str(o.name or "").strip():
                raise Problem("the location at %s needs a name" % where(o.x, o.y))
            x, y = world(*o.points()[0])
            places.append((str(o.name).strip(), (x, y, terrain.height(x, y)),
                           float(prop(o.properties, "radius", 24))))
        elif kind == "tree":
            x, y = world(*o.points()[0])
            if any(lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1] for lo, hi in views):
                out("aviso: the tree at %s stands in front of a level, where the camera is: it will rise over it"
                    % where(o.x, o.y))
            if any(lo[0] - 16 <= x <= hi[0] + 16 and lo[1] - 16 <= y <= hi[1] + 16 for lo, hi, st in zones):
                out("aviso: the tree at %s stands on a building: left out" % where(o.x, o.y))
                continue
            props.place(prop(o.properties, "model", "") or TREES[len(props.placed) % len(TREES)],
                        x, y, terrain.height(x, y) - 1, scale=prop(o.properties, "scale", 100), room=24)
        elif kind == "particles":
            # smoke over a chimney, a fountain, snow or leaves falling over
            # an area: on the ground under the point
            from tiled_side import particle_colour
            x, y = world(*o.points()[0])
            lm.add_particles(m, norm(str(prop(o.properties, "kind", "smoke") or "smoke")), x, y, terrain.height(x, y),
                             float(prop(o.properties, "scale", 100)) / 100.0, prop(o.properties, "radius", None),
                             particle_colour(prop(o.properties, "colour", None)), prop(o.properties, "height", None))
        elif kind == "fog":
            # a bank of fog over the ground under the point (a valley, a swamp)
            from tiled_side import particle_colour
            x, y = world(*o.points()[0])
            h = float(prop(o.properties, "tall", 32))
            fogs.append(lm.fog_volume(x, y, max(terrain.height(x, y), water) + h * 0.3, prop(o.properties, "radius", 128), h,
                                      float(prop(o.properties, "density", 2)),
                                      particle_colour(prop(o.properties, "colour", None))))
        elif kind == "forest":
            if o.shape not in ("rectangle", "polygon"):
                out("aviso: a forest at %s is not a rectangle or polygon" % where(o.x, o.y))
                continue
            forests.append([world(*p) for p in o.points()])
        else:
            out("aviso: an object of unknown class %r at %s: left out" % (o.kind or o.name, where(o.x, o.y)))

    if start is None:
        if squares:
            x, y, r = squares[0][:3]
            start = (x + r / 2, y)
        else:
            start = edges[0][2][0]
    # on the ground, or on a level's floor there
    sz = max([terrain.height(*start)] + [z for x, y, z in lctx["floors"]
                                         if abs(x - start[0]) <= 24 and abs(y - start[1]) <= 48])
    m.add_entity("playerstart", (start[0], start[1], sz + 4), [0])
    ways, places = walkways(squares, edges, terrain, water, zones, homes, housenames, places, out)
    locations = []
    for tag, (pname, (x, y, z), r) in enumerate(places, 1):
        m.add_entity("location", (x, y, z + 4), [tag, int(r)])
        locations.append("%s=%d" % (pname, tag))
    m.optimize()

    boxes = [l["box"] for l in levels] + [(lo[:2], hi[:2]) for lo, hi, st in zones]

    def clear(x, y, z, slope):
        return (z > water + 8 and slope < 30 and not terrain.near_path(x, y, extra=width / 2 + 12)
                and not insquare(x, y, 16)
                and not any(lo[0] - 16 <= x <= hi[0] + 16 and lo[1] - 16 <= y <= hi[1] + 16 for lo, hi in boxes))

    def open_view(x, y):
        return not any(lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1] for lo, hi in views)

    def near_way(x, y, extra):
        return terrain.near_path(x, y, extra=extra) or insquare(x, y, extra)

    def cold(x, y):
        return ground(x, y) in ("snow", "rock", "scree", "wet_rock")

    for poly in forests:
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        area = (min(xs), min(ys), max(xs), max(ys))
        here = lambda x, y, z, slope, poly=poly: inside(poly, x, y) and clear(x, y, z, slope) and open_view(x, y)
        # by the paths, trees one can be near; further in, the bigger ones
        props.scatter(terrain.height, TREES, spacing=36, chance=0.8, room=24, scale=(70, 120), area=area,
                      where=lambda x, y, z, slope, here=here: here(x, y, z, slope) and not cold(x, y))
        props.scatter(terrain.height, PINES, spacing=36, chance=0.8, room=24, scale=(70, 120), area=area,
                      where=lambda x, y, z, slope, here=here: here(x, y, z, slope) and cold(x, y))
        props.scatter(terrain.height, FAR_TREES, spacing=48, chance=0.6, room=30, scale=(80, 120), area=area,
                      where=lambda x, y, z, slope, here=here: here(x, y, z, slope) and not near_way(x, y, 200))
        props.scatter(terrain.height, BUSHES, spacing=40, chance=0.4, room=10, scale=(70, 130), area=area, where=here)
        props.scatter(terrain.height, UNDERGROWTH, spacing=32, chance=0.3, room=8, scale=(60, 110), area=area,
                      where=here)

    # the wild, all over the rest (wild: how much, 0 to 1, 0.5): groves and
    # meadows between them, the trees never close to the paths (where the
    # camera is); bushes at the groves' edges, rocks (more on slopes and
    # rocky ground), flowers in the meadows by the ways
    wild = max(0.0, min(1.0, float(prop(src.properties, "wild", 0.5))))
    if wild > 0:
        everywhere = (0, 0, W, H)
        groves = waves(name + " groves", 640)
        dice = random.Random(name)

        def grove(x, y, power):
            g = max(0.0, min(1.0, 0.4 + 1.0 * groves(x, y)))
            return dice.random() < g ** power

        def wilds(x, y, z, slope, away):
            return clear(x, y, z, slope) and open_view(x, y) and not near_way(x, y, away)

        props.scatter(terrain.height, TREES, spacing=64, chance=min(1.0, 2 * wild), room=36, scale=(70, 120), area=everywhere,
                      where=lambda x, y, z, slope: wilds(x, y, z, slope, 96) and not cold(x, y) and grove(x, y, 1.5))
        props.scatter(terrain.height, PINES, spacing=64, chance=min(1.0, 2 * wild), room=36, scale=(70, 120), area=everywhere,
                      where=lambda x, y, z, slope: wilds(x, y, z, slope, 96) and cold(x, y) and grove(x, y, 1.5))
        props.scatter(terrain.height, FAR_TREES, spacing=96, chance=min(1.0, 2 * wild), room=48, scale=(80, 120), area=everywhere,
                      where=lambda x, y, z, slope: wilds(x, y, z, slope, 240) and grove(x, y, 1.5))
        props.scatter(terrain.height, BUSHES, spacing=48, chance=min(1.0, 1.2 * wild), room=12, scale=(60, 120), area=everywhere,
                      where=lambda x, y, z, slope: wilds(x, y, z, slope, 40) and grove(x, y, 1))
        props.scatter(terrain.height, ROCKS, spacing=96, chance=0.6 * wild, room=24, scale=(40, 110), area=everywhere,
                      where=lambda x, y, z, slope: (slope > 18 or cold(x, y)) and z > water + 2
                      and not near_way(x, y, 24) and open_view(x, y)
                      and not any(lo[0] - 16 <= x <= hi[0] + 16 and lo[1] - 16 <= y <= hi[1] + 16 for lo, hi in boxes))
        props.scatter(terrain.height, ROCKS, spacing=160, chance=0.2 * wild, room=24, scale=(25, 70), area=everywhere,
                      where=lambda x, y, z, slope: wilds(x, y, z, slope, 24))
        props.scatter(terrain.height, FLOWERS, spacing=36, chance=0.6 * wild, room=8, scale=(60, 110), area=everywhere,
                      where=lambda x, y, z, slope: clear(x, y, z, slope) and not cold(x, y)
                      and near_way(x, y, 160) and not near_way(x, y, 12) and not grove(x, y, 1))
    # grass where it is seen: by the paths and the squares
    props.scatter(terrain.height, GRASS, spacing=24, chance=0.4, room=6, scale=(70, 130), area=(0, 0, W, H),
                  where=lambda x, y, z, slope: clear(x, y, z, slope) and (terrain.near_path(x, y, extra=160)
                                                                       or insquare(x, y, 160)))
    m.add_models(models)
    m.add_props(props, first=len(models))
    m.vars.update({"atmo": 1, "skylight": 0x505868, "sunlight": 0xE0D0A0,
                   "sunlightpitch": 40.0, "sunlightyaw": 300.0})

    mapdir = os.path.join(root, "games", "elseways", "maps")
    os.makedirs(mapdir, exist_ok=True)
    # the map and its -art.cfg swapped in at once, each as a whole
    m.save(os.path.join(mapdir, name + ".ogz.new"))

    art = sideart.replace("mapmodelreset\n", "mapmodelreset\n" + lm.mapmodel_cfg(models)
                          + props.mapmodel_cfg(first=len(models)), 1)
    art += pal.cfg()
    if lctx["glows"]:
        art += "\n// lit windows and lamps: their glow, at night (mapscripts/pathlevel.lua)\nmapglows = \"%s\"\n" \
            % " ".join(sorted(lctx["glows"]))
    graph = ["movepathclear"]
    for i, (x, y, r, cut, label, level) in enumerate(squares):
        graph.append("movenode %d %.1f %.1f %d %s %d" % (i + 1, x, y, r, cut or '""', level))
    for (a, b, curve, w, cut, lvl), pview in zip(edges, edgeviews):
        # along a level, the camera in front of it, to the left as it goes
        graph.append('moveedge %d %d "%s" %d %s %d "%s"' % (a + 1 if a >= 0 else -1, b + 1 if b >= 0 else -1,
                                                             " ".join("%.1f %.1f" % p for p in curve), w, cut or '""',
                                                             1 if lvl else 0, pview))
    # the buildings, off the paths: walked freely, by storeys
    for lo, hi, storey in zones:
        graph.append("movezone %d %d %d %d %d %d %d" % (lo[0], lo[1], lo[2], hi[0], hi[1], hi[2], storey))
    # the yards: open places off the paths, and those in its buildings (a
    # castle's courtyard), seen as areas (the chase camera, nothing cut)
    for y in yards + lctx.get("yards", []):
        lo, hi, view = y if len(y) == 3 else (y[0], y[1], "area")
        graph.append('movezone %d %d %d %d %d %d 0 0 0 "%s"' % (lo[0], lo[1], lo[2], hi[0], hi[1], hi[2], view))
    art += "\n// made by tools/tiled_world.py from %s\n" % os.path.basename(path)
    art += "// the squares and the paths between them (mapscripts/pathlevel.lua)\n"
    art += "mapgraph = [\n\t" + "\n\t".join(graph) + "\n]\n"
    art += "mappathwidth = %d\n" % width
    # the floors: the ground along the paths and on the squares, or the
    # water over it
    floors = []
    for a, b, curve, w, cut, lvl in edges:
        if lvl:
            # the ends, to the level; the level's own floors along it
            for seg in ([curve[0], curve[1]], [curve[2], curve[3]]):
                n = max(1, int(math.hypot(seg[1][0] - seg[0][0], seg[1][1] - seg[0][1]) // 16))
                for k in range(n + 1):
                    x = seg[0][0] + (seg[1][0] - seg[0][0]) * k / n
                    y = seg[0][1] + (seg[1][1] - seg[0][1]) * k / n
                    floors.append((x, y, max(terrain.height(x, y), water)))
            continue
        for k, (x, y) in enumerate(curve):
            if k % 2 == 0 or k == len(curve) - 1:
                floors.append((x, y, max(terrain.height(x, y), water)))
    floors += lctx["floors"]
    for x, y, r, cut, label, level in squares:
        for dx in range(-int(r), int(r) + 1, 32):
            for dy in range(-int(r), int(r) + 1, 32):
                floors.append((x + dx, y + dy, max(terrain.height(x + dx, y + dy), water)))
    art += lm.floor_cfg(floors)
    # fog on the ground, by the water, if the map's property fog says so
    from tiled_side import low_fog
    art += lm.fog_cfg(fogs + lctx["fog"], low_fog(src.properties, water))
    art += lm.surface_cfg(lctx["surfaces"])
    art += "// doors to other levels: x1 y1 x2 y2 level arrival (mapscripts/pathlevel.lua)\n"
    art += 'mapdoors = "%s"\n' % "; ".join(lctx["doors"])
    # the places the characters go to, by name (world.place in Lua)
    art += "// the locations: name=tag; ... (config/rpg/actors.lua, world.place)\n"
    art += 'maplocations = "%s"\n' % ";".join(locations)
    # the hour the day starts at (day and night: mapscripts/pathlevel.lua)
    if prop(src.properties, "hour") is not None:
        art += "maphour = %s\n" % float(prop(src.properties, "hour"))
    ways.write(os.path.join(mapdir, name + ".wpt"))
    with open(os.path.join(mapdir, name + "-art.cfg.new"), "w") as f:
        f.write(art)
    os.replace(os.path.join(mapdir, name + "-art.cfg.new"), os.path.join(mapdir, name + "-art.cfg"))
    os.replace(os.path.join(mapdir, name + ".ogz.new"), os.path.join(mapdir, name + ".ogz"))
    # now that nothing uses them, the grounds made before (none with a
    # ground of cubes)
    for old in (os.listdir(gendir) if os.path.isdir(gendir) else []):
        p = os.path.join(gendir, old)
        if old == build:
            continue
        if os.path.isdir(p) and (old.startswith("b") and old[1:].isdigit() or old.startswith("tile_")):
            shutil.rmtree(p, ignore_errors=True)
        elif old == "flat_n.png":
            os.remove(p)

    register(root, name, out)
    out("wrote %s: %d squares, %d paths, %d buildings, %d actors, %d trees and plants, %d waypoints, %d locations" % (
        os.path.join(mapdir, name + ".ogz"), len(squares), len(edges), len(houses),
        actors.count + lctx.get("actors", 0), len(props.placed), len(ways.nodes), len(locations)))
    return name


def walkways(squares, edges, terrain, water, zones, homes, housenames, places, out=print):
    """Where the characters walk (tools/tiled_ways.py): a waypoint every 32
    units across each square, every 24 along each path (not along a level:
    its street is the player's to cross), and the ways of the buildings,
    their doors linked to the nearest of those outside. Not under the water
    nor in a building's box. And the places they go to: each square (its
    name), each building (its name: inside it; NAME door: out of its door),
    then the map's locations. Returns the ways and the places, (name, (x, y,
    z), radius) each."""
    import tiled_ways
    w = tiled_ways.Ways()

    def ok(x, y):
        z = terrain.height(x, y)
        if z < water + 2:
            return None
        if any(lo[0] - 2 <= x <= hi[0] + 2 and lo[1] - 2 <= y <= hi[1] + 2 for lo, hi, st in zones):
            return None
        return z

    outside = []
    insq = []
    for sx, sy, r, cut, label, level in squares:
        grid = {}
        n = int((r - 8) // 32)
        for a in range(-n, n + 1):
            for b in range(-n, n + 1):
                x, y = sx + a * 32, sy + b * 32
                if math.hypot(x - sx, y - sy) > r - 8:
                    continue
                z = ok(x, y)
                if z is not None:
                    grid[(a, b)] = w.add((x, y, z))
        for (a, b), i in grid.items():
            for da, db in ((1, 0), (0, 1), (1, 1), (1, -1)):
                j = grid.get((a + da, b + db))
                if j is not None and abs(w.nodes[i][2] - w.nodes[j][2]) <= 16:
                    w.link(i, j)
        insq.append(list(grid.values()))
        outside += grid.values()
    squarenodes = [i for g in insq for i in g]

    def insquare(x, y):
        return any(math.hypot(x - sx, y - sy) <= r - 8 for sx, sy, r, _, _, _ in squares)

    for a, b, curve, width, cut, lvl in edges:
        segs = [[curve[0], curve[1]], [curve[2], curve[3]]] if lvl else [curve]
        for seg in segs:
            pts = []
            for (ax, ay), (bx, by) in zip(seg, seg[1:]):
                d = math.hypot(bx - ax, by - ay)
                n = max(1, int(math.ceil(d / 24.0)))
                for k in range(n):
                    pts.append((ax + (bx - ax) * k / n, ay + (by - ay) * k / n))
            pts.append(seg[-1])
            prev = None
            for x, y in pts:
                z = None if insquare(x, y) else ok(x, y)
                if z is None:
                    if prev is not None:
                        # into a square: to the nearest of its waypoints
                        for j in w.near(w.nodes[prev], squarenodes, 48, 24, 2):
                            w.link(prev, j)
                    prev = None
                    continue
                i = w.add((x, y, z))
                outside.append(i)
                if prev is not None:
                    w.link(prev, i)
                else:
                    for j in w.near((x, y, z), squarenodes, 48, 24, 2):
                        w.link(i, j)
                prev = i

    for (hw, spot), hname, (lo, hi, st) in zip(homes, housenames, zones[-len(homes):] if homes else []):
        got = w.extend(hw)
        linked = False
        for e in hw.exits:
            p = w.nodes[got[e]]
            for j in w.near(p, outside, 48, 24, 2) or w.near(p, outside, 96, 32, 1):
                w.link(got[e], j)
                linked = True
        if not linked:
            out("aviso: the building %s: no square or path by its door for its characters to come and go" % hname)
        if spot:
            places.insert(0, (hname, spot, 16))
        if hw.exits:
            places.insert(0, (hname + " door", w.nodes[got[hw.exits[len(hw.exits) // 2]]], 16))
    for sx, sy, r, cut, label, level in reversed(squares):
        if label.startswith("doorstep "):
            continue
        places.insert(0, (label, (sx, sy, terrain.height(sx, sy)), max(16, r * 0.5)))
    seen = set()
    for pname, p, r in places:
        if pname in seen:
            out("aviso: two places called %s: the first is the one" % pname)
        seen.add(pname)
    return w, places


def register(root, name, out=print):
    """Add the map to games/elseways/game.lua, if it isn't there: the game
    runs the path level's script on it (without it, nothing sets the paths'
    movement up: the player only goes left and right). ROOT's, or, made in
    the game's home (~/.ews, which has none), the repository's, which the
    game reads then."""
    path = os.path.join(root, "games", "elseways", "game.lua")
    if not os.path.exists(path):
        path = os.path.normpath(os.path.join(HERE, "..", "games", "elseways", "game.lua"))
    if not os.path.exists(path):
        out("aviso: no games/elseways/game.lua: add %s = \"pathlevel\" to its maps" % name)
        return
    text = open(path).read()
    key = name if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name) else '["%s"]' % name
    if re.search(r"^\s*%s\s*=" % re.escape(key), text, re.M):
        return
    m = re.search(r"maps\s*=\s*\{", text)
    if not m:
        out("aviso: %s has no maps = { }: add %s = \"pathlevel\" to it" % (path, key))
        return
    # the end of the maps table: the brace that closes the one opened
    depth, i = 1, m.end()
    while i < len(text) and depth:
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
    close = i - 1
    line_start = text.rfind("\n", 0, close) + 1
    indent = re.match(r"\s*", text[line_start:]).group(0)
    text = text[:line_start] + indent + "\t%s = \"pathlevel\",\n" % key + text[line_start:]
    open(path, "w").write(text)
    out("added %s to %s" % (name, path))


def run(build, argv, doc):
    """The command line of an importer: build(path, root, name) once, or
    again whenever the map (or a tileset by it) is saved, with --watch."""
    args = [a for a in argv[1:] if not a.startswith("--")]
    if not args:
        print(doc)
        return 1
    path = args[0]
    root = args[1] if len(args) > 1 else "."
    name = args[2] if len(args) > 2 else None
    if "--watch" not in argv:
        try:
            build(path, root, name)
        except (Problem, tiled.TiledError) as e:
            print("error: %s" % e)
            return 1
        return 0
    # make it again whenever the map (or its tileset) is saved
    print("watching %s (Ctrl+C to stop)" % path)
    last = None
    while True:
        try:
            src = os.path.dirname(os.path.abspath(path))
            stamp = max(os.path.getmtime(os.path.join(src, f)) for f in os.listdir(src)
                        if f.lower().endswith((".tmx", ".tsx", ".tmj", ".tsj", ".json")))
            if stamp != last:
                last = stamp
                time.sleep(0.3)  # let Tiled finish writing
                try:
                    build(path, root, name)
                    print("ready: F8 in the game loads it again")
                except (Problem, tiled.TiledError, OSError, ValueError) as e:
                    print("error: %s" % e)
            time.sleep(0.5)
        except KeyboardInterrupt:
            return 0


def main(argv):
    global GROUND_CUBES
    for a in argv:
        if a.startswith("--cubes="):
            GROUND_CUBES = int(a.split("=", 1)[1])
    return run(build, [a for a in argv if not a.startswith("--cubes=")], __doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
