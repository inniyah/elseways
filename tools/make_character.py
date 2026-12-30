#!/usr/bin/env python3
"""A character for the game from a mesh (OBJ) and autorig (tools/autorig: it
finds the skeleton, the weights, and moves it with animations made for its
template): the model the engine loads, an IQM and its iqm.cfg, under
media/models/.

    python3 tools/make_character.py tools/characters/NAME/character.yaml ROOT

ROOT is where it goes (the repository, or your home folder for the engine,
~/.harmos). The manifest is autorig's (tools/autorig/autorig/assetbuild.py:
mesh, rig: a saved .npz, or {template: ...} / {family: ...} to compute it,
height, animations, license, attribution), and engine: for the game:

    engine:
      model: harmos/characters/NAME   # under media/models (by default)
      scale: 10                       # units of the game in a metre
      yaw: 0                          # turned so that it faces forward (autorig's do)
      colour: "#B08060"               # one colour all over (no UVs yet)
      texture: path.png               # or a texture, by the model's UVs
      anims:                          # the game's names (src/rpggame/rpggame.h)
        idle: Idle_Loop               # an animation of the manifest
        forward: [Walk_Loop, 36]      # and its frames a second (its own)
        dead: [Death01, 30, -1]       # from its last frame (frames to skip,
                                      # back from the end if negative)
        pain: [Hit_Head, 30, 0, 1]    # and its priority (HUMANOID below)

The game's animations not given take autorig's humanoid ones (the
Quaternius clips) when the character has them. The hands, head and feet are
tags for what it holds and wears (tag_rhand...). The rig, when computed,
and the GLB are kept in a cache (~/.cache/harmos-characters), made again
only when what they come from changes.
"""

import argparse
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "autorig"))

import glb_iqm  # noqa: E402

# the game's animations from autorig's humanoid clips (Quaternius): name,
# clip, frames a second (None: its own), frames to skip, and priority. The
# engine plays what the character does (idle, an attack: the first) or how
# it moves (walking, jumping: the second), whichever has the higher
# priority (src/engine/animmodel.h): standing still and holding a weapon
# give way to walking (-3, -1), walking to being hurt and striking (1)
HUMANOID = [
    ("idle", "Idle_Loop", None, 0, -3),
    ("forward", "Walk_Loop", None, 0, 0),
    ("backward", "Walk_Loop", None, 0, 0),
    ("left", "Walk_Loop", None, 0, 0),
    ("right", "Walk_Loop", None, 0, 0),
    ("crouch", "Crouch_Idle_Loop", None, 0, 0),
    ("crouch forward", "Crouch_Fwd_Loop", None, 0, 0),
    ("crouch backward", "Crouch_Fwd_Loop", None, 0, 0),
    ("crouch left", "Crouch_Fwd_Loop", None, 0, 0),
    ("crouch right", "Crouch_Fwd_Loop", None, 0, 0),
    ("jump", "Jump_Loop", None, 0, 0),
    ("swim", "Swim_Fwd_Loop", None, 0, 0),
    ("sink", "Swim_Idle_Loop", None, 0, 0),
    ("pain", "Hit_Chest", None, 0, 1),
    ("pain", "Hit_Head", None, 0, 1),
    ("dying", "Death01", None, 0, 0),
    ("dead", "Death01", None, -1, 0),
    ("melee hold", "Sword_Idle", None, 0, -1),
    ("melee strike", "Sword_Attack", None, 0, 1),
    ("melee charge", "Sword_Idle", None, 0, -1),
    ("range hold", "Pistol_Idle_Loop", None, 0, -1),
    ("range strike", "Pistol_Shoot", None, 0, 1),
    ("range charge", "Pistol_Aim_Neutral", None, 0, -1),
    ("cast hold", "Spell_Simple_Idle_Loop", None, 0, -1),
    ("cast strike", "Spell_Simple_Shoot", None, 0, 1),
    ("cast charge", "Spell_Simple_Enter", None, 0, -1),
]

# the tags for what it holds and wears (src/rpggame/rpgchar.cpp), on the
# joints of autorig's templates that have them
TAGS = [("tag_rhand", ("rhand", "rwrist", "hand_r", "righthand")),
        ("tag_lhand", ("lhand", "lwrist", "hand_l", "lefthand")),
        ("tag_head", ("head",)),
        ("tag_torso", ("back", "spine", "chest", "shoulders")),
        ("tag_legs", ("hips", "pelvis")),
        ("tag_arms", ("rshoulder", "shoulder_r")),
        ("tag_feet", ("rfoot", "rankle", "foot_r")),
        ("tag_quiver", ("back", "spine", "shoulders"))]


def png(path, rgb, size=4):
    """A small PNG of one colour."""
    raw = b"".join(b"\0" + bytes(rgb) * size for _ in range(size))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def colour(text):
    t = str(text).strip().lstrip("#")
    if t.lower().startswith("0x"):
        t = t[2:]
    v = int(t, 16)
    return ((v >> 16) & 255, (v >> 8) & 255, v & 255)


def build(manifest, root, cache=None, out=print):
    from autorig import assetbuild as ab
    m = ab.Manifest(manifest)
    eng = m.engine
    cache = cache or os.path.join(os.path.expanduser("~"), ".cache", "harmos-characters")
    work = os.path.join(cache, m.name)
    os.makedirs(work, exist_ok=True)
    rig = m.rig_file
    if rig is None:
        rig = ab.cmd_rig(m, os.path.join(work, m.name))
    glb = os.path.join(work, m.name + ".glb")
    ab.cmd_pack(m, glb, rig)

    model = str(eng.get("model") or "harmos/characters/" + m.name)
    mdir = os.path.join(root, "media", "models", *model.split("/"))
    os.makedirs(mdir, exist_ok=True)
    scale = float(eng.get("scale", 10))
    got = glb_iqm.convert(glb, os.path.join(mdir, m.name + ".iqm"), scale)
    have = {a[0]: a for a in got["animations"]}
    joints = set(got["joints"])

    cfg = ["// %s: made by tools/make_character.py from %s (autorig); made again, it is replaced"
           % (m.name, os.path.relpath(manifest, os.path.dirname(HERE)).replace(os.sep, "/"))]
    if m.attribution:
        cfg.append("// %s" % m.attribution)
    if m.license:
        cfg.append("// license: %s" % m.license)
    cfg += ["", "iqmload %s.iqm" % m.name,
            "mdlyaw %g" % float(eng.get("yaw", 0)),
            "mdlbb %g %g .9" % (float(eng.get("radius", 3)), got["height"]),
            "mdlcolor -1"]
    if eng.get("texture"):
        tex = os.path.join(os.path.dirname(os.path.abspath(manifest)), str(eng["texture"]))
        dst = os.path.join(mdir, "skin" + os.path.splitext(tex)[1])
        with open(tex, "rb") as a, open(dst, "wb") as b:
            b.write(a.read())
    else:
        dst = os.path.join(mdir, "skin.png")
        png(dst, colour(eng.get("colour", "#B08060")))
    cfg.append("iqmskin body %s" % os.path.basename(dst))
    # what it holds and wears
    for tag, choices in TAGS:
        bone = next((b for b in choices if b in joints), None)
        if bone:
            cfg.append("iqmtag %s %s" % (bone, tag))
    # its animations, by the game's names
    given = eng.get("anims") or {}
    lines, named = [], set()
    for gname, spec in given.items():
        spec = spec if isinstance(spec, list) else [spec]
        clip, fps, skip = spec[0], (spec[1] if len(spec) > 1 else None), (spec[2] if len(spec) > 2 else 0)
        prio = spec[3] if len(spec) > 3 else next((h[4] for h in HUMANOID if h[0] == gname), 0)
        if clip not in have:
            raise SystemExit("%s: engine.anims.%s: no animation %s (it has %s)"
                             % (manifest, gname, clip, ", ".join(sorted(have))))
        lines.append((gname, clip, fps, skip, prio))
        named.add(gname)
    for gname, clip, fps, skip, prio in HUMANOID:
        if gname not in named and clip in have:
            lines.append((gname, clip, fps, skip, prio))
    cfg.append("")
    for gname, clip, fps, skip, prio in lines:
        rate = fps if fps else have[clip][2]
        cfg.append('iqmanim "%s" %s.iqm:%s %g %d %d' % (gname, m.name, clip, rate, int(prio), int(skip)))
    with open(os.path.join(mdir, "iqm.cfg"), "w") as f:
        f.write("\n".join(cfg) + "\n")
    out("wrote %s: %d joints, %d vertices, %d animations (%d for the game), %.1f high"
        % (os.path.join(mdir, m.name + ".iqm"), len(got["joints"]), got["vertices"], len(got["animations"]),
           len(lines), got["height"]))
    return model


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("manifest")
    ap.add_argument("root")
    ap.add_argument("--cache", help="where the rig and the GLB are kept (~/.cache/harmos-characters)")
    a = ap.parse_args(argv)
    build(a.manifest, a.root, a.cache)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
