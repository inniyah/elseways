#!/usr/bin/env python3
"""A level along a path, seen from the side: the player goes left and right
along a path that winds over the smooth hills of hills_mesh.py, and up and
down a little across it, as in Klonoa or Golden Axe. Coins lie along it,
some to the sides and some on floating platforms, and steps at the end lead
up to a lookout.

    python3 tools/examples/path_level.py ROOT [mapname]

writes, under ROOT (the repository, or your home folder for the engine):
  media/models/generated/<mapname>/tile_X_Y/   the terrain
  games/platformer/maps/<mapname>.ogz          the map
  games/platformer/maps/<mapname>-art.cfg      textures, models and the path (mappath)

then, in the platformer game: /map <mapname> (pathrun by default). The map
script games/platformer/mapscripts/pathlevel.lua turns on the movement along
the path (moveprofile 3) for any map whose -art.cfg sets mappath.
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import harmosmap as lm

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
NAME = sys.argv[2] if len(sys.argv) > 2 else "pathrun"
BASE, WATER = 96, 144
WIDTH = 32                 # how far the player can move across the path
START, END = (200, 920), (430, 385)
STONE, WOOD, PLANK = 4, 3, 6


def height(x, y):
    return (160 + 40 * math.sin(x / 95.0) * math.cos(y / 120.0)
            + 18 * math.sin((x + 2 * y) / 60.0))


terrain = lm.TerrainMesh(height, area=(0, 0, 1024, 1024), tile=256, grid=8)
# the path: gentle enough to walk, and cut level into the hillsides a little
# wider than where the player can go
way = terrain.route(START, END, avoid=lambda x, y, z: z < WATER + 6, maxslope=24)
if not way:
    sys.exit("no way from %r to %r" % (START, END))
terrain.path(way, width=WIDTH + 8, grade=24)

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


# places along the path: how far along it, and how far across (+ to the left of the way)
lengths = [0.0]
for (ax, ay), (bx, by) in zip(way, way[1:]):
    lengths.append(lengths[-1] + math.hypot(bx - ax, by - ay))
TOTAL = lengths[-1]


def along(s, across=0.0):
    s = max(0.0, min(TOTAL, s))
    for i in range(len(way) - 1):
        if s <= lengths[i + 1] or i == len(way) - 2:
            seg = lengths[i + 1] - lengths[i] or 1.0
            t = (s - lengths[i]) / seg
            (ax, ay), (bx, by) = way[i], way[i + 1]
            dx, dy = (bx - ax) / seg, (by - ay) / seg
            return ax + (bx - ax) * t - dy * across, ay + (by - ay) * t + dx * across


m = lm.Map.new(1024)
m.fill((0, 0, 0), (1024, 1024, BASE), tex=STONE)
m.flood(terrain.height, WATER, floor=BASE)  # only where the ground is low: not under the hills

coins = []
# coins on the path, weaving from side to side so that the player moves across it
for s in range(60, int(TOTAL) - 140, 40):
    x, y = along(s, (WIDTH / 2 - 6) * math.sin(s / 70.0))
    coins.append((x, y, terrain.height(x, y) + 6))

# floating platforms every so often, a little off the middle, a coin on each
for k, s in enumerate(range(160, int(TOTAL) - 160, 150)):
    x, y = along(s, 8 if k % 2 else -8)
    x, y = int(x) // 8 * 8, int(y) // 8 * 8
    top = int(terrain.height(x, y) + 40 + 8 * (k % 3)) // 8 * 8  # high enough to walk under
    m.fill((x - 8, y - 8, top - 8), (x + 8, y + 8, top), tex=(WOOD, PLANK))
    coins.append((x, y, top + 6))

# steps up from the path to a lookout at its end, on the far side so that it
# doesn't stand between the camera and the player: each a little higher
# than the last, from the ground where the first one stands
lx, ly = along(TOTAL - 8, -20)
lx, ly = int(lx) // 8 * 8, int(ly) // 8 * 8
ground_end = int(terrain.height(lx, ly)) // 8 * 8
first = along(TOTAL - 104)
top = int(terrain.height(*first)) // 8 * 8 + 16
for i in range(4):
    sx, sy = along(TOTAL - 104 + i * 24, -4 * i)
    sx, sy = int(sx) // 8 * 8, int(sy) // 8 * 8
    m.fill((sx - 8, sy - 8, top - 8), (sx + 8, sy + 8, top), tex=(STONE, PLANK))
    coins.append((sx, sy, top + 6))
    top += 16
lookout = max(top, ground_end + 24)
m.fill((lx - 16, ly - 16, ground_end - 16), (lx + 16, ly + 16, lookout), tex=(STONE, PLANK))
coins.append((lx, ly, lookout + 6))

for x, y, z in coins:
    m.add_entity("item", (x, y, z), [0, 1], name="coin")
sx, sy = along(8)
m.add_entity("playerstart", (sx, sy, terrain.height(sx, sy) + 4), [0])
m.optimize()

# trees and the rest, away from the path and the lookout
props = lm.Props(seed=11)


def across(x, y):
    """How far (x, y) is from the path, + on the camera's side (left of the
    way), - on the far side."""
    best = (1e9, 0.0)
    for (ax, ay), (bx, by) in zip(way, way[1:]):
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy or 1.0
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / l2))
        px, py = ax + t * dx, ay + t * dy
        d = math.hypot(x - px, y - py)
        if d < best[0]:
            side = (-dy * (x - px) + dx * (y - py))
            best = (d, d if side >= 0 else -d)
    return best[1]


def clear(x, y, z, slope):
    return (z > WATER + 8 and slope < 30 and not terrain.near_path(x, y, extra=WIDTH / 2 + 12)
            and not terrain.on_flat(x, y, extra=16))


def behind(x, y, z, slope):
    """Clear, and not between the camera (150 units off the path, on its left)
    and the path: trees there would hide the player."""
    return clear(x, y, z, slope) and not (0 < across(x, y) < 190)


props.scatter(terrain.height, ["vini/tree", "wind/trees/tree1", "wind/trees/green1", "vini/tree3"],
              spacing=36, chance=0.7, room=24, scale=(70, 120), where=behind)
props.scatter(terrain.height, ["vini/bush", "wind/trees/shrub1"], spacing=40, chance=0.35, room=10,
              scale=(70, 130), where=behind)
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
art += "\n// the path to move along (mapscripts/pathlevel.lua)\n"
art += 'mappath = "%s"\n' % " ".join("%.1f %.1f" % p for p in way)
art += "mappathwidth = %d\n" % WIDTH
with open(os.path.join(mapdir, NAME + "-art.cfg"), "w") as f:
    f.write(art)
print("wrote a path of %d units, %d coins, %d plants and %s" % (
    TOTAL, len(coins), len(props.placed), os.path.join(mapdir, NAME + ".ogz")))
