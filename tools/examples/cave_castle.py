#!/usr/bin/env python3
"""A path through a cave and a castle, seen from the side with the view cut
open (camcut): whatever stands between the camera and the path is not drawn,
and what the cut goes through shows dark, in section. Inside, platforms at
different heights: rock ledges in the cave, steps up to an upper floor in
the castle.

    python3 tools/examples/cave_castle.py ROOT [mapname]

writes, under ROOT (the repository, or your home folder for the engine):
  media/models/generated/<mapname>/tile_X_Y/   the ground around
  games/platformer/maps/<mapname>.ogz          the map
  games/platformer/maps/<mapname>-art.cfg      textures, models and the path (mappath)

then, in the platformer game: /map <mapname> (cavecastle by default).
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import lamiaemap as lm
import materials

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
NAME = sys.argv[2] if len(sys.argv) > 2 else "cavecastle"
BASE, WATER, GROUND = 96, 112, 128
WIDTH = 32
Y = 384                    # the path runs along y = 384, west to east: the camera,
                           # 520 in front (+y), stays inside the world

with open(os.path.join(HERE, "..", "..", "games", "platformer", "maps", "side-art.cfg")) as f:
    BASE_ART = f.read()
# named materials (config/materials.cfg): the cave of wet rock that shines
# and reflects, the castle of stone blocks, flagstones, wood and iron
pal = materials.Palette(BASE_ART)
STONE = pal("piedra")               # under everything, and the castle's steps
ROCK = pal("roca")                  # the hill, dry outside
CAVE = pal("roca_mojada")           # and wet inside
WALL = pal("muro")
FLAGS = pal("baldosa")
PLANKS = pal("madera_barnizada")
BEAMS = pal("madera_vieja")
IRON = pal("metal")
STEEL = pal("metal_pulido")
WINDOW = pal("ventana_luz")


def height(x, y):
    # gentle ground, level along the path
    return GROUND + 10 * math.sin(x / 70.0) * math.cos(y / 90.0) + 6 * math.sin((x + y) / 45.0)


terrain = lm.TerrainMesh(height, area=(0, 0, 1024, 1024), tile=256, grid=8)
# the ground along the path a little below the floors of the cave and the
# castle, so that the two don't fight over which shows
terrain.flatten((32, Y - 80), (992, Y + 80), GROUND - 2, margin=48)
terrain.path([(48, Y), (976, Y)], width=WIDTH + 8, grade=0)
terrain.material("textures/blindabuser/ba_dirtstones.png",
                 lambda x, y, z, slope: terrain.near_path(x, y),
                 normalmap="textures/blindabuser/ba_dirtstones_nm.png")
terrain.material("textures/blindabuser/ba_grass_new.png",
                 normalmap="textures/blindabuser/ba_grass_new_nm.png")
models = terrain.write(ROOT, "generated/" + NAME, bottom=BASE + 1)

m = lm.Map.new(1024)
m.fill((0, 0, 0), (1024, 1024, BASE), tex=STONE)
coins = []


def light(x, y, z, radius=96, colour=(255, 190, 120)):
    m.add_entity("light", (x, y, z), [radius] + list(colour))


# --- the cave: a hill of rock with a tunnel along the path -----------------
# rock from x 224 to 480, across the path from 96 behind it to 96 in front, 136 high
m.fill((224, Y - 96, GROUND - 32), (480, Y + 96, GROUND + 136), tex=ROCK)
# rounded off a little at the top corners, as a hill
for x0, x1 in ((224, 256), (448, 480)):
    m.carve((x0, Y - 96, GROUND + 104), (x1, Y + 96, GROUND + 136))
# the tunnel: wider and higher than the strip, its floor at ground level
m.carve((224, Y - 32, GROUND), (480, Y + 32, GROUND + 96))
# its back wall, floor and roof wet: a skin of wet rock round the tunnel
m.fill((224, Y - 40, GROUND - 8), (480, Y + 40, GROUND + 104), tex=CAVE)
m.carve((224, Y - 32, GROUND), (480, Y + 32, GROUND + 96))
# rock ledges at different heights, and a coin on each
for i, (x, top) in enumerate(((272, 32), (320, 56), (368, 80), (416, 48))):
    m.fill((x, Y - 16, GROUND + top - 8), (x + 24, Y + 16, GROUND + top), tex=CAVE)
    coins.append((x + 12, Y, GROUND + top + 6))
light(296, Y, GROUND + 88, 112, (160, 190, 255))
light(408, Y, GROUND + 88, 112, (160, 190, 255))
# a puddle on the cave's floor, and what the wet rock reflects
m.carve((320, Y - 24, GROUND - 4), (384, Y + 24, GROUND))
m.set_material((320, Y - 24, GROUND - 4), (384, Y + 24, GROUND - 1), lm.MAT_WATER)
m.add_entity("envmap", (352, Y, GROUND + 48), [192])

# --- the castle: walls, doors at both ends, steps up to an upper floor ----
CX0, CX1, CY0, CY1, TOP = 576, 816, Y - 80, Y + 80, GROUND + 160
m.fill((CX0, CY0, GROUND - 16), (CX1, CY1, TOP), tex=(WALL, STONE))
m.carve((CX0 + 16, CY0 + 16, GROUND), (CX1 - 16, CY1 - 16, TOP - 16))  # the hall
m.fill((CX0 + 16, CY0 + 16, GROUND - 8), (CX1 - 16, CY1 - 16, GROUND), tex=(STONE, FLAGS))
for x0 in (CX0, CX1 - 16):  # doors where the path goes in and out
    m.carve((x0, Y - 24, GROUND), (x0 + 16, Y + 24, GROUND + 48))
    # an iron lintel over each
    m.fill((x0, Y - 24, GROUND + 48), (x0 + 16, Y + 24, GROUND + 56), tex=IRON)
# lit windows high in the back wall, and torches on it, whose light flickers
for x in (592, 784):
    m.fill((x, CY0, GROUND + 96), (x + 16, CY0 + 16, GROUND + 112), tex=WINDOW)
torches = lm.Props()
for x in (640, 760):
    lm.place_lamp(m, torches, "antorcha", x, CY0 + 16, GROUND + 104)
# battlements along the top
for x in range(CX0, CX1, 32):
    for y0 in (CY0, CY1 - 16):
        m.fill((x, y0, TOP), (x + 16, y0 + 16, TOP + 16), tex=WALL)
# steps up from the west, each 16 higher, then the upper floor, which ends
# in a drop on the east side
STEPS = [(608, 16), (632, 32), (656, 48), (680, 64)]
for x, top in STEPS:
    m.fill((x, Y - 16, GROUND + top - 8), (x + 16, Y + 16, GROUND + top), tex=(STONE, PLANKS))
    coins.append((x + 8, Y, GROUND + top + 6))
UPPER = GROUND + 80
m.fill((704, CY0 + 16, UPPER - 8), (768, CY1 - 16, UPPER), tex=(BEAMS, PLANKS))
coins += [(720, Y, UPPER + 6), (752, Y, UPPER + 6)]
# a higher ledge to reach with the double jump
m.fill((736, Y - 16, UPPER + 40), (760, Y + 16, UPPER + 48), tex=(STEEL, STEEL))
coins.append((748, Y, UPPER + 54))
m.add_entity("envmap", (696, Y, GROUND + 64), [192])

# coins along the open path
for x in list(range(96, 224, 32)) + list(range(512, 576, 24)) + list(range(848, 960, 32)):
    coins.append((x, Y + 10 * math.sin(x / 40.0), GROUND + 6))
for x, y, z in coins:
    m.add_entity("item", (x, y, z), [0, 1], name="coin")

m.flood(terrain.height, WATER, floor=BASE)
m.add_entity("playerstart", (64, Y, GROUND + 4), [270])
m.optimize()
m.add_models(models)
m.add_props(torches, first=len(models))
m.vars.update({"atmo": 1, "skylight": 0x505868, "sunlight": 0xE0D0A0,
               "sunlightpitch": 40.0, "sunlightyaw": 300.0})

mapdir = os.path.join(ROOT, "games", "platformer", "maps")
os.makedirs(mapdir, exist_ok=True)
m.save(os.path.join(mapdir, NAME + ".ogz"))
art = BASE_ART.replace("mapmodelreset\n", "mapmodelreset\n" + lm.mapmodel_cfg(models) + torches.mapmodel_cfg(len(models)), 1)
art += pal.cfg()
art += "\n// the path to move along (mapscripts/pathlevel.lua)\n"
art += 'mappath = "48 %d 976 %d"\n' % (Y, Y)
art += "mappathwidth = %d\n" % WIDTH
# the floor along it: the flattened ground outside, the cave's and the
# hall's floors in them (the pool, the steps and the upper floor aren't)
art += lm.floor_cfg([(x, Y, GROUND if 224 <= x < 480 or CX0 <= x < CX1 else GROUND - 2)
                     for x in range(48, 977, 16)])
# a mist in the cave, dark and blue, thickest over the pool
art += lm.fog_cfg([lm.fog_volume(352, Y, GROUND + 16, 120, 36, 1.2, 0x8090A0)])
with open(os.path.join(mapdir, NAME + "-art.cfg"), "w") as f:
    f.write(art)
print("wrote %d coins and %s" % (len(coins), os.path.join(mapdir, NAME + ".ogz")))
