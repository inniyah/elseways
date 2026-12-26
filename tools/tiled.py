"""Reading maps made with Tiled (https://www.mapeditor.org): the map, its
tilesets, its tile layers and its objects, from TMX/TSX (XML) or TMJ/TSJ
(JSON) files, into plain Python data. Nothing here knows about the game:
tiled_world.py turns a world map into a level.

    m = tiled.load("mundo.tmx")
    m.width, m.height, m.tilewidth, m.tileheight   # in tiles, in pixels
    m.properties                                   # {name: value}
    layer = m.layer("terreno")                     # a TileLayer or an ObjectLayer
    layer.tile(i, j)                               # a Tile (with .properties) or None
    for o in m.layer("caminos").objects:           # Objects
        o.kind, o.name, o.properties, o.shape, o.points()

Object shapes: "rectangle", "ellipse", "point", "polyline", "polygon".
points() gives an object's points in map pixels (x right, y down, as in
Tiled): the corners of a rectangle, the points of a polyline or polygon,
the middle of an ellipse, the point itself.
"""

import base64
import gzip
import json
import os
import struct
import xml.etree.ElementTree as ET
import zlib

FLIPS = 0xE0000000  # the flip flags in the top bits of a tile's gid


class TiledError(Exception):
    pass


def _value(kind, text):
    if kind == "int":
        return int(float(text))
    if kind == "float":
        return float(text)
    if kind == "bool":
        return str(text).lower() in ("true", "1")
    return text  # string, file, color, object, class: as text


def _xmlprops(elem, base):
    props = {}
    pe = elem.find("properties")
    if pe is not None:
        for p in pe.findall("property"):
            text = p.get("value")
            if text is None:
                text = p.text or ""
            kind = p.get("type", "string")
            v = _value(kind, text)
            if kind == "file" and v:
                v = os.path.normpath(os.path.join(base, v))
            props[p.get("name")] = v
    return props


def _jsonprops(obj, base):
    props = {}
    for p in obj.get("properties", []) or []:
        kind = p.get("type", "string")
        v = p.get("value")
        if kind != "class":
            v = _value(kind, v) if not isinstance(v, (int, float, bool)) else v
        if kind == "file" and v:
            v = os.path.normpath(os.path.join(base, v))
        props[p["name"]] = v
    return props


class Tile:
    def __init__(self, tileset, id, properties, kind=""):
        self.tileset = tileset
        self.id = id
        self.properties = properties
        self.kind = kind

    def get(self, name, default=None):
        return self.properties.get(name, default)


class Tileset:
    def __init__(self, name, firstgid, tilecount):
        self.name = name
        self.firstgid = firstgid
        self.tilecount = tilecount
        self.tiles = {}  # id: Tile, for those with properties or a type

    def tile(self, id):
        return self.tiles.get(id) or Tile(self, id, {})


class TileLayer:
    def __init__(self, name, width, height, gids, properties, owner):
        self.name = name
        self.width = width
        self.height = height
        self.gids = gids  # width * height, row by row from the top
        self.properties = properties
        self.owner = owner

    def gid(self, i, j):
        if 0 <= i < self.width and 0 <= j < self.height:
            return self.gids[j * self.width + i] & ~FLIPS
        return 0

    def tile(self, i, j):
        """The tile at column i, row j (from the top), or None where empty."""
        return self.owner.tilebygid(self.gid(i, j))

    def turn(self, i, j, v):
        """Where the vector v of the tile's picture (x right, y down) points
        as the tile is flipped and turned at column i, row j: Tiled flips
        across the diagonal first, then left to right, then top to bottom."""
        f = self.gids[j * self.width + i] & FLIPS if 0 <= i < self.width and 0 <= j < self.height else 0
        x, y = v
        if f & 0x20000000:
            x, y = y, x
        if f & 0x80000000:
            x = -x
        if f & 0x40000000:
            y = -y
        return x, y


class Object:
    def __init__(self, id, name, kind, x, y, width, height, rotation, shape, points, properties):
        self.id = id
        self.name = name or ""
        self.kind = kind or ""
        self.x, self.y = x, y
        self.width, self.height = width, height
        self.rotation = rotation
        self.shape = shape
        self._points = points  # relative to (x, y), for polylines and polygons
        self.properties = properties

    def get(self, name, default=None):
        return self.properties.get(name, default)

    def points(self):
        if self.shape in ("polyline", "polygon"):
            return [(self.x + px, self.y + py) for px, py in self._points]
        if self.shape == "rectangle":
            return [(self.x, self.y), (self.x + self.width, self.y),
                    (self.x + self.width, self.y + self.height), (self.x, self.y + self.height)]
        if self.shape == "ellipse":
            return [(self.x + self.width / 2.0, self.y + self.height / 2.0)]
        return [(self.x, self.y)]

    def middle(self):
        if self.shape in ("rectangle", "ellipse"):
            return (self.x + self.width / 2.0, self.y + self.height / 2.0)
        pts = self.points()
        return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


class ObjectLayer:
    def __init__(self, name, objects, properties):
        self.name = name
        self.objects = objects
        self.properties = properties


class Map:
    def __init__(self, path):
        self.path = path
        self.width = self.height = 0
        self.tilewidth = self.tileheight = 0
        self.properties = {}
        self.tilesets = []
        self.layers = []

    def tilebygid(self, gid):
        gid &= ~FLIPS
        if not gid:
            return None
        for ts in reversed(self.tilesets):
            if gid >= ts.firstgid:
                return ts.tile(gid - ts.firstgid)
        return None

    def layer(self, name):
        for l in self.layers:
            if l.name.lower() == name.lower():
                return l
        return None

    def get(self, name, default=None):
        return self.properties.get(name, default)


def _decode(text, encoding, compression, count):
    if encoding == "csv" or encoding is None and "," in (text or ""):
        return [int(v) for v in text.replace("\n", "").split(",") if v.strip()]
    if encoding == "base64":
        raw = base64.b64decode(text.strip())
        if compression == "zlib":
            raw = zlib.decompress(raw)
        elif compression == "gzip":
            raw = gzip.decompress(raw)
        elif compression:
            raise TiledError("tile data compressed with %s: save it as CSV, base64 or zlib" % compression)
        return list(struct.unpack("<%dI" % (len(raw) // 4), raw))
    if encoding is None:  # XML <tile gid=...> elements
        return None
    raise TiledError("unknown tile data encoding %r" % encoding)


def _xmltileset(elem, firstgid, base):
    ts = Tileset(elem.get("name", ""), firstgid, int(elem.get("tilecount", 0)))
    for t in elem.findall("tile"):
        tid = int(t.get("id"))
        ts.tiles[tid] = Tile(ts, tid, _xmlprops(t, base), t.get("type") or t.get("class") or "")
    return ts


def _jsontileset(obj, firstgid, base):
    ts = Tileset(obj.get("name", ""), firstgid, int(obj.get("tilecount", 0)))
    for t in obj.get("tiles", []) or []:
        tid = int(t["id"])
        ts.tiles[tid] = Tile(ts, tid, _jsonprops(t, base), t.get("type") or t.get("class") or "")
    return ts


def _loadtileset(path, firstgid):
    base = os.path.dirname(path)
    if path.lower().endswith((".tsj", ".json")):
        with open(path) as f:
            return _jsontileset(json.load(f), firstgid, base)
    return _xmltileset(ET.parse(path).getroot(), firstgid, base)


def _loadxml(path):
    base = os.path.dirname(os.path.abspath(path))
    root = ET.parse(path).getroot()
    if root.tag != "map":
        raise TiledError("%s is not a Tiled map" % path)
    m = Map(path)
    m.width, m.height = int(root.get("width")), int(root.get("height"))
    m.tilewidth, m.tileheight = int(root.get("tilewidth")), int(root.get("tileheight"))
    if root.get("orientation", "orthogonal") != "orthogonal":
        raise TiledError("%s: only orthogonal maps" % path)
    if root.get("infinite") == "1":
        raise TiledError("%s: an infinite map; make it fixed size (Map > Map Properties)" % path)
    m.properties = _xmlprops(root, base)
    for t in root.findall("tileset"):
        firstgid = int(t.get("firstgid"))
        if t.get("source"):
            m.tilesets.append(_loadtileset(os.path.join(base, t.get("source")), firstgid))
        else:
            m.tilesets.append(_xmltileset(t, firstgid, base))
    m.tilesets.sort(key=lambda ts: ts.firstgid)

    def walk(parent):
        for e in parent:
            if e.tag == "layer":
                w, h = int(e.get("width")), int(e.get("height"))
                d = e.find("data")
                gids = _decode(d.text, d.get("encoding"), d.get("compression"), w * h)
                if gids is None:
                    gids = [int(t.get("gid", 0)) for t in d.findall("tile")]
                m.layers.append(TileLayer(e.get("name", ""), w, h, gids, _xmlprops(e, base), m))
            elif e.tag == "objectgroup":
                objs = []
                for o in e.findall("object"):
                    shape, pts = "rectangle", []
                    if o.find("ellipse") is not None:
                        shape = "ellipse"
                    elif o.find("point") is not None:
                        shape = "point"
                    else:
                        for kind in ("polyline", "polygon"):
                            pe = o.find(kind)
                            if pe is not None:
                                shape = kind
                                pts = [tuple(float(v) for v in p.split(",")) for p in pe.get("points").split()]
                    if shape == "rectangle" and not o.get("width") and not o.get("height"):
                        shape = "point"
                    objs.append(Object(int(o.get("id", 0)), o.get("name"), o.get("type") or o.get("class"),
                                       float(o.get("x", 0)), float(o.get("y", 0)),
                                       float(o.get("width", 0)), float(o.get("height", 0)),
                                       float(o.get("rotation", 0)), shape, pts, _xmlprops(o, base)))
                m.layers.append(ObjectLayer(e.get("name", ""), objs, _xmlprops(e, base)))
            elif e.tag == "group":
                walk(e)
    walk(root)
    return m


def _loadjson(path):
    base = os.path.dirname(os.path.abspath(path))
    with open(path) as f:
        root = json.load(f)
    if root.get("type") != "map":
        raise TiledError("%s is not a Tiled map" % path)
    m = Map(path)
    m.width, m.height = int(root["width"]), int(root["height"])
    m.tilewidth, m.tileheight = int(root["tilewidth"]), int(root["tileheight"])
    if root.get("orientation", "orthogonal") != "orthogonal":
        raise TiledError("%s: only orthogonal maps" % path)
    if root.get("infinite"):
        raise TiledError("%s: an infinite map; make it fixed size (Map > Map Properties)" % path)
    m.properties = _jsonprops(root, base)
    for t in root.get("tilesets", []):
        if "source" in t:
            m.tilesets.append(_loadtileset(os.path.join(base, t["source"]), int(t["firstgid"])))
        else:
            m.tilesets.append(_jsontileset(t, int(t["firstgid"]), base))
    m.tilesets.sort(key=lambda ts: ts.firstgid)

    def walk(layers):
        for e in layers:
            if e["type"] == "tilelayer":
                data = e["data"]
                if isinstance(data, str):
                    data = _decode(data, e.get("encoding", "base64"), e.get("compression"), e["width"] * e["height"])
                m.layers.append(TileLayer(e.get("name", ""), e["width"], e["height"], data, _jsonprops(e, base), m))
            elif e["type"] == "objectgroup":
                objs = []
                for o in e.get("objects", []):
                    shape, pts = "rectangle", []
                    if o.get("ellipse"):
                        shape = "ellipse"
                    elif o.get("point"):
                        shape = "point"
                    elif "polyline" in o:
                        shape, pts = "polyline", [(p["x"], p["y"]) for p in o["polyline"]]
                    elif "polygon" in o:
                        shape, pts = "polygon", [(p["x"], p["y"]) for p in o["polygon"]]
                    objs.append(Object(o.get("id", 0), o.get("name"), o.get("type") or o.get("class"),
                                       float(o.get("x", 0)), float(o.get("y", 0)),
                                       float(o.get("width", 0)), float(o.get("height", 0)),
                                       float(o.get("rotation", 0)), shape, pts, _jsonprops(o, base)))
                m.layers.append(ObjectLayer(e.get("name", ""), objs, _jsonprops(e, base)))
            elif e["type"] == "group":
                walk(e.get("layers", []))
    walk(root.get("layers", []))
    return m


def load(path):
    """A Tiled map from a .tmx or .tmj file."""
    if path.lower().endswith((".tmj", ".json")):
        return _loadjson(path)
    return _loadxml(path)
