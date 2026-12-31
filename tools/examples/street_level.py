#!/usr/bin/env python3
"""A wide street seen from the side, as in Double Dragon: the strip the player
can walk is wide (mappathwidth 128), so there is room in depth for things at
different heights in front and behind: a wooden dock whose steps climb towards
the back, a raised walkway behind crates, and a warehouse with a roof, where
the view is cut open (sidecut 1 cuts only indoors, under a roof).

    python3 tools/examples/street_level.py ROOT [mapname]

writes, under ROOT (the repository, or your home folder for the engine):
  games/elseways/maps/<mapname>.ogz            the map
  games/elseways/maps/<mapname>-art.cfg        textures and the path (mappath, mappathwidth)

then, in the game (newgame elseways): /map <mapname> (street by default).
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import harmosmap as lm
import materials

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
NAME = sys.argv[2] if len(sys.argv) > 2 else "street"
GROUND = 128
WIDTH = 128                # how far the player can move across the street, in depth
Y = 384                    # the street runs along y = 384, west to east: the camera,
                           # 520 in front (+y), stays inside the world
FRONT, BACK = Y + WIDTH // 2, Y - WIDTH // 2   # the camera is on the front side (+y)

with open(os.path.join(HERE, "..", "..", "games", "elseways", "maps", "side-art.cfg")) as f:
    BASE_ART = f.read()
# named materials (config/materials/)
pal = materials.Palette(BASE_ART)
STONE = pal("concrete")             # under the street, and what is built of it
COBBLES = pal("cobbles")
BRICK = pal("brick")
WOOD = pal("old_wood")          # crates, the sides of the dock
DECK = pal("wood")
IRON = pal("metal")
WINDOW = pal("lit_window")         # lit at night (maphour, below)
LAMP = pal("lamp")
NIGHT = 21                          # the hour the street starts at

m = lm.Map.new(1024)
m.fill((0, 0, 0), (1024, 1024, GROUND), tex=(STONE, COBBLES))


def light(x, y, z, radius=128, colour=(255, 200, 140)):
    m.add_entity("light", (x, y, z), [radius] + list(colour))


# a tall wall behind the whole street, just past where the player can go
m.fill((0, BACK - 48, GROUND), (1024, BACK - 8, GROUND + 160), tex=(BRICK, STONE))
# the houses behind it: their windows, lit at night, each with a small
# light (group 2) in front; above the dock and the walkway, higher up
WINDOWS = [(x, GROUND + 96) for x in range(32, 688, 64)] + [(x, GROUND + 48) for x in (352, 640)]
for x, z in WINDOWS:
    m.fill((x, BACK - 16, z), (x + 16, BACK - 8, z + 16), tex=WINDOW)
    m.add_entity("light", (x + 8, BACK + 8, z + 8), [64, 255, 200, 130, 0, 2])
# street lamps against the wall: an iron post and a lamp, lit at night
# (group 1)
for x in (360, 656):
    m.fill((x, BACK - 8, GROUND), (x + 8, BACK, GROUND + 72), tex=IRON)
    m.fill((x, BACK, GROUND + 64), (x + 8, BACK + 8, GROUND + 72), tex=LAMP)
    m.add_entity("light", (x + 4, BACK + 24, GROUND + 64), [160, 255, 220, 170, 0, 1])

# --- the dock: steps 4 high, which the player walks up without jumping,
# climbing from the middle of the street to a deck at the back ---------------
DX0, DX1 = 128, 320
STEP = 4
top = GROUND
y = Y + 8
while y > BACK + 16:
    top += STEP
    m.fill((DX0, y - 8, GROUND), (DX1, y, top), tex=(WOOD, DECK))
    y -= 8
deck = top
m.fill((DX0, BACK - 8, GROUND), (DX1, y, deck), tex=(WOOD, DECK))
# a crate on the deck, to jump onto
m.fill((DX1 - 48, BACK - 8, deck), (DX1 - 16, BACK + 24, deck + 24), tex=(WOOD, WOOD))

# --- a raised walkway at the back, reached by jumping from crates in front --
WX0, WX1 = 400, 624
WALK = GROUND + 32
m.fill((WX0, BACK - 8, GROUND), (WX1, BACK + 32, WALK), tex=(STONE, COBBLES))
for i, x in enumerate(range(WX0 + 16, WX1 - 16, 64)):
    near = Y + 32 + 16 * (i % 2)      # some crates nearer the front than others
    m.fill((x, near - 16, GROUND), (x + 24, near + 8, GROUND + 16), tex=(WOOD, WOOD))

# --- the warehouse: a roof and a front wall, so the view is cut open inside -
HX0, HX1 = 688, 944
ROOF = GROUND + 112
# its front wall stands 16 in front of the street (the cut is 8 in front of
# it), so that the cut takes all of it
m.fill((HX0, BACK - 48, GROUND), (HX1, FRONT + 32, ROOF + 16), tex=(BRICK, STONE))
m.carve((HX0 + 16, BACK - 8, GROUND), (HX1 - 16, FRONT + 16, ROOF))
# doors in its side walls, from the back of the street to the front wall
# (what of a side wall is left between the street and the cut would stand
# in section in front of the door), and up to the roof: seen from the side,
# from a little above, under a lintel one sees out through the doorway,
# which looks like a hole in the section
for x0 in (HX0, HX1 - 16):
    m.carve((x0, BACK, GROUND), (x0 + 16, FRONT + 16, ROOF))
# shelves at the back, one above the other, and a crate to start the climb
m.fill((HX0 + 48, BACK - 8, GROUND), (HX0 + 80, BACK + 24, GROUND + 20), tex=(WOOD, WOOD))
SHELF1, SHELF2 = GROUND + 40, GROUND + 72
m.fill((HX0 + 96, BACK - 8, SHELF1 - 8), (HX0 + 176, BACK + 24, SHELF1), tex=(WOOD, DECK))
m.fill((HX0 + 160, BACK - 8, SHELF2 - 8), (HX1 - 40, BACK + 24, SHELF2), tex=(WOOD, DECK))
# crates near the front, low
for x in (HX0 + 64, HX0 + 144):
    m.fill((x, FRONT - 32, GROUND), (x + 24, FRONT - 8, GROUND + 16), tex=(WOOD, WOOD))
light((HX0 + HX1) // 2 - 64, Y, ROOF - 16)
light((HX0 + HX1) // 2 + 64, Y, ROOF - 16)


m.add_entity("playerstart", (64, Y, GROUND + 4), [270])
m.optimize()
# the map's own light is the day's; at night (maphour) the day and night
# script gives the moon's
m.vars.update({"atmo": 1, "skylight": 0x505868, "sunlight": 0xE0D0A0,
               "sunlightpitch": 40.0, "sunlightyaw": 300.0})

mapdir = os.path.join(ROOT, "games", "elseways", "maps")
os.makedirs(mapdir, exist_ok=True)
m.save(os.path.join(mapdir, NAME + ".ogz"))
art = BASE_ART + pal.cfg()
art += "\n// the hour it starts at: day and night go by (mapscripts/pathlevel.lua)\nmaphour = %d\n" % NIGHT
art += "\n// the path to move along (mapscripts/pathlevel.lua)\n"
art += 'mappath = "48 %d 976 %d"\n' % (Y, Y)
art += "mappathwidth = %d\n" % WIDTH
with open(os.path.join(mapdir, NAME + "-art.cfg"), "w") as f:
    f.write(art)
print("wrote %s" % os.path.join(mapdir, NAME + ".ogz"))
