#!/usr/bin/env python3
"""Make Tiled's tileset of the named materials, for levels seen from the side
(tools/tiled_side.py): a tile for each material of config/materials.cfg, its
picture a small copy of its texture, and a few tiles of one material with
another on top (grass on earth, cobbles on stone ...).

    python3 tools/make_tileset.py

writes tools/tiled/materials.tsx and materials.png. Run it again after
adding materials. Each tile has the property material, and top for the
one on top; its class is its name.

It writes too tools/tiled/plan.tsx and plan.png: the pieces of buildings
drawn by floors (tools/tiled_building.py), each a tile of property piece:
door, window, stairs (stairs, going up where its arrow
points: turn the tile in Tiled, Z, to turn it), battlement,
column and empty.

And tools/tiled/specials.tsx and specials.png: the special materials
to paint in a layer special (side levels and world maps) or special_N
(buildings): water, lava, glass, death (what kills), clip (an invisible
wall) and the kinds of config/specials.cfg (rivers, a lake, a swamp,
flowing lava, ice), each a tile of property special.

And tools/tiled/surfaces.tsx and surfaces.png: the surfaces (floors that
behave) of config/surfaces.cfg (ice, mud, quicksand, sticky, bouncing,
embers...), each a tile of property surface, to paint in a layer surface on
the ground they are.
"""

import os
import sys

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import materials

SIZE = 32
COLUMNS = 8
# a material with another on top: (name, sides, top)
LAYERED = [
    ("grass_dirt", "dirt", "grass"),
    ("grass_rock", "rock", "grass"),
    ("snow_rock", "rock", "snow"),
    ("cobbles_stone", "stone", "cobbles"),
    ("tiles_wall", "wall", "tiles"),
    ("planks", "old_wood", "wood"),
]


def picture(name):
    diffuse, _ = materials.textures(name)
    path = os.path.join(HERE, "..", "media", diffuse)
    im = Image.open(path).convert("RGB")
    # a part of it, as it shows on a cube of 16 units, not all of it shrunk
    w, h = im.size
    crop = min(w, h) // 2
    return im.crop((0, 0, crop, crop)).resize((SIZE, SIZE), Image.LANCZOS)


PIECES = ("door", "window", "stairs", "battlement", "column", "empty")


def piece(name):
    """The picture of a piece of plan.tsx, seen from above."""
    im = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    S = SIZE - 1
    stone, dark, light = (150, 140, 125, 255), (70, 60, 50, 255), (235, 225, 190, 255)
    if name == "door":
        d.rectangle((0, 0, S, S), fill=stone)
        d.rectangle((6, 0, S - 6, S), fill=(120, 80, 40, 255))
        d.line((6, 0, 6, S), fill=dark, width=2)
        d.line((S - 6, 0, S - 6, S), fill=dark, width=2)
    elif name == "window":
        d.rectangle((0, 0, S, S), fill=stone)
        d.rectangle((6, 11, S - 6, S - 11), fill=(140, 190, 230, 255), outline=dark)
        d.line((SIZE // 2, 11, SIZE // 2, S - 11), fill=dark)
    elif name == "stairs":
        d.rectangle((0, 0, S, S), fill=(170, 150, 120, 255))
        for k in range(4):
            y = 4 + k * 7
            d.line((3, y, S - 3, y), fill=dark, width=2)
        # going up towards the top of the picture
        d.polygon([(SIZE // 2, 1), (SIZE // 2 - 7, 10), (SIZE // 2 + 7, 10)], fill=light, outline=dark)
        d.line((SIZE // 2, 10, SIZE // 2, S - 3), fill=light, width=3)
    elif name == "battlement":
        d.rectangle((0, 8, S, S - 8), fill=stone)
        for x in (0, SIZE // 2):
            d.rectangle((x + 2, 4, x + SIZE // 2 - 3, S - 4), fill=(175, 165, 150, 255), outline=dark)
    elif name == "column":
        d.ellipse((5, 5, S - 5, S - 5), fill=stone, outline=dark, width=2)
    elif name == "empty":
        d.rectangle((0, 0, S, S), outline=(200, 40, 40, 255), width=2)
        d.line((0, 0, S, S), fill=(200, 40, 40, 255), width=2)
        d.line((0, S, S, 0), fill=(200, 40, 40, 255), width=2)
    return im


def pieces(out):
    sheet = Image.new("RGBA", (len(PIECES) * SIZE, SIZE), (0, 0, 0, 0))
    xml = []
    for i, name in enumerate(PIECES):
        sheet.paste(piece(name), (i * SIZE, 0))
        xml.append(' <tile id="%d" type="%s">\n  <properties>\n   <property name="piece" value="%s"/>\n'
                   '  </properties>\n </tile>' % (i, name, name))
    sheet.save(os.path.join(out, "plan.png"))
    with open(os.path.join(out, "plan.tsx"), "w") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<tileset version="1.10" tiledversion="1.10.2" name="plan" tilewidth="%d" tileheight="%d" '
                'tilecount="%d" columns="%d">\n <image source="plan.png" width="%d" height="%d"/>\n%s\n</tileset>\n'
                % (SIZE, SIZE, len(PIECES), len(PIECES), len(PIECES) * SIZE, SIZE, "\n".join(xml)))
    print("wrote %d pieces to %s" % (len(PIECES), os.path.join(out, "plan.tsx")))


def special(name):
    """The picture of a special material: its colour, arrows for the way a
    river or lava flows, a mark for what kills or walls."""
    im = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    S = SIZE - 1
    lava = name == "lava" or name.startswith("lavaflow")
    if name == "death":
        d.rectangle((0, 0, S, S), fill=(60, 0, 0, 160), outline=(220, 30, 30, 255), width=2)
        d.line((6, 6, S - 6, S - 6), fill=(255, 60, 60, 255), width=3)
        d.line((6, S - 6, S - 6, 6), fill=(255, 60, 60, 255), width=3)
        return im
    if name == "clip":
        d.rectangle((0, 0, S, S), fill=(200, 200, 200, 90), outline=(240, 240, 240, 255), width=2)
        for k in range(-SIZE, SIZE, 8):
            d.line((k, S, k + SIZE, 0), fill=(240, 240, 240, 200), width=1)
        return im
    colour = {"glass": (170, 220, 240), "ice": (200, 235, 250), "lake": (30, 90, 130),
              "swamp": (70, 80, 30)}.get(name, (210, 80, 20) if lava else (40, 110, 150))
    d.rectangle((0, 0, S, S), fill=colour + (200,), outline=(255, 255, 255, 120))
    if not lava and name not in ("glass", "ice"):
        for y in (9, 19):
            d.arc((3, y - 3, 15, y + 3), 200, 340, fill=(200, 230, 255, 255))
            d.arc((15, y - 3, 27, y + 3), 20, 160, fill=(200, 230, 255, 255))
    way = {"east": (1, 0), "west": (-1, 0), "north": (0, -1), "south": (0, 1)}.get(name.rpartition("_")[2])
    if way:
        cx, cy, dx, dy = SIZE // 2, SIZE // 2, way[0], way[1]
        tip = (cx + dx * 11, cy + dy * 11)
        d.line((cx - dx * 11, cy - dy * 11) + tip, fill=(255, 255, 255, 255), width=3)
        d.polygon([tip, (tip[0] - dx * 7 - dy * 6, tip[1] - dy * 7 - dx * 6),
                   (tip[0] - dx * 7 + dy * 6, tip[1] - dy * 7 + dx * 6)], fill=(255, 255, 255, 255))
    return im


def specials(out):
    import harmosmap as lm
    import re
    names = lm.special_names()
    # the tiles keep their ids, as the maps painted with them have them:
    # those already in specials.tsx where they were, new ones after
    try:
        with open(os.path.join(out, "specials.tsx")) as f:
            old = re.findall(r'<property name="special" value="([^"]+)"', f.read())
    except IOError:
        old = []
    names = [n for n in old if n in names] + [n for n in names if n not in old]
    sheet = Image.new("RGBA", (COLUMNS * SIZE, ((len(names) + COLUMNS - 1) // COLUMNS) * SIZE), (0, 0, 0, 0))
    xml = []
    for i, name in enumerate(names):
        sheet.paste(special(name), ((i % COLUMNS) * SIZE, (i // COLUMNS) * SIZE))
        xml.append(' <tile id="%d" type="%s">\n  <properties>\n   <property name="special" value="%s"/>\n'
                   '  </properties>\n </tile>' % (i, name, name))
    sheet.save(os.path.join(out, "specials.png"))
    with open(os.path.join(out, "specials.tsx"), "w") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<tileset version="1.10" tiledversion="1.10.2" name="specials" tilewidth="%d" tileheight="%d" '
                'tilecount="%d" columns="%d">\n <image source="specials.png" width="%d" height="%d"/>\n%s\n</tileset>\n'
                % (SIZE, SIZE, len(names), COLUMNS, sheet.size[0], sheet.size[1], "\n".join(xml)))
    print("wrote %d special materials to %s" % (len(names), os.path.join(out, "specials.tsx")))


def surface_tile(name):
    """The tile of a class of floor: a colour of its own, and its first
    letters."""
    import zlib
    from PIL import ImageDraw
    S = SIZE
    colour = {"ice": (170, 220, 245), "mud": (100, 68, 40), "quicksand": (190, 160, 100),
              "sticky": (120, 160, 60), "bouncy": (230, 120, 200), "embers": (230, 90, 30),
              "snow": (240, 245, 250), "sand": (220, 200, 140), "wet": (90, 110, 130)}.get(
        name, tuple(64 + (zlib.crc32(name.encode()) >> k) % 160 for k in (0, 8, 16)))
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, S - 1, S - 1), fill=colour + (150,), outline=colour + (255,), width=2)
    for k in range(-S, S, 6):
        d.line((k, S, k + S, 0), fill=(255, 255, 255, 50), width=1)
    d.text((4, S // 2 - 6), name[:3].upper(), fill=(0, 0, 0, 255))
    return im


def surfaces(out):
    """tools/tiled/surfaces.tsx and surfaces.png: a tile for each class of
    config/surfaces.cfg, of property surface, to paint in a layer surface; the
    tiles keep their ids as classes are added."""
    import harmosmap as lm
    import re
    names = lm.surface_names()
    try:
        with open(os.path.join(out, "surfaces.tsx")) as f:
            old = re.findall(r'<property name="surface" value="([^"]+)"', f.read())
    except IOError:
        old = []
    names = [n for n in old if n in names] + [n for n in names if n not in old]
    sheet = Image.new("RGBA", (COLUMNS * SIZE, max(1, (len(names) + COLUMNS - 1) // COLUMNS) * SIZE), (0, 0, 0, 0))
    xml = []
    for i, name in enumerate(names):
        sheet.paste(surface_tile(name), ((i % COLUMNS) * SIZE, (i // COLUMNS) * SIZE))
        xml.append(' <tile id="%d" type="%s">\n  <properties>\n   <property name="surface" value="%s"/>\n'
                   '  </properties>\n </tile>' % (i, name, name))
    sheet.save(os.path.join(out, "surfaces.png"))
    with open(os.path.join(out, "surfaces.tsx"), "w") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<tileset version="1.10" tiledversion="1.10.2" name="surfaces" tilewidth="%d" tileheight="%d" '
                'tilecount="%d" columns="%d">\n <image source="surfaces.png" width="%d" height="%d"/>\n%s\n</tileset>\n'
                % (SIZE, SIZE, len(names), COLUMNS, sheet.size[0], sheet.size[1], "\n".join(xml)))
    print("wrote %d surfaces to %s" % (len(names), os.path.join(out, "surfaces.tsx")))


def main():
    tiles = [(n, n, None) for n in materials.names()] + LAYERED
    # the tiles there were keep their numbers, which the levels drawn with
    # them use; new ones go after them
    out = os.path.join(HERE, "tiled")
    try:
        import re
        with open(os.path.join(out, "materials.tsx")) as f:
            old = re.findall(r'<tile id="(\d+)" type="([^"]+)"', f.read())
        order = {name: int(i) for i, name in old}
        first = {t[0]: k for k, t in enumerate(tiles)}
        tiles.sort(key=lambda t: order.get(t[0], len(order) + first[t[0]]))
    except OSError:
        pass
    rows = (len(tiles) + COLUMNS - 1) // COLUMNS
    sheet = Image.new("RGB", (COLUMNS * SIZE, rows * SIZE), (0, 0, 0))
    xml = []
    for i, (name, sides, top) in enumerate(tiles):
        im = picture(sides)
        if top:
            im.paste(picture(top).crop((0, 0, SIZE, SIZE // 4)), (0, 0))
        sheet.paste(im, ((i % COLUMNS) * SIZE, (i // COLUMNS) * SIZE))
        props = ['   <property name="material" value="%s"/>' % sides]
        if top:
            props.append('   <property name="top" value="%s"/>' % top)
        xml.append(' <tile id="%d" type="%s">\n  <properties>\n%s\n  </properties>\n </tile>'
                   % (i, name, "\n".join(props)))
    out = os.path.join(HERE, "tiled")
    sheet.save(os.path.join(out, "materials.png"))
    with open(os.path.join(out, "materials.tsx"), "w") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<tileset version="1.10" tiledversion="1.10.2" name="materials" tilewidth="%d" tileheight="%d" '
                'tilecount="%d" columns="%d">\n <image source="materials.png" width="%d" height="%d"/>\n%s\n</tileset>\n'
                % (SIZE, SIZE, len(tiles), COLUMNS, COLUMNS * SIZE, rows * SIZE, "\n".join(xml)))
    print("wrote %d tiles to %s" % (len(tiles), os.path.join(out, "materials.tsx")))
    pieces(out)
    specials(out)
    surfaces(out)


if __name__ == "__main__":
    main()
