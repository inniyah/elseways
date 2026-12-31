#!/usr/bin/env python3
"""Checks for harmosmap.

    python3 tools/test_harmosmap.py [maps...]

Every map given (by default the ones in games/) must come back byte for byte
the same after loading and saving. Then a few edits are checked on a new
world.
"""

import glob
import gzip
import math
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harmosmap as lm


def roundtrip(path):
    with open(path, "rb") as f:
        original = gzip.decompress(f.read())
    m = lm.Map.from_bytes(original)
    again = m.to_bytes()
    if m.magic == b"MLAM" and original[4:8] != again[4:8]:
        # an older Harmos map is saved as now (version 5: the palette of
        # materials): the same cubes and materials, and saved again, the same
        m2 = lm.Map.from_bytes(again)
        assert [(c.kind, c.material, c.tex) for *_, c in m.leaves()] == [(c.kind, c.material, c.tex) for *_, c in m2.leaves()], path
        original, again = again, m2.to_bytes()
    if again != original:
        n = next((i for i, (a, b) in enumerate(zip(original, again)) if a != b), min(len(original), len(again)))
        raise AssertionError("%s: differs from byte %d (sizes %d and %d)" % (path, n, len(original), len(again)))
    leaves = sum(1 for _ in m.leaves())
    return "%s %s v%d, %d units, %d entities, %d leaves" % (path, m.magic.decode(), m.version, m.worldsize, len(m.entities), leaves)


def floors():
    """The floor along a row of columns: crates off, dips filled, pits and
    steps kept; mapfloor for the -art.cfg."""
    g = [100] * 12 + [116, 116] + [100] * 6 + [94, 94] + [100] * 6 + [None, None, None] + [100] * 6 \
        + [132] * 10
    f = lm.floor_profile(g)
    assert f[12:14] == [100, 100], f      # a crate two columns wide
    assert f[20:22] == [100, 100], f      # a dip
    assert f[28:31] == [100, 100, 100], f  # a narrow hole: its rim (the engine sees a pit by its depth)
    assert f[-8:] == [132] * 8, f         # a step up, wide: kept
    assert lm.floor_profile([None, None]) == [None, None]
    cfg = lm.floor_cfg([(10.4, 20, 96), (26, 20, 96)])
    assert cfg.endswith('mapfloor = "10 20 96 26 20 96"\n'), cfg
    return "floors: ok"


def kinds():
    """Kinds of water, lava and glass by name: kept by name in the map's
    palette, their indexes found again by it."""
    rio, lava = lm.kind("river_east"), lm.kind("lavaflow_east")
    assert rio & lm.MATF_VOLUME == lm.MAT_WATER and rio & lm.MATF_INDEX >= 4
    assert lava & lm.MATF_VOLUME == lm.MAT_LAVA and lm.kind_name(lava) == "lavaflow_east"
    m = lm.Map.new(1024)
    m.fill((0, 0, 0), (1024, 1024, 64), tex=(2, 2))
    m.set_material((0, 0, 64), (512, 1024, 80), rio)
    m.set_material((512, 0, 64), (1024, 1024, 80), lava | lm.MAT_DEATH)
    data = m.to_bytes()
    assert b"river_east" in data and b"lavaflow_east" in data
    # another time, other indexes: found by name
    lm._KINDS.clear()
    lm._KIND_NAMES.clear()
    lm.kind("swamp")
    m2 = lm.Map.from_bytes(data)
    assert lm.kind_name(m2.cube_at(100, 100, 70)[4].material) == "river_east"
    c = m2.cube_at(600, 100, 70)[4].material
    assert lm.kind_name(c) == "lavaflow_east" and c & lm.MAT_DEATH
    # older materials, of 16 bits, as they are now
    assert lm.legacy_material(4 | 1 | (2 << 5) | (1 << 8)) == (lm.MAT_WATER + 1) | lm.MAT_CLIP | lm.MAT_DEATH
    assert lm.to_legacy_material((lm.MAT_WATER + 1) | lm.MAT_CLIP | lm.MAT_DEATH) == 4 | 1 | (2 << 5) | (1 << 8)
    return "kinds: ok"


def edits():
    m = lm.Map.new(1024)
    m.fill((0, 0, 0), (1024, 1024, 128), tex=(2, 3))
    m.carve((320, 0, 96), (384, 1024, 128))
    m.set_material((320, 0, 96), (384, 1024, 112), lm.MAT_WATER)
    m.set_texture((0, 0, 112), (1024, 1024, 128), 5, faces=["+z"])

    x, y, z, size, c = m.cube_at(10, 10, 10)
    assert c.is_solid and c.tex == [2, 2, 2, 2, 2, 3], c
    assert m.cube_at(350, 500, 100)[4].material == lm.MAT_WATER
    assert m.cube_at(350, 500, 100)[4].is_empty
    assert m.cube_at(350, 500, 120)[4].material == lm.MAT_AIR
    assert m.cube_at(10, 10, 120)[4].tex[5] == 5
    assert m.cube_at(10, 10, 200)[4].is_empty

    m.add_entity("playerstart", (96, 512, 128), [270])
    m.add_entity("item", (300, 512, 128), [0, 3], name="apple")
    m.vars["sunlight"] = 0xE0D0A0
    m.vars["sunlightpitch"] = 40.0

    before = sum(1 for _ in m.leaves())
    m.carve((0, 0, 0), (1024, 1024, 1024))
    assert m.cube_at(350, 500, 100)[4].material == lm.MAT_WATER, "carving keeps the water"
    m.carve((0, 0, 0), (1024, 1024, 1024), material=lm.MAT_AIR)
    m.optimize()
    assert sum(1 for _ in m.leaves()) == 8, "optimize should leave the 8 top cubes"
    assert before > 8

    m.fill((0, 0, 0), (1024, 1024, 128), tex=2)
    back = lm.Map.from_bytes(m.to_bytes())
    assert back.entities_of("item")[0].name == "apple"
    assert back.entities_of("item")[0].attrs == [0, 3]
    assert back.vars == {"sunlight": 0xE0D0A0, "sunlightpitch": 40.0}
    assert back.cube_at(5, 5, 5)[4].is_solid
    return "edits: ok"


def slopes():
    m = lm.Map.new(1024)
    m.fill((0, 0, 0), (1024, 1024, 128), tex=2)
    # 48 up over 96 along +x: the first cube's corners at 0 and 4 eighths
    m.ramp((160, 448, 128), (256, 576, 176), "+x", tex=3)
    c = m.cube_at(170, 500, 130)[4]
    assert c.is_deformed and c.edges == bytes([0x80] * 8 + [0x00, 0x40, 0x00, 0x40]), c.edges
    assert m.cube_at(250, 500, 130)[4].is_solid      # under the top end
    assert m.cube_at(170, 500, 170)[4].is_empty      # above the bottom end
    assert m.cube_at(250, 500, 172)[4].is_deformed   # the surface near the top

    # a flat height on the grid gives whole cubes, nothing deformed
    m.heightfield((512, 0, 128), (1024, 512, 256), lambda x, y: 192, tex=4)
    assert m.cube_at(600, 100, 180)[4].is_solid and m.cube_at(600, 100, 200)[4].is_empty

    m.shape((0, 0, 128), 16, [8, 8, 0, 0], tex=5)
    assert m.cube_at(4, 4, 130)[4].edges[8:] == bytes([0x80, 0x80, 0x00, 0x00])

    try:
        m.carve((168, 448, 128), (176, 576, 136))     # half of a deformed cube
        raise AssertionError("cutting a deformed cube should fail")
    except lm.MapError:
        pass

    back = lm.Map.from_bytes(m.to_bytes())
    assert back.cube_at(170, 500, 130)[4].edges == c.edges
    return "slopes: ok"


def levels():
    lv = [[0, 0, 0], [0, 1, 3], [0, 0, 0]]
    try:
        lm.Map.new(1024).level_terrain((0, 0, 64), lv)
        raise AssertionError("a jump of two levels should be refused")
    except lm.MapError:
        pass
    lm.limit_slopes(lv)
    assert lv == [[0, 0, 0], [0, 1, 1], [0, 0, 0]], lv

    m = lm.Map.new(1024)
    # a mound: level 1 around, level 2 in the middle, on cubes of 16 and levels of 8
    lv = [[1, 1, 1], [1, 2, 1], [1, 1, 1]]
    m.level_terrain((0, 0, 64), lv, step=8, size=16, tex=3)
    c = m.cube_at(1, 1, 65)[4]
    # corners (0,0)=1 (1,0)=1 (0,1)=1 (1,1)=2 levels of 8: 4, 4, 4, 8 eighths
    assert c.is_deformed and c.edges[8:] == bytes([0x40, 0x40, 0x40, 0x80]), c.edges
    assert m.cube_at(1, 1, 90)[4].is_empty
    try:
        m.level_terrain((0, 0, 64), lv, step=6, size=16)
        raise AssertionError("a step that is not eighths of the cube should be refused")
    except lm.MapError:
        pass
    return "levels: ok"


def mesh():
    import tempfile
    import zlib
    t = lm.TerrainMesh(lambda x, y: 100 + x / 8.0, area=(0, 0, 64, 32), tile=32, grid=8,
                       blend=0, weights=5)
    t.material("textures/a.png", lambda x, y, z, slope: z < 102, spec=20)
    t.material("textures/b.png", normalmap="textures/b_nm.png")
    with tempfile.TemporaryDirectory() as root:
        models = t.write(root, "gen/m")
        assert models == [("gen/m/tile_0_0", 0, 0), ("gen/m/tile_32_0", 32, 0)], models
        d = os.path.join(root, "media", "models", "gen", "m", "tile_0_0")
        cfg = open(os.path.join(d, "obj.cfg")).read()
        # textures relative to the model's folder: media/models/gen/m/tile_0_0 -> media;
        # a material without a normal map gets a flat one, as the engine needs all or none
        for line in ['objlayer terrain 0 "../../../../textures/a.png" "../flat_n.png" 20',
                     'objlayer terrain 1 "../../../../textures/b.png" "../../../../textures/b_nm.png" 0',
                     "objlayermap terrain weights.png ", "objtricollide collide"]:
            assert line in cfg, (line, cfg)
        assert os.path.exists(os.path.join(root, "media", "models", "gen", "m", "flat_n.png"))
        obj = open(os.path.join(d, "tris.obj")).read().split("\n")
        groups = [l for l in obj if l.startswith("g ")]
        assert groups == ["g terrain", "g collide"], groups
        faces = [l for l in obj if l.startswith("f ")]
        # 4x4 cells of two triangles, once drawn and once to collide with
        assert len(faces) == 2 * 4 * 4 * 2, len(faces)
        # weights: 5x5 pixels, a pixel every 8 units; z < 102 for x < 16 takes a (red)
        png = open(os.path.join(d, "weights.png"), "rb").read()
        assert png[:8] == b"\x89PNG\r\n\x1a\n" and png[16:24] == bytes([0, 0, 0, 5, 0, 0, 0, 5])
        raw = zlib.decompress(png[png.index(b"IDAT") + 4:])
        row = raw[1:1 + 5 * 4]
        assert [row[i * 4] for i in range(5)] == [255, 255, 0, 0, 0], list(row)
        assert [row[i * 4 + 1] for i in range(5)] == [0, 0, 255, 255, 255], list(row)
        # texcoords of x = 8 (vt 8/64, read as 1 - v) land on the middle of pixel 1
        k, _, ou, ov = [float(v) for v in cfg.split("objlayermap terrain weights.png ")[1].split()[:4]]
        assert abs((8 / 64.0) * k + ou - 1.5 / 5) < 1e-6
        assert abs((1 + 16 / 64.0) * k + ov - 2.5 / 5) < 1e-6
    t2 = lm.TerrainMesh(lambda x, y: 0, area=(0, 0, 64, 64), tile=32, blend=16, weights=9)
    t2.material("a", lambda x, y, z, slope: x < 32)
    t2.material("b")
    _, cols, rows, w = t2.weightmap()
    assert (cols, rows) == (17, 17)
    mid = w[0][8]
    assert abs(mid[0] - 1) < 1e-9 and abs(mid[-1]) < 1e-9 and 0.2 < mid[8] < 0.8, mid
    assert all(abs(w[0][r][c] + w[1][r][c] - 1) < 1e-9 for r in range(rows) for c in range(cols))
    try:
        for i in range(5):
            t2.material("x%d" % i)
        raise AssertionError("more than four materials should be refused")
    except lm.MapError:
        pass
    m = lm.Map.new(1024)
    ents = m.add_models(models, first=3)
    assert [e.attrs[0] for e in ents] == [3, 4] and ents[1].pos[0] == 32
    assert lm.mapmodel_cfg(models, 3) == 'mmodel "gen/m/tile_0_0" // 3\nmmodel "gen/m/tile_32_0" // 4\n'
    return "mesh: ok"


def village():
    t = lm.TerrainMesh(lambda x, y: 100 + x / 4.0, area=(0, 0, 256, 256), tile=128)
    t.flatten((64, 64), (128, 128), 120, margin=16)
    assert t.height(96, 96) == 120 and t.height(64, 128) == 120
    assert t.height(200, 96) == 150 and abs(t.height(152, 96) - 138) < 1e-9  # beyond the margin
    assert t.on_flat(100, 100) and not t.on_flat(140, 100) and t.on_flat(140, 100, extra=16)
    # around a wall: avoid x in 96..160 unless y > 200
    way = t.route((32, 32), (224, 32), avoid=lambda x, y, z: 96 <= x <= 160 and y <= 200)
    assert way[0] == (32, 32) and way[-1] == (224, 32)
    assert max(y for _, y in way) > 200, way
    t.path(way, width=10)
    assert t.near_path(32, 34) and not t.near_path(128, 32)
    assert t.route((32, 32), (224, 32), avoid=lambda x, y, z: 96 <= x <= 160) is None

    m = lm.Map.new(1024)
    m.house((64, 64, 128), (64, 48), wall=3, floor=6, roof=7, base=4, door="-y")
    assert m.cube_at(66, 80, 140)[4].tex[0] == 3                     # a wall
    assert m.cube_at(90, 90, 140)[4].is_empty                        # inside
    assert m.cube_at(96, 66, 130)[4].is_empty                        # the door, mid -y wall
    assert m.cube_at(66, 66, 156)[4].tex[0] == 3                     # above the door: wall
    assert not m.cube_at(70, 66, 130)[4].is_empty                    # beside it
    assert m.cube_at(96, 110, 140)[4].is_empty                       # window in +y wall
    assert m.cube_at(90, 90, 124)[4].tex[5] == 6                     # floor
    assert m.cube_at(96, 86, 190)[4].tex[5] == 7                     # roof near the ridge
    assert m.cube_at(96, 88, 200)[4].is_empty                        # above the ridge
    assert len(m.entities_of("light")) == 1 and m.entities_of("light")[0].attrs[5] == 0
    m.house((256, 64, 128), (48, 48), lightgroup=3)
    assert m.entities_of("light")[1].attrs[5] == 3                  # light_3 decides
    for bad in [dict(lo=(60, 64, 128), size=(64, 48)), dict(lo=(64, 64, 128), size=(56, 40)),
                dict(lo=(64, 64, 128), size=(64, 48), door="up")]:
        try:
            m.house(**bad)
            raise AssertionError("should be refused: %r" % bad)
        except lm.MapError:
            pass
    return "village: ok"


def sculpt():
    m = lm.Map.new(1024)
    m.fill((0, 0, 0), (1024, 1024, 64))
    m.fill((0, 0, 64), (32, 32, 96))
    m.shape((32, 0, 64), 16, [8, 0, 8, 0])            # a slope from 80 down to 64
    m.set_material((64, 0, 64), (128, 64, 80), lm.MAT_WATER)
    assert m.ground(10, 10) == 96 and m.ground(500, 500) == 64
    assert abs(m.ground(40, 8) - 72) < 1e-9             # half way down the slope
    m.fill((0, 0, 200), (32, 32, 208))                 # a floating platform
    assert m.ground(10, 10) == 208 and m.ground(10, 10, top=150) == 96  # top: start below it
    m.carve((0, 0, 200), (32, 32, 208))
    assert m.water_level() == 80 and m.water_level((200, 200, 0), (300, 300, 1024)) is None
    g = lm.HeightGrid([[0, 0, 0, 0], [0, 8, 8, 0], [0, 8, 8, 0], [0, 0, 0, 0]], (0, 0), 8)
    assert g(8, 8) == 8 and g(0, 0) == 0                # through the samples
    assert 0 < g(4, 4) < 8 and abs(g(12, 12) - g(12, 12.0)) < 1e-12
    gm = lm.HeightGrid.from_map(m, area=(0, 0, 64, 64), step=8, smooth=0)
    assert gm.rows[0][0] == 96 and gm.rows[0][7] == 64 and gm.highest() == 96
    soft = lm.HeightGrid.from_map(m, area=(0, 0, 64, 64), smooth=16).rows[0]
    assert soft[0] == 96 and soft[3] < 96 and soft[6] > 64, soft    # the edge rounded off
    return "sculpt: ok"


def walking():
    import gzip
    import struct
    # a path along a hillside: level across it, back to the slope beyond
    t = lm.TerrainMesh(lambda x, y: y * 0.7, area=(0, 0, 256, 256))
    t.path([(0, 128), (256, 128)], width=12, grade=16)
    assert t.height(100, 122) == t.height(100, 134) == t.height(100, 128)
    assert abs(t.height(100, 200) - 140) < 1e-9
    # routes climb no more steeply than maxslope: up a 45 degree slope they zigzag or fail
    steep = lm.TerrainMesh(lambda x, y: float(x), area=(0, 0, 256, 256))
    assert steep.route((16, 128), (240, 128), maxslope=26) is None
    assert steep.route((16, 128), (240, 128), maxslope=None) is not None
    # waypoints: points shared where paths meet, links both ways, the engine's file
    wp = lm.Waypoints()
    a = wp.add_path([(0, 0), (64, 0)], lambda x, y: 10.0)
    b = wp.add_path([(64, 0), (64, 48)], lambda x, y: 10.0)
    assert len(a) == 5 and a[-1] == b[0] and len(wp.points) == 5 + 3
    assert a[1] in wp.links[a[0]] and a[0] in wp.links[a[1]]
    assert wp.points[a[2]] == (32.0, 0.0, 11.0)
    data = gzip.decompress(wp.to_bytes())
    assert data[:4] == b"OWPT" and struct.unpack_from("<H", data, 4)[0] == 8
    x, y, z, n = struct.unpack_from("<fffB", data, 6)
    assert (x, y, z, n) == (0.0, 0.0, 11.0, 1) and struct.unpack_from("<H", data, 19)[0] == 2  # counts from 1
    return "walking: ok"


def props():
    import itertools
    flat = lambda x, y: 50.0
    p = lm.Props(seed=3)
    n = p.scatter(flat, ["tree"], spacing=32, area=(0, 0, 256, 256), room=40)
    assert n == len(p.placed) > 0
    for a, b in itertools.combinations(p.placed, 2):
        assert math.hypot(a[1] - b[1], a[2] - b[2]) >= 40       # room kept
    k = p.scatter(flat, ["grass", "tree"], spacing=8, area=(0, 0, 256, 256), room=4,
                  where=lambda x, y, z, slope: x < 128)
    assert p.models == ["tree", "grass"] and all(x < 128 for _, x, _, _, _, _ in p.placed[n:])
    for g in p.placed[n:]:                                       # nothing on top of the trees
        assert all(math.hypot(g[1] - t[1], g[2] - t[2]) >= 40 for t in p.placed[:n])
    q = lm.Props(seed=3)
    q.scatter(flat, ["tree"], spacing=32, area=(0, 0, 256, 256), room=40)
    assert q.placed == p.placed[:n]                              # the same seed, the same places
    assert all(z == 49.0 and 80 <= sc <= 120 for _, _, _, z, _, sc in p.placed)  # sunk 1
    m = lm.Map.new(1024)
    ents = m.add_props(p, first=5)
    assert ents[0].attrs[0] == 5 and ents[-1].attrs[0] in (5, 6) and ents[0].attrs[4] == p.placed[0][5]
    assert p.mapmodel_cfg(5) == 'mmodel "tree" // 5\nmmodel "grass" // 6\n'
    return "props: ok"


def tiled_maps():
    """The Tiled reader gives the same from TMX (XML, with zlib data) and TMJ (JSON, CSV data)."""
    import base64, json, struct, tempfile, zlib
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import tiled
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "t.tsx"), "w") as f:
        f.write('<tileset name="t" tilewidth="32" tileheight="32" tilecount="2" columns="2">'
                '<tile id="1" type="hillock"><properties><property name="height" type="int" value="192"/>'
                '</properties></tile></tileset>')
    gids = [1, 2, 0, 2 | 0x80000000]  # one flipped
    data = base64.b64encode(zlib.compress(struct.pack("<4I", *gids))).decode()
    with open(os.path.join(d, "m.tmx"), "w") as f:
        f.write('<map orientation="orthogonal" width="2" height="2" tilewidth="32" tileheight="32">'
                '<properties><property name="water" type="int" value="140"/>'
                '<property name="level" type="file" value="side_level.tmx"/></properties>'
                '<tileset firstgid="1" source="t.tsx"/>'
                '<layer name="terrain" width="2" height="2"><data encoding="base64" compression="zlib">%s</data></layer>'
                '<objectgroup name="paths"><object id="3" type="path" x="10" y="20">'
                '<properties><property name="lit" type="bool" value="false"/></properties>'
                '<polyline points="0,0 30,5"/></object>'
                '<object id="4" x="40" y="40" width="20" height="10"><ellipse/></object>'
                '<object id="5" x="1" y="2"><point/></object></objectgroup></map>' % data)
    with open(os.path.join(d, "m.tmj"), "w") as f:
        json.dump({"type": "map", "orientation": "orthogonal", "width": 2, "height": 2,
                   "tilewidth": 32, "tileheight": 32,
                   "properties": [{"name": "water", "type": "int", "value": 140},
                                  {"name": "level", "type": "file", "value": "side_level.tmx"}],
                   "tilesets": [{"firstgid": 1, "source": "t.tsx"}],
                   "layers": [{"type": "tilelayer", "name": "terrain", "width": 2, "height": 2, "data": gids},
                              {"type": "objectgroup", "name": "paths", "objects": [
                                  {"id": 3, "type": "path", "x": 10, "y": 20, "polyline": [{"x": 0, "y": 0}, {"x": 30, "y": 5}],
                                   "properties": [{"name": "lit", "type": "bool", "value": False}]},
                                  {"id": 4, "x": 40, "y": 40, "width": 20, "height": 10, "ellipse": True},
                                  {"id": 5, "x": 1, "y": 2, "point": True}]}]}, f)
    for name in ("m.tmx", "m.tmj"):
        m = tiled.load(os.path.join(d, name))
        assert (m.width, m.height, m.get("water")) == (2, 2, 140)
        assert m.get("level") == os.path.join(d, "side_level.tmx")        # files relative to the map
        t = m.layer("terrain")
        assert t.tile(0, 0).properties == {} and t.tile(1, 0).kind == "hillock"
        assert t.tile(0, 1) is None and t.tile(1, 1).get("height") == 192
        path, ell, pt = m.layer("paths").objects
        assert path.shape == "polyline" and path.points() == [(10, 20), (40, 25)] and path.get("lit") is False
        assert path.kind == "path" and ell.shape == "ellipse" and ell.middle() == (50, 45)
        assert pt.shape == "point" and pt.points() == [(1, 2)]
    # the ground's materials by name: roles, tiles, the rest last, 4 at most
    import tiled_world as tw
    got = tw.ground_materials({"ground_path": "cobbles", "ground": "snow"}, [["snow", "snow"], ["sand", "cobbles"]])
    assert got == [("sand", ({"shore"}, {"sand"})), ("cobbles", ({"path"}, {"cobbles"})),
                   ("rock", ({"slope"}, set())), ("snow", None)], got
    for bad in ({"ground": "lava"}, {"ground_path": "cloth", "ground_slope": "metal", "ground": "snow"}):  # unknown; 5
        try:
            tw.ground_materials(bad, [["grass"]])
            raise AssertionError(bad)
        except tw.Problem:
            pass
    # a level seen from the side: the example street
    import shutil, tiled_side
    MARGIN_SIDE = tiled_side.MARGIN
    root = tempfile.mkdtemp()
    said = []
    tiled_side.build(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tiled", "lane.tmx"), root,
                     out=said.append)
    art = open(os.path.join(root, "games", "platformer", "maps", "lane-art.cfg")).read()
    assert "mat_brick" in art and "maphour = 20.0" in art and 'mappath = "40 384 984 384"' in art, art[-400:]
    assert said[-1].endswith("674 tiles, 5 actors, 12 lights, 19 windows, arches, beams and columns"), said
    # its puddle, of the layer special, in the hole in the street
    m = lm.Map.load(os.path.join(root, "games", "platformer", "maps", "lane.ogz"))
    assert m.cube_at(MARGIN_SIDE + 21 * 16 + 8, 384, 88)[4].material & lm.MATF_VOLUME == lm.MAT_WATER
    assert m.cube_at(MARGIN_SIDE + 18 * 16 + 8, 384, 104)[4].material & lm.MATF_VOLUME == 0
    assert lm.special_material("river_east") == lm.kind("river_east") and lm.special_material("death") == lm.MAT_DEATH
    # its floors that behave: stretches of ice, mud, quicksand, a mushroom,
    # resin and embers, of their materials, whose textures are of their
    # surfaces (texsurface); its layer surface, for what doesn't look
    # like what it is, empty
    assert "surfacezone" not in art and all(("mat_" + k) in art for k in
                                          ("ice", "mud", "quicksand", "mushroom", "resin", "embers")), art[:1500]
    assert "ice" in lm.surface_names() and "quicksand" in lm.surface_names()
    assert 'mmodel "elseways/window_arch"' in art and 'mmodel "legacy/deadkir/torch"' in art and 'mapdoors = "208 320 240 358 house ' in art and "elseways/streetlamp" in art, art[:2000]
    # a square, with a street behind and one in front, in one map
    said = []
    tiled_side.build(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tiled", "square.tmx"), root,
                     out=said.append)
    art = open(os.path.join(root, "games", "platformer", "maps", "square-art.cfg")).read()
    assert said[-1].endswith(", 1 squares"), said
    assert art.count("moveedge") == 4 and "movecamleft 1" in art and art.count('"always"') == 5, art[-800:]
    # a building drawn by floors: the example castle
    import tiled_building
    said = []
    tiled_building.build(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tiled", "castle.tmx"), root,
                         out=said.append)
    assert said[-1].endswith("3 floors, 2331 tiles, 186 pieces, 28 lights, 0 actors"), said
    m = lm.Map.load(os.path.join(root, "games", "platformer", "maps", "castle.ogz"))
    X = lambda i: 704 + i * 16 + 8
    Y = lambda j: 768 + (31 - j) * 16 + 8
    # the stairs in the keep go up north, steps of 4, the floor above open
    assert [m.ground(X(3), Y(j), top=190) for j in (9, 8, 7, 6)] == [140, 156, 172, 188]
    # from the courtyard up to the walk on the wall, without a step over 4
    climb = [m.ground(X(35), y, top=400) for y in range(Y(24), Y(2), 4)]
    assert climb[0] == 128 and climb[-1] == 256 and all(0 <= b - a <= 4 for a, b in zip(climb, climb[1:])), climb
    # the well digs into the ground; the gate is open under its lintel
    assert m.ground(X(27), Y(19), top=200) == 64 and m.ground(X(19), Y(30), top=160) == 128
    shutil.rmtree(root)
    return "tiled: ok"


def characters():
    """A character from an OBJ with its rig saved (tools/make_character.py,
    autorig): its IQM, read back as the engine reads it, and its iqm.cfg."""
    try:
        import numpy  # noqa: F401
    except ImportError:
        return "characters: skipped (no NumPy)"
    import struct
    import make_character
    root = tempfile.mkdtemp()
    cache = tempfile.mkdtemp()
    said = []
    model = make_character.build(os.path.join(HERE, "characters", "mannequin", "character.yaml"), root, cache,
                                 out=said.append)
    d = os.path.join(root, "media", "models", *model.split("/"))
    data = open(os.path.join(d, "mannequin.iqm"), "rb").read()
    h = struct.unpack_from("<16s27I", data, 0)
    assert h[0] == b"INTERQUAKEMODEL\0" and h[1] == 2 and h[2] == len(data), h[:3]
    nj, nposes, nanims, nframes, nchan = h[14], h[16], h[18], h[20], h[21]
    assert nj == nposes == 21 and nanims == 63 and nframes > 1000 and nchan > nj, (nj, nposes, nanims, nframes, nchan)
    # the joints: each after its parent
    for i in range(nj):
        assert struct.unpack_from("<Ii", data, h[15] + 48 * i)[1] < i
    cfg = open(os.path.join(d, "iqm.cfg")).read()
    assert 'iqmanim "idle" mannequin.iqm:Idle_Loop' in cfg and "iqmtag rhand tag_rhand" in cfg and "mdlyaw 0" in cfg, cfg
    assert os.path.exists(os.path.join(d, "skin.png"))

    def meshes(path):
        data = open(path, "rb").read()
        h = struct.unpack_from("<16s27I", data, 0)
        text = data[h[5]:h[5] + h[4]]
        names = [text[o:text.index(b"\0", o)].decode() for o in
                 (struct.unpack_from("<6I", data, h[7] + 24 * k)[0] for k in range(h[6]))]
        kinds = [struct.unpack_from("<5I", data, h[10] + 20 * k)[0] for k in range(h[8])]
        return names, kinds
    here = os.path.join(HERE, "characters", "mannequin")
    clips = os.path.join(HERE, "autorig", "animations", "quaternius", "clips_humanoid", "Idle_Loop.yaml")

    # dressed by parts: one texture of the parts' colours, by UVs
    work = tempfile.mkdtemp()
    with open(os.path.join(work, "character.yaml"), "w") as f:
        f.write("name: parts\nmesh: %s\nrig: %s\nlicense: CC0-1.0\nanimations:\n  - files: %s\n"
                "engine:\n  colours: {skin: '#C8946A', shirt: '#336699'}\n  parts: {neck: shirt}\n"
                % (os.path.join(here, "mannequin.obj"), os.path.join(here, "mannequin_weights.npz"), clips))
    model = make_character.build(os.path.join(work, "character.yaml"), root, cache, out=said.append)
    d = os.path.join(root, "media", "models", *model.split("/"))
    names, kinds = meshes(os.path.join(d, "parts.iqm"))
    assert names == ["body"] and 1 in kinds, (names, kinds)
    assert "iqmskin body skin.png" in open(os.path.join(d, "iqm.cfg")).read()
    assert struct.unpack_from(">II", open(os.path.join(d, "skin.png"), "rb").read(), 16) == (20, 4)

    # the OBJ's own UVs and materials: a mesh for each, with its texture or colour
    obj = open(os.path.join(here, "mannequin.obj")).read().split("\n")
    nv = sum(1 for l in obj if l.startswith("v "))
    out, nf = ["mtllib dressed.mtl"], 0
    for l in obj:
        if l.startswith("f "):
            nf += 1
            if nf == 1:
                out.append("usemtl cloth")
            out.append("f " + " ".join("%s/%s" % (t.split("/")[0], t.split("/")[0]) for t in l.split()[1:]))
        elif l.startswith("v "):
            out.append(l)
    half = len(out) // 2
    out.insert(half, "usemtl skin")
    out[1:1] = ["vt %g %g" % (k / nv, 0.5) for k in range(nv)]
    with open(os.path.join(work, "dressed.obj"), "w") as f:
        f.write("\n".join(out) + "\n")
    with open(os.path.join(work, "dressed.mtl"), "w") as f:
        f.write("newmtl cloth\nmap_Kd cloth.png\nnewmtl skin\nKd 0.8 0.6 0.4\n")
    make_character.png(os.path.join(work, "cloth.png"), (40, 60, 120))
    with open(os.path.join(work, "dressed.yaml"), "w") as f:
        f.write("name: dressed\nmesh: dressed.obj\nrig: %s\nlicense: CC0-1.0\nanimations:\n  - files: %s\n"
                % (os.path.join(here, "mannequin_weights.npz"), clips))
    model = make_character.build(os.path.join(work, "dressed.yaml"), root, cache, out=said.append)
    d = os.path.join(root, "media", "models", *model.split("/"))
    names, kinds = meshes(os.path.join(d, "dressed.iqm"))
    assert names == ["cloth", "skin"] and 1 in kinds, (names, kinds)
    cfg = open(os.path.join(d, "iqm.cfg")).read()
    assert "iqmskin cloth cloth.png" in cfg and "iqmskin skin skin.png" in cfg, cfg
    assert os.path.exists(os.path.join(d, "cloth.png")) and os.path.exists(os.path.join(d, "skin.png"))
    shutil.rmtree(work)
    shutil.rmtree(root)
    shutil.rmtree(cache)
    return "characters: ok"


def main(paths):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if not paths:
        paths = sorted(glob.glob(os.path.join(root, "games", "*", "maps", "*.ogz")))
    failed = 0
    for p in paths:
        try:
            print("ok  " + roundtrip(p))
        except (lm.MapError, AssertionError) as e:
            failed += 1
            print("BAD %s: %s" % (p, e))
    print(edits())
    print(kinds())
    print(floors())
    print(slopes())
    print(levels())
    print(mesh())
    print(village())
    print(sculpt())
    print(walking())
    print(props())
    print(tiled_maps())
    print(characters())
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
