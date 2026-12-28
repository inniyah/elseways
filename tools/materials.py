"""Named materials (config/materials.cfg) for maps made from Python.

    import materials
    pal = materials.Palette(art)          # art: the map's art config so far
    STONE = pal("piedra")                 # the texture slot it gets
    m.fill(lo, hi, tex=(pal("ladrillo"), pal("adoquin")))
    art += pal.cfg()                      # the lines that make those slots

The slots come after the art config's own (one per "texture 0" line), in the
order they are first asked for. materials.names() lists them all, with what
each is; materials.info(name) tells whether it is see-through (alpha: its
cubes need harmosmap.MAT_ALPHA) or glows; materials.textures(name) gives its
colour and normal maps, for what isn't cubes (the ground's mesh).
"""

import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(HERE, "..", "config", "materials.cfg")

_cache = None


def _load():
    global _cache
    if _cache is None:
        mats = {}
        about, name, body = "", None, []
        for line in open(CFG):
            if name is None:
                m = re.match(r"\s*// *(\w+): *(.*)", line)
                if m:
                    about = m.group(2).strip()
                    continue
                m = re.match(r"\s*mat_(\w+) *= *\[", line)
                if m:
                    name, body = m.group(1), []
                elif line.strip():
                    about = ""
                continue
            if line.strip() == "]":
                text = "".join(body)
                shader = re.search(r"setshader +(\w+)", text)
                tex = dict(re.findall(r'texture +(\w) +"(?:<[^>]*>)?([^"]+)"', text))
                mats[name] = {"about": about, "alpha": "texalpha" in text,
                              "glow": bool(shader and "glow" in shader.group(1)), "textures": tex}
                about, name = "", None
            else:
                body.append(line)
        _cache = mats
    return _cache


def names():
    """{name: what it is} of every material."""
    return {n: m["about"] for n, m in _load().items()}


def info(name):
    mats = _load()
    if name not in mats:
        raise KeyError("no material %r (config/materials.cfg has: %s)" % (name, ", ".join(sorted(mats))))
    return mats[name]


def textures(name):
    """Its colour and normal maps, as media paths (textures/...)."""
    t = info(name)["textures"]
    return t.get("0") or t.get("c"), t.get("n")


def slots_in(art):
    """How many texture slots an art config makes."""
    return len(re.findall(r'^\s*texture\s+(?:0|c|"0"|"c")\s', art, re.M))


class Palette:
    def __init__(self, art=""):
        self.first = slots_in(art)
        self.used = []

    def __call__(self, name):
        info(name)
        if name not in self.used:
            self.used.append(name)
        return self.first + self.used.index(name)

    def alpha(self, name):
        return info(name)["alpha"]

    def cfg(self):
        if not self.used:
            return ""
        # and matslot_<name>: the slot it is in, for scripts (texparam)
        return ("\n// named materials (config/materials.cfg), from slot %d\n" % self.first
                + 'exec "config/materials.cfg"\n'
                + "".join("mat_%s; matslot_%s = %d\n" % (n, n, self.first + i) for i, n in enumerate(self.used))
                # aliases outlive the map: those of materials this map hasn't
                # are emptied, so that scripts don't touch another's slot
                + "".join('matslot_%s = ""\n' % n for n in names() if n not in self.used))
