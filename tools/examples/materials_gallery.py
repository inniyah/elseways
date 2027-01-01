#!/usr/bin/env python3
"""A street at dusk with a column of each named material (config/materials/),
to see them all: walk along it in the game. Glowing ones have a light
by them; the see-through ones get the alpha material; an envmap entity gives
the shiny ones something to reflect; a pool shows wet rock by water.

    python3 tools/examples/materials_gallery.py ROOT [mapname]

writes games/elseways/maps/<mapname>.ogz and -art.cfg under ROOT, and
prints which material is where. Then: /map <mapname> (materials by default).
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import ewsmap as lm
import materials

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
NAME = sys.argv[2] if len(sys.argv) > 2 else "materials"
GROUND = 128
Y = 384
WIDTH = 64
BACK, FRONT = Y - WIDTH // 2, Y + WIDTH // 2
STEP = 72                    # from one column to the next

with open(os.path.join(HERE, "..", "..", "games", "elseways", "maps", "side-art.cfg")) as f:
    art = f.read()
pal = materials.Palette(art)
names = list(materials.names())
# the map as big as the street needs, the columns and the pool after them
SIZE = 2048
while 96 + STEP * len(names) + 32 + 192 + 96 > SIZE:
    SIZE *= 2

m = lm.Map.new(SIZE)
m.fill((0, 0, 0), (SIZE, SIZE, GROUND - 16), tex=pal("rock"))
m.fill((0, 0, GROUND - 16), (SIZE, SIZE, GROUND), tex=(pal("rock"), pal("cobbles")))
# a wall all along behind the columns
m.fill((0, BACK - 64, GROUND), (SIZE, BACK - 48, GROUND + 112), tex=pal("wall"))

legend = []
x = 96
for name in names:
    # a column, 48 wide, 80 high, at the back of the street; its top a slab
    # of the same, and a step in front of it
    tex = pal(name)
    lo, hi = (x, BACK - 48, GROUND), (x + 48, BACK, GROUND + 80)
    m.fill(lo, hi, tex=tex)
    if materials.info(name)["alpha"]:
        m.set_material(lo, hi, lm.MAT_ALPHA)
    m.fill((x + 8, BACK, GROUND), (x + 40, BACK + 8, GROUND + 8), tex=tex)
    if materials.info(name)["glow"]:
        m.add_entity("light", (x + 24, BACK + 24, GROUND + 56), [96, 255, 200, 140])
    legend.append((x, name))
    x += STEP

# wet rock by a pool, after the columns
px = x + 32
m.fill((px, BACK - 48, GROUND - 16), (px + 192, FRONT + 64, GROUND), tex=pal("wet_rock"))
m.carve((px + 32, BACK, GROUND - 12), (px + 160, FRONT + 32, GROUND))
m.set_material((px + 32, BACK, GROUND - 12), (px + 160, FRONT + 32, GROUND - 2), lm.MAT_WATER)
m.fill((px, BACK - 48, GROUND), (px + 192, BACK - 8, GROUND + 48), tex=pal("wet_rock"))

# something for the shiny ones to reflect, every few columns
for ex in range(160, x, 384):
    m.add_entity("envmap", (ex, Y, GROUND + 48), [256])
m.add_entity("playerstart", (48, Y, GROUND + 4), [270])
m.optimize()
# dusk: a low, orange sun, a darker sky, so that what glows shows
m.vars.update({"atmo": 1, "skylight": 0x303848, "sunlight": 0xC08050, "sunlightpitch": 12.0,
               "sunlightyaw": 300.0, "fog": 3000, "fogcolour": 0x504858})

mapdir = os.path.join(ROOT, "games", "elseways", "maps")
os.makedirs(mapdir, exist_ok=True)
m.save(os.path.join(mapdir, NAME + ".ogz"))
art += pal.cfg()
art += "\n// the path to move along (mapscripts/pathlevel.lua)\n"
art += 'mappath = "48 %d %d %d"\n' % (Y, min(SIZE - 48, px + 240), Y)
art += "mappathwidth = %d\n" % WIDTH
with open(os.path.join(mapdir, NAME + "-art.cfg"), "w") as f:
    f.write(art)
for lx, name in legend:
    print("%5d  %-18s %s" % (lx, name, materials.names()[name]))
print("wrote %s" % os.path.join(mapdir, NAME + ".ogz"))
