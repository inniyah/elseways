"""Named materials for maps made from Python, from a set of them: a file
config/materials/SET.cfg, all with the same names, so that a map asks for
"stone" and gets the stone of its set. elseways (the game's) by default;
legacy has the textures that came with Lamiae.

    materials.use("legacy")               # the set, for what follows

    import materials
    pal = materials.Palette(art)          # art: the map's art config so far
    STONE = pal("stone")                 # the texture slot it gets
    m.fill(lo, hi, tex=(pal("brick"), pal("cobbles")))
    art += pal.cfg()                      # the lines that make those slots

The slots come after the art config's own (one per "texture 0" line), in the
order they are first asked for. materials.names() lists them all, with what
each is; materials.info(name) tells whether it is see-through (alpha: its
cubes need ewsmap.MAT_ALPHA) or glows; materials.textures(name) gives its
colour and normal maps, for what isn't cubes (the ground's mesh).
"""

import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SETS = os.path.join(HERE, "..", "config", "materials")
DEFAULT = "elseways"

_set = DEFAULT
_cache = {}


def sets():
    """The sets there are."""
    return sorted(f[:-4] for f in os.listdir(SETS) if f.endswith(".cfg"))


def use(name=None):
    """Makes NAME the set (DEFAULT if empty); ValueError if there's none."""
    global _set
    name = (name or DEFAULT).strip().lower()
    if name not in sets():
        raise ValueError("no material set %r (config/materials has: %s)" % (name, ", ".join(sets())))
    _set = name


def current():
    return _set


def source():
    """The set's file, as the engine execs it."""
    return "config/materials/%s.cfg" % _set


def _load():
    if _set not in _cache:
        mats = {}
        about, name, body = "", None, []
        for line in open(os.path.join(SETS, _set + ".cfg")):
            if name is None:
                m = re.match(r"\s*// *(\w+): *(.*)", line)
                if m:
                    about = m.group(2).strip()
                    continue
                # the description going on in the comment lines after it
                m = re.match(r"\s*//(.*)", line)
                if m and about and m.group(1).strip():
                    about += " " + m.group(1).strip()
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
        _cache[_set] = mats
    return _cache[_set]


def names():
    """{name: what it is} of every material."""
    return {n: m["about"] for n, m in _load().items()}


def info(name):
    mats = _load()
    if name not in mats:
        raise KeyError("no material %r (%s has: %s)" % (name, source(), ", ".join(sorted(mats))))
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

    def layered(self, top, under):
        """A slot of material top with under as its layer (texlayer): where
        the map's blend map says so, under shows through it."""
        self(under)
        info(top)
        key = top + ">" + under
        if key not in self.used:
            self.used.append(key)
        return self.first + self.used.index(key)

    def alpha(self, name):
        return info(name)["alpha"]

    def cfg(self):
        if not self.used:
            return ""
        # and matslot_<name>: the slot it is in, for scripts (texparam)
        return ("\n// named materials (%s), from slot %d\n" % (source(), self.first)
                + 'exec "%s"\n' % source()
                + "".join(("mat_%s; matslot_%s = %d\n" % (n, n, self.first + i)) if ">" not in n else
                          ("mat_%s; texlayer %d\n" % (n.split(">")[0], self.first + self.used.index(n.split(">")[1])))
                          for i, n in enumerate(self.used))
                # aliases outlive the map: those of materials this map hasn't
                # are emptied, so that scripts don't touch another's slot
                + "".join('matslot_%s = ""\n' % n for n in names() if n not in self.used))
