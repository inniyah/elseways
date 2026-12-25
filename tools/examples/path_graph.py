#!/usr/bin/env python3
"""Paths that meet: a level of squares joined by winding paths over the
smooth hills of hills_mesh.py. On a path the player goes left and right
along it and a little across it, seen from the side, as in path_level.py;
in a square it walks freely and leaves by the path it chooses.

    python3 tools/examples/path_graph.py ROOT [mapname]

writes, under ROOT (the repository, or your home folder for the engine):
  media/models/generated/<mapname>/tile_X_Y/   the terrain
  games/platformer/maps/<mapname>.ogz          the map
  games/platformer/maps/<mapname>-art.cfg      textures, models and the paths (mapgraph)

then, in the platformer game: /map <mapname> (pathgraph by default). The map
script games/platformer/mapscripts/pathlevel.lua runs mapgraph, which gives
the squares (movenode) and the paths between them (moveedge).
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import lamiaemap as lm

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
NAME = sys.argv[2] if len(sys.argv) > 2 else "pathgraph"
BASE, WATER = 96, 144
WIDTH = 32         # how far the player can move across a path
RADIUS = 40        # of a square
SQUARES = 6
STONE, WOOD, PLANK = 4, 3, 6


def height(x, y):
    return (160 + 40 * math.sin(x / 95.0) * math.cos(y / 120.0)
            + 18 * math.sin((x + 2 * y) / 60.0))


def steepness(x, y, r=RADIUS):
    hs = [height(x + dx, y + dy) for dx in (-r, 0, r) for dy in (-r, 0, r)]
    return max(hs) - min(hs)


# the squares: the flattest places above the shore, apart from each other
spots = sorted((steepness(x, y), x, y) for x in range(96, 1024 - 96, 16) for y in range(96, 1024 - 96, 16)
               if min(height(x + dx, y + dy) for dx in (-RADIUS, RADIUS) for dy in (-RADIUS, RADIUS)) > WATER + 10)
squares = []
for _, x, y in spots:
    if len(squares) == SQUARES:
        break
    if all(math.hypot(x - sx, y - sy) > 220 for sx, sy in squares):
        squares.append((x, y))

terrain = lm.TerrainMesh(height, area=(0, 0, 1024, 1024), tile=256, grid=8)
for x, y in squares:
    terrain.flatten((x - RADIUS, y - RADIUS), (x + RADIUS, y + RADIUS), height(x, y), margin=32)


def way(i, j):
    """A path from square i to square j, around the water and the other squares."""
    def blocked(x, y, z):
        return z < WATER + 6 or any(math.hypot(x - sx, y - sy) < RADIUS + 24
                                    for k, (sx, sy) in enumerate(squares) if k not in (i, j))
    return terrain.route(squares[i], squares[j], avoid=blocked, maxslope=24)


def length(points):
    return sum(math.hypot(bx - ax, by - ay) for (ax, ay), (bx, by) in zip(points, points[1:]))


# every pair that a path joins, shortest first; a tree of the shortest that
# reaches every square, and a couple more so that there is a choice of ways
pairs = []
for i in range(len(squares)):
    for j in range(i + 1, len(squares)):
        if math.hypot(squares[i][0] - squares[j][0], squares[i][1] - squares[j][1]) < 520:
            w = way(i, j)
            if w:
                pairs.append((length(w), i, j, w))
pairs.sort()
group = list(range(len(squares)))


def top(i):
    while group[i] != i:
        i = group[i]
    return i


edges, extra = [], []
for l, i, j, w in pairs:
    if top(i) != top(j):
        group[top(i)] = top(j)
        edges.append((i, j, w))
    else:
        extra.append((i, j, w))
edges += extra[:2]
# a square no gentle path reaches is left out
used = sorted({i for i, j, w in edges} | {j for i, j, w in edges})
dropped = [sq for k, sq in enumerate(squares) if k not in used]
squares = [squares[k] for k in used]
edges = [(used.index(i), used.index(j), w) for i, j, w in edges]
terrain.pads = [p for p in terrain.pads if ((p[0] + p[2]) / 2, (p[1] + p[3]) / 2) not in dropped]
for i, j, w in edges:
    terrain.path(w, width=WIDTH + 8, grade=24)

terrain.material("textures/pk02/pk02_sand01_C.png", lambda x, y, z, slope: z < WATER + 6,
                 normalmap="textures/pk02/pk02_sand01_N.png")
terrain.material("textures/blindabuser/ba_dirtstones.png",
                 lambda x, y, z, slope: terrain.near_path(x, y) or terrain.on_flat(x, y),
                 normalmap="textures/blindabuser/ba_dirtstones_nm.png")
terrain.material("textures/blindabuser/ba_rock_new.png", lambda x, y, z, slope: slope > 34,
                 normalmap="textures/blindabuser/ba_rock_new_nm.png")
terrain.material("textures/blindabuser/ba_grass_new.png",
                 normalmap="textures/blindabuser/ba_grass_new_nm.png")
models = terrain.write(ROOT, "generated/" + NAME, bottom=BASE + 1)  # solid, for the cut view

m = lm.Map.new(1024)
m.fill((0, 0, 0), (1024, 1024, BASE), tex=STONE)
m.flood(terrain.height, WATER, floor=BASE)  # only where the ground is low: not under the hills

# coins along each path, weaving across it, outside the squares; a stone
# pillar in the middle of each square with a coin on top
coins = []
for i, j, w in edges:
    total = length(w)
    s = RADIUS + 30
    while s < total - RADIUS - 30:
        acc, k = 0.0, 0
        while k < len(w) - 2 and acc + math.hypot(w[k + 1][0] - w[k][0], w[k + 1][1] - w[k][1]) < s:
            acc += math.hypot(w[k + 1][0] - w[k][0], w[k + 1][1] - w[k][1])
            k += 1
        (ax, ay), (bx, by) = w[k], w[k + 1]
        seg = math.hypot(bx - ax, by - ay) or 1.0
        t = (s - acc) / seg
        across = (WIDTH / 2 - 6) * math.sin(s / 60.0)
        x = ax + (bx - ax) * t - (by - ay) / seg * across
        y = ay + (by - ay) * t + (bx - ax) / seg * across
        coins.append((x, y, terrain.height(x, y) + 6))
        s += 48
for x, y in squares:
    px, py = int(x) // 8 * 8, int(y) // 8 * 8
    top_ = int(terrain.height(x, y)) // 8 * 8 + 24
    m.fill((px - 8, py - 8, top_ - 40), (px + 8, py + 8, top_), tex=(STONE, PLANK))
    coins.append((px, py, top_ + 6))
for x, y, z in coins:
    m.add_entity("item", (x, y, z), [0, 1], name="coin")

sx, sy = squares[0]
m.add_entity("playerstart", (sx + RADIUS / 2, sy, terrain.height(sx + RADIUS / 2, sy) + 4), [0])
m.optimize()

# trees well away from the paths, where the camera looks from either side
props = lm.Props(seed=5)


def clear(x, y, z, slope):
    return (z > WATER + 8 and slope < 30 and not terrain.near_path(x, y, extra=WIDTH / 2 + 12)
            and not terrain.on_flat(x, y, extra=16))


def far(x, y, z, slope):
    return clear(x, y, z, slope) and not terrain.near_path(x, y, extra=150)


props.scatter(terrain.height, ["vini/tree", "wind/trees/tree1", "wind/trees/green1", "vini/tree3"],
              spacing=36, chance=0.7, room=24, scale=(70, 120), where=far)
props.scatter(terrain.height, ["vini/bush", "wind/trees/shrub1"], spacing=40, chance=0.35, room=10,
              scale=(70, 130), where=clear)
props.scatter(terrain.height, ["wind/trees/grass1", "vini/grass"], spacing=24, chance=0.4, room=6,
              scale=(70, 130), where=clear)
m.add_models(models)
m.add_props(props, first=len(models))
m.vars.update({"atmo": 1, "skylight": 0x505868, "sunlight": 0xE0D0A0,
               "sunlightpitch": 40.0, "sunlightyaw": 300.0})

mapdir = os.path.join(ROOT, "games", "platformer", "maps")
os.makedirs(mapdir, exist_ok=True)
m.save(os.path.join(mapdir, NAME + ".ogz"))

with open(os.path.join(HERE, "..", "..", "games", "platformer", "maps", "side-art.cfg")) as f:
    art = f.read().replace("mapmodelreset\n", "mapmodelreset\n" + lm.mapmodel_cfg(models)
                           + props.mapmodel_cfg(first=len(models)), 1)
graph = ["movepathclear"]
graph += ["movenode %d %.1f %.1f %d" % (i + 1, x, y, RADIUS) for i, (x, y) in enumerate(squares)]
graph += ['moveedge %d %d "%s"' % (i + 1, j + 1, " ".join("%.1f %.1f" % p for p in w)) for i, j, w in edges]
art += "\n// the squares and the paths between them (mapscripts/pathlevel.lua)\n"
art += "mapgraph = [\n\t" + "\n\t".join(graph) + "\n]\n"
art += "mappathwidth = %d\n" % WIDTH
with open(os.path.join(mapdir, NAME + "-art.cfg"), "w") as f:
    f.write(art)
print("wrote %d squares, %d paths, %d coins and %s" % (
    len(squares), len(edges), len(coins), os.path.join(mapdir, NAME + ".ogz")))
for i, j, w in edges:
    print("  path %d-%d: %d units" % (i + 1, j + 1, length(w)))
