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
      model: elseways/characters/NAME   # under media/models (by default)
      scale: 10                       # units of the game in a metre
      yaw: 0                          # turned so that it faces forward (autorig's do)
      colour: "#B08060"               # one colour all over, for a mesh with no UVs
      colours:                        # or one for each part of the body (PARTS)
        skin: "#C8946A"
        shirt: "#7A8C6A"
        trousers: "#5A4A3A"
        shoes: "#3A2E26"
      parts: {neck: shirt}            # a joint in another part than PARTS says
      texture: path.png               # for a mesh with UVs and no material's own
      spec: 0                         # how much it shines (percent; 0: matte)
      gloss: 0                        # and how sharp the shine is (0, 1, 2)

A mesh with UVs (vt in the OBJ) keeps them: each of its materials (usemtl,
its .mtl's map_Kd, or Kd as a colour) is a mesh of the IQM with its own
texture, copied next to it.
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
# give way to walking (-3, -1), walking to being hurt and striking (1).
# One that goes over the ground (a clip with a _root_motion twin: walking,
# running) goes as far as the character does, and of several for one name
# the engine plays the one nearest its pace: walking, walking briskly,
# jogging, running or sprinting. Of several clips for one (a tuple), the
# first the character has: the motion capture's (CMU_, tools/autorig/
# animations/cmu), else Quaternius's, stiffer.
HUMANOID = [
    ("idle", "Idle_Loop", None, 0, -3),
    ("forward", ("CMU_Walk_Loop", "Walk_Loop"), None, 0, 0),
    ("forward", "CMU_Walk_Brisk_Loop", None, 0, 0),
    ("forward", "CMU_Jog_Light_Loop", None, 0, 0),
    ("forward", "CMU_Jog_Steady_Loop", None, 0, 0),
    ("forward", ("CMU_Run_Loop", "Jog_Fwd_Loop"), None, 0, 0),
    ("forward", "Sprint_Loop", None, 0, 0),
    ("backward", ("CMU_Walk_Loop", "Walk_Loop"), None, 0, 0),
    ("backward", "CMU_Walk_Brisk_Loop", None, 0, 0),
    ("backward", "CMU_Jog_Light_Loop", None, 0, 0),
    ("backward", "CMU_Jog_Steady_Loop", None, 0, 0),
    ("backward", ("CMU_Run_Loop", "Jog_Fwd_Loop"), None, 0, 0),
    ("backward", "Sprint_Loop", None, 0, 0),
    ("left", ("CMU_Walk_Loop", "Walk_Loop"), None, 0, 0),
    ("left", "CMU_Walk_Brisk_Loop", None, 0, 0),
    ("left", "CMU_Jog_Light_Loop", None, 0, 0),
    ("left", "CMU_Jog_Steady_Loop", None, 0, 0),
    ("left", ("CMU_Run_Loop", "Jog_Fwd_Loop"), None, 0, 0),
    ("left", "Sprint_Loop", None, 0, 0),
    ("right", ("CMU_Walk_Loop", "Walk_Loop"), None, 0, 0),
    ("right", "CMU_Walk_Brisk_Loop", None, 0, 0),
    ("right", "CMU_Jog_Light_Loop", None, 0, 0),
    ("right", "CMU_Jog_Steady_Loop", None, 0, 0),
    ("right", ("CMU_Run_Loop", "Jog_Fwd_Loop"), None, 0, 0),
    ("right", "Sprint_Loop", None, 0, 0),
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
    # (a character with nothing in hand holds "melee" all the same
    # (src/rpggame/rpgchar.cpp): standing as it stands, not on guard)
    ("melee hold", "Idle_Loop", None, 0, -1),
    ("melee strike", "Sword_Attack", None, 0, 1),
    ("melee charge", "Idle_Loop", None, 0, -1),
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


LEVEL_TAGS = ("tag_rhand", "tag_lhand", "tag_head")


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


# What each part of the body is dressed in, for a mesh with no UVs of its
# own: the joint that moves most of a face says which (autorig's humanoid
# template's names), and the part's colour, engine.colours, paints it
PARTS = {
    "skin": ("head", "neck", "lwrist", "rwrist", "lhand", "rhand"),
    "shirt": ("shoulders", "back", "lshoulder", "rshoulder", "lelbow", "relbow"),
    "trousers": ("hips", "lthigh", "rthigh", "lknee", "rknee"),
    "shoes": ("lankle", "rankle", "lfoot", "rfoot"),
}
PART_COLOURS = {"skin": "#C8946A", "shirt": "#7A8C6A", "trousers": "#5A4A3A", "shoes": "#3A2E26", "body": "#B08060"}


def qmul(p, o):
    px, py, pz, pw = p
    ox, oy, oz, ow = o
    return (pw * ox + px * ow + py * oz - pz * oy, pw * oy - px * oz + py * ow + pz * ox,
            pw * oz + px * oy - py * ox + pz * ow, pw * ow - px * ox - py * oy - pz * oz)


def level_tag(got, bone, pose="Idle_Loop"):
    """The turn (iqmtag's rx ry rz, in degrees) that undoes the joint's own,
    as the engine has it standing still (src/engine/iqm.h: y mirrored) in
    the pose it stands still in (its idle animation's first frame, or its
    rest), so that what it holds hangs upright and faces where the
    character faces, and then moves with the hand"""
    import math
    names, parents = got["joints"], got["parents"]
    rest = got.get("first", {}).get(pose) or got["rest"]
    j = names.index(bone)
    chain = []
    while j >= 0:
        chain.append(j)
        j = parents[j]
    q = (0.0, 0.0, 0.0, 1.0)
    for j in reversed(chain):
        x, y, z, w = rest[j]
        q = qmul(q, (-x, y, -z, w))
    x, y, z, w = -q[0], -q[1], -q[2], q[3]   # its inverse
    # as iqmtag builds it: turned about z, then y, then x (rz ry rx)
    r20 = 2 * (x * z - w * y)
    r21 = 2 * (y * z + w * x)
    r22 = 1 - 2 * (x * x + y * y)
    r10 = 2 * (x * y + w * z)
    r00 = 1 - 2 * (y * y + z * z)
    ry = math.degrees(math.asin(max(-1.0, min(1.0, -r20))))
    rx = math.degrees(math.atan2(r21, r22))
    rz = math.degrees(math.atan2(r10, r00))
    return rx, ry, rz


def read_obj(path):
    """The OBJ's faces, fan-triangulated as autorig reads them: each
    triangle's vertices (the file's numbering), UVs (or None) and material."""
    nv, uvs, tris, mat, mtllibs = 0, [], [], None, []
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            parts = line.split()
            if not parts:
                continue
            if parts[0] == "v":
                nv += 1
            elif parts[0] == "vt":
                uvs.append([float(x) for x in parts[1:3]])
            elif parts[0] == "usemtl":
                mat = " ".join(parts[1:])
            elif parts[0] == "mtllib":
                mtllibs.append(" ".join(parts[1:]))
            elif parts[0] == "f":
                vi, ti = [], []
                for tok in parts[1:]:
                    f = tok.split("/")
                    i = int(f[0])
                    vi.append(i - 1 if i > 0 else nv + i)
                    if len(f) > 1 and f[1]:
                        j = int(f[1])
                        ti.append(j - 1 if j > 0 else len(uvs) + j)
                    else:
                        ti.append(None)
                for k in range(1, len(vi) - 1):
                    c = (0, k, k + 1)
                    tris.append(([vi[x] for x in c], [ti[x] for x in c], mat))
    return uvs, tris, mtllibs


def read_mtl(path):
    """Each material's texture (map_Kd) and colour (Kd)."""
    mats, cur = {}, None
    if not os.path.exists(path):
        return mats
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            parts = line.split()
            if not parts:
                continue
            if parts[0] == "newmtl":
                cur = mats.setdefault(" ".join(parts[1:]), {})
            elif cur is not None and parts[0] == "map_Kd":
                cur["texture"] = parts[-1]
            elif cur is not None and parts[0] == "Kd":
                cur["colour"] = tuple(int(round(min(max(float(x), 0), 1) * 255)) for x in parts[1:4])
    return mats


def mesh_name(text):
    out = "".join(c if c.isalnum() or c in "_-" else "_" for c in str(text))
    return out or "body"


def surfaces(manifest, m, eng, mdir):
    """How the character is dressed: the OBJ's own UVs and materials (each
    a mesh with its texture, or its colour), or, with none, a colour for
    each part of the body (engine.colours, PARTS), or one all over
    (engine.colour). Gives glb_iqm's surfaces and the skins (mesh, file)."""
    import numpy as np
    uvs, tris, mtllibs = read_obj(m.mesh)
    # the GLB keeps the OBJ's vertices that faces use, in its order (autorig)
    used = np.unique(np.array([t[0] for t in tris], np.int64).ravel())
    remap = {int(v): k for k, v in enumerate(used)}
    here = os.path.dirname(os.path.abspath(m.mesh))
    textured = uvs and all(None not in t[1] for t in tris)
    skins = []

    def solid(path, rgb):
        png(path, rgb)
        return os.path.basename(path)

    if textured and not eng.get("colours"):
        mats = {}
        for lib in mtllibs:
            mats.update(read_mtl(os.path.join(here, lib)))
        groups = {}
        for t in tris:
            groups.setdefault(t[2], []).append(t)
        names = {}
        for mat, group in groups.items():
            mn = mesh_name(mat or "body")
            while mn in names.values():
                mn += "_"
            names[mat] = mn
            info = mats.get(mat, {})
            tex = info.get("texture") or (eng.get("texture") if len(groups) == 1 else None)
            if tex:
                src = os.path.join(os.path.dirname(os.path.abspath(manifest)) if tex == eng.get("texture") else here, tex)
                dst = os.path.join(mdir, mn + os.path.splitext(src)[1].lower())
                with open(src, "rb") as a, open(dst, "wb") as b:
                    b.write(a.read())
                skins.append((mn, os.path.basename(dst)))
            else:
                skins.append((mn, solid(os.path.join(mdir, mn + ".png"),
                                        info.get("colour") or colour(eng.get("colour", PART_COLOURS["body"])))))

        def make(names_, ji, jw):
            out = []
            for mat, group in groups.items():
                corners, verts, puv, ptris = {}, [], [], []
                for vi, ti, _ in group:
                    tri = []
                    for v, t in zip(vi, ti):
                        key = (v, t)
                        if key not in corners:
                            corners[key] = len(verts)
                            verts.append(remap[v])
                            u = uvs[t]
                            puv.append((u[0], 1.0 - u[1]))   # the OBJ's v goes up, the engine's down
                        tri.append(corners[key])
                    ptris.append(tri)
                out.append((names[mat], verts, puv, ptris))
            return out
        return make, skins

    # no UVs: a colour for each part, side by side in one small texture
    given = {str(k): v for k, v in (eng.get("colours") or {}).items()}
    if not given:
        rgb = colour(eng.get("colour", PART_COLOURS["body"]))
        return None, [("body", solid(os.path.join(mdir, "skin.png"), rgb))]
    order = list(PARTS) + ["body"]
    cols = [colour(given.get(p, PART_COLOURS[p])) for p in order]
    cell = 4
    raw = b"".join(b"\0" + b"".join(bytes(c) * cell for c in cols) for _ in range(cell))
    path = os.path.join(mdir, "skin.png")
    with open(path, "wb") as f:
        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", cell * len(cols), cell, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    skins.append(("body", "skin.png"))
    extra = {str(k): str(v) for k, v in (eng.get("parts") or {}).items()}   # joint: part

    def make(names_, ji, jw):
        part_of = {}
        for j, n in enumerate(names_):
            p = extra.get(n) or next((p for p, js in PARTS.items() if n in js), "body")
            part_of[j] = order.index(p)
        corners, verts, puv, ptris = {}, [], [], []
        for vi, _, _ in tris:
            g = [remap[v] for v in vi]
            # the joint that moves the face most
            score = {}
            for v in g:
                for k in range(4):
                    score[int(ji[v, k])] = score.get(int(ji[v, k]), 0) + float(jw[v, k])
            p = part_of.get(max(score, key=score.get), order.index("body"))
            u = ((p + 0.5) / len(order), 0.5)
            tri = []
            for v in g:
                key = (v, p)
                if key not in corners:
                    corners[key] = len(verts)
                    verts.append(v)
                    puv.append(u)
                tri.append(corners[key])
            ptris.append(tri)
        return [("body", verts, puv, ptris)]
    return make, skins


def ground_speeds(m, height):
    """How fast each clip with a _root_motion twin goes over the ground at its
    own rate, in the model's units a second: {clip: speed}."""
    from autorig import keyframes
    import math
    out = {}
    for name, path, _loop, _extras in m.animations():
        if not name.endswith("_root_motion") or not path.endswith(".yaml"):
            continue
        clip = keyframes.load_clip(path)
        d = clip.cycle_offset()
        if clip.duration <= 0 or not d.any():
            continue
        if clip.root_in_heights:
            d = d * height
        out[name[:-len("_root_motion")]] = math.hypot(d[0], d[2]) / clip.duration
    return out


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

    model = str(eng.get("model") or "elseways/characters/" + m.name)
    mdir = os.path.join(root, "media", "models", *model.split("/"))
    os.makedirs(mdir, exist_ok=True)
    scale = float(eng.get("scale", 10))
    # (what an earlier build left: textures of meshes it no longer has)
    for f in os.listdir(mdir):
        if os.path.splitext(f)[1].lower() in (".png", ".jpg", ".jpeg"):
            os.remove(os.path.join(mdir, f))
    make, skins = surfaces(manifest, m, eng, mdir)
    got = glb_iqm.convert(glb, os.path.join(mdir, m.name + ".iqm"), scale, make)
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
    for mn, fname in skins:
        cfg.append("iqmskin %s %s" % (mn, fname))
    # matte: the engine's models shine by default (100%), and a body of flat
    # colours with smooth normals shines all over like plastic
    cfg += ["mdlspec %g" % float(eng.get("spec", 0)), "mdlgloss %d" % int(eng.get("gloss", 0))]
    # what it holds and wears
    # (the hands and the head: level, for what is held and worn there)
    for tag, choices in TAGS:
        bone = next((b for b in choices if b in joints), None)
        if bone and tag in LEVEL_TAGS:
            cfg.append("iqmtag %s %s 0 0 0 %.2f %.2f %.2f" % ((bone, tag) + level_tag(got, bone)))
        elif bone:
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
        # (of several, the first it has: the motion capture's, else Quaternius's)
        clip = next((c for c in (clip if isinstance(clip, tuple) else (clip,)) if c in have), None)
        if gname not in named and clip:
            lines.append((gname, clip, fps, skip, prio))
    cfg.append("")
    # (the clips are made a metre to the unit, and so is the height of the
    # root's track; the IQM is scaled: the model's height)
    ground = ground_speeds(m, got["height"])
    for gname, clip, fps, skip, prio in lines:
        rate = fps if fps else have[clip][2]
        line = 'iqmanim "%s" %s.iqm:%s %g %d %d' % (gname, m.name, clip, rate, int(prio), int(skip))
        if clip in ground:
            # (faster than its own rate, it goes faster over the ground)
            line += " 0 %.2f" % (ground[clip] * rate / have[clip][2])
        cfg.append(line)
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
