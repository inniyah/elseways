#!/usr/bin/env python3
"""Make Tiled's tileset of the named materials, for levels seen from the side
(tools/tiled_side.py): a tile for each material of config/materials.cfg, its
picture a small copy of its texture, and a few tiles of one material with
another on top (grass on earth, cobbles on stone ...).

    python3 tools/make_tileset.py

writes tools/tiled/materiales.tsx and materiales.png. Run it again after
adding materials. Each tile has the property material, and arriba for the
one on top; its class is its name.
"""

import os
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import materials

SIZE = 32
COLUMNS = 8
# a material with another on top: (name, sides, top)
LAYERED = [
    ("hierba_tierra", "tierra", "hierba"),
    ("hierba_roca", "roca", "hierba"),
    ("nieve_roca", "roca", "nieve"),
    ("adoquin_piedra", "piedra", "adoquin"),
    ("baldosa_muro", "muro", "baldosa"),
    ("tablas_madera", "madera_vieja", "madera"),
]


def picture(name):
    diffuse, _ = materials.textures(name)
    path = os.path.join(HERE, "..", "media", diffuse)
    im = Image.open(path).convert("RGB")
    # a part of it, as it shows on a cube of 16 units, not all of it shrunk
    w, h = im.size
    crop = min(w, h) // 2
    return im.crop((0, 0, crop, crop)).resize((SIZE, SIZE), Image.LANCZOS)


def main():
    tiles = [(n, n, None) for n in materials.names()] + LAYERED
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
            props.append('   <property name="arriba" value="%s"/>' % top)
        xml.append(' <tile id="%d" type="%s">\n  <properties>\n%s\n  </properties>\n </tile>'
                   % (i, name, "\n".join(props)))
    out = os.path.join(HERE, "tiled")
    sheet.save(os.path.join(out, "materiales.png"))
    with open(os.path.join(out, "materiales.tsx"), "w") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<tileset version="1.10" tiledversion="1.10.2" name="materiales" tilewidth="%d" tileheight="%d" '
                'tilecount="%d" columns="%d">\n <image source="materiales.png" width="%d" height="%d"/>\n%s\n</tileset>\n'
                % (SIZE, SIZE, len(tiles), COLUMNS, COLUMNS * SIZE, rows * SIZE, "\n".join(xml)))
    print("wrote %d tiles to %s" % (len(tiles), os.path.join(out, "materiales.tsx")))


if __name__ == "__main__":
    main()
