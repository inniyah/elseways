#!/usr/bin/env python3
"""A rigged character in glTF (a .glb: one skinned mesh, its joints and its
animations, as tools/autorig writes it) made into the engine's IQM
(src/engine/iqm.h): the mesh, the skeleton in its rest pose, and each
animation as frames, sampled as the glTF has them.

glTF has +Y up and the character facing +Z, in metres; IQM, +Z up (the
engine's), in the game's units: turned a quarter about X and scaled by
units per metre. The engine turns it to face where its owner faces with the
model's mdlyaw (tools/make_character.py writes it).

    python3 tools/glb_iqm.py IN.glb OUT.iqm [--scale UNITS_PER_METRE]
"""

import argparse
import json
import math
import struct
import sys

import numpy as np

# glTF's accessors: component types and how many in each element
COMPONENT = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
COUNT = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

# the turn from glTF's axes to IQM's: (x, y, z) -> (x, -z, y), a quarter
# about X; as a quaternion (x, y, z, w)
TURN = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], dtype=np.float64)
TURNQ = np.array([math.sqrt(0.5), 0, 0, math.sqrt(0.5)])


def qmul(a, b):
    """Quaternions (x, y, z, w), each row of a by each of b."""
    ax, ay, az, aw = np.moveaxis(np.asarray(a, dtype=np.float64), -1, 0)
    bx, by, bz, bw = np.moveaxis(np.asarray(b, dtype=np.float64), -1, 0)
    return np.stack([aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw,
                     aw * bw - ax * bx - ay * by - az * bz], axis=-1)


def turnq(q):
    """A rotation in glTF's axes, in IQM's: TURN q TURN^-1."""
    inv = TURNQ * np.array([-1, -1, -1, 1])
    return qmul(qmul(TURNQ, q), inv)


class Glb:
    def __init__(self, path):
        data = open(path, "rb").read()
        magic, version, length = struct.unpack_from("<4sII", data, 0)
        if magic != b"glTF" or version != 2:
            raise ValueError("%s: not a glTF 2 binary" % path)
        off, self.json, self.bin = 12, None, b""
        while off < length:
            n, kind = struct.unpack_from("<II", data, off)
            chunk = data[off + 8: off + 8 + n]
            if kind == 0x4E4F534A:
                self.json = json.loads(chunk.decode("utf-8"))
            elif kind == 0x004E4942:
                self.bin = chunk
            off += 8 + n

    def accessor(self, i):
        a = self.json["accessors"][i]
        v = self.json["bufferViews"][a["bufferView"]]
        fmt, n = COMPONENT[a["componentType"]], COUNT[a["type"]]
        start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        size = struct.calcsize("<" + fmt)
        stride = v.get("byteStride", size * n)
        out = np.empty((a["count"], n), dtype=np.float64)
        for k in range(a["count"]):
            out[k] = struct.unpack_from("<%d%s" % (n, fmt), self.bin, start + k * stride)
        if a.get("normalized") and fmt in "BH":
            out /= 255.0 if fmt == "B" else 65535.0
        return out


def convert(src, dst, scale, surfaces=None):
    """The GLB src as the IQM dst. surfaces, if given, makes the mesh's
    surfaces from its vertices: surfaces(joints' names, joints, weights)
    gives a list of (mesh name, vertices: the GLB's they are, uv: theirs,
    triangles: in them), each a mesh of the IQM with its own skin; else
    the GLB's one mesh is "body", with its own UVs if it has them."""
    g = Glb(src)
    js = g.json
    nodes = js["nodes"]
    skin = js["skins"][0]
    joints = skin["joints"]
    order = {n: i for i, n in enumerate(joints)}
    parent = [-1] * len(joints)
    for i, n in enumerate(joints):
        for c in nodes[n].get("children", []):
            if c in order:
                parent[order[c]] = i
    if any(p >= i for i, p in enumerate(parent)):
        raise ValueError("%s: a joint before its parent" % src)
    rest_t = np.array([nodes[n].get("translation", [0, 0, 0]) for n in joints], dtype=np.float64)
    rest_r = np.array([nodes[n].get("rotation", [0, 0, 0, 1]) for n in joints], dtype=np.float64)

    # the mesh: its one primitive
    mesh = next(n for n in nodes if "mesh" in n and "skin" in n)
    prim = js["meshes"][mesh["mesh"]]["primitives"][0]
    at = prim["attributes"]
    pos = g.accessor(at["POSITION"]) @ TURN.T * scale
    norm = g.accessor(at["NORMAL"]) @ TURN.T if "NORMAL" in at else None
    uv = g.accessor(at["TEXCOORD_0"]) if "TEXCOORD_0" in at else None
    ji = g.accessor(at["JOINTS_0"]).astype(int)
    jw = g.accessor(at["WEIGHTS_0"])
    tris = g.accessor(prim["indices"]).astype(np.uint32).reshape(-1, 3)
    names = [nodes[n].get("name", "joint%d" % i) for i, n in enumerate(joints)]
    # the surfaces: the GLB's vertices again, once for each UV they have
    meshes = [("body", 0, len(pos), 0, len(tris))]
    if surfaces is not None:
        parts = surfaces(names, ji, jw)
        meshes, vs, uvs, ts, nv0, nt0 = [], [], [], [], 0, 0
        for mname, verts, puv, ptris in parts:
            verts, ptris = np.asarray(verts, int), np.asarray(ptris, int).reshape(-1, 3)
            meshes.append((mname, nv0, len(verts), nt0, len(ptris)))
            vs.append(verts)
            uvs.append(np.asarray(puv, np.float64).reshape(-1, 2))
            ts.append(ptris + nv0)
            nv0 += len(verts)
            nt0 += len(ptris)
        sel = np.concatenate(vs)
        pos, ji, jw = pos[sel], ji[sel], jw[sel]
        norm = norm[sel] if norm is not None else None
        uv = np.concatenate(uvs)
        tris = np.concatenate(ts).astype(np.uint32)
    if len(pos) > 0x10000:
        raise ValueError("%s: %d vertices; the engine takes 65536 in a mesh" % (src, len(pos)))
    # weights in bytes, adding up to 255
    jw = jw / np.maximum(jw.sum(1, keepdims=True), 1e-9)
    wb = np.floor(jw * 255 + 0.5).astype(int)
    for k in range(len(wb)):
        d = 255 - wb[k].sum()
        wb[k, int(np.argmax(wb[k]))] += d
    wb = np.clip(wb, 0, 255)

    # the animations: each frame's local translation and rotation of each joint
    anims = []
    for a in js.get("animations", []):
        t_ch, r_ch, times = {}, {}, None
        for ch in a["channels"]:
            node = ch["target"].get("node")
            if node not in order:
                continue
            smp = a["samplers"][ch["sampler"]]
            tt = g.accessor(smp["input"])[:, 0]
            vals = g.accessor(smp["output"])
            times = tt if times is None or len(tt) > len(times) else times
            (t_ch if ch["target"]["path"] == "translation" else r_ch if ch["target"]["path"] == "rotation" else {})[order[node]] = (tt, vals)
        if times is None:
            continue
        nf = len(times)
        T = np.repeat(rest_t[None], nf, 0)
        Q = np.repeat(rest_r[None], nf, 0)

        def sample(tt, vals, rot):
            if len(tt) == nf and np.allclose(tt, times):
                return vals
            out = np.empty((nf, vals.shape[1]))
            for c in range(vals.shape[1]):
                out[:, c] = np.interp(times, tt, vals[:, c])
            if rot:
                out /= np.linalg.norm(out, axis=1, keepdims=True)
            return out
        for j, (tt, vals) in t_ch.items():
            T[:, j] = sample(tt, vals, False)
        for j, (tt, vals) in r_ch.items():
            Q[:, j] = sample(tt, vals, True)
        ex = a.get("extras", {})
        rate = (nf - 1) / max(float(times[-1] - times[0]), 1e-6) if nf > 1 else 30.0
        anims.append((a.get("name", "anim%d" % len(anims)), T, Q, rate, bool(ex.get("loop", False))))

    rest_t2 = rest_t @ TURN.T * scale
    rest_r2 = turnq(rest_r)

    # the text: names
    text = bytearray(b"\0")

    def name(s):
        nonlocal text
        o = len(text)
        text += s.encode("utf-8") + b"\0"
        return o
    jn = [name(n) for n in names]
    mesh_names = [(name(mn), name(mn)) for mn, _, _, _, _ in meshes]
    an = [name(a[0]) for a in anims]

    # the frames: each joint's channels over all the animations
    frames_t = [a[1] @ TURN.T * scale for a in anims]
    frames_q = [turnq(a[2]) for a in anims]
    for fq in frames_q:
        # the shortest way from each frame to the next (no flips)
        for f in range(1, len(fq)):
            flip = (fq[f] * fq[f - 1]).sum(-1) < 0
            fq[f][flip] *= -1
    nj = len(joints)
    poses, channels = [], []
    allt = np.concatenate(frames_t) if anims else rest_t2[None]
    allq = np.concatenate(frames_q) if anims else rest_r2[None]
    for j in range(nj):
        chans = np.concatenate([allt[:, j], allq[:, j], np.ones((len(allt), 3))], axis=1)   # 10 channels
        lo, hi = chans.min(0), chans.max(0)
        mask, offs, scales = 0, lo.copy(), np.zeros(10)
        for c in range(10):
            if hi[c] - lo[c] > 1e-6:
                mask |= 1 << c
                scales[c] = (hi[c] - lo[c]) / 65535.0
        poses.append((parent[j], mask, offs, scales))
        channels.append(chans)
    numchan = sum(bin(p[1]).count("1") for p in poses)
    framedata = bytearray()
    for f in range(len(allt)):
        for j, (par, mask, offs, scales) in enumerate(poses):
            for c in range(10):
                if mask & (1 << c):
                    framedata += struct.pack("<H", int(round((channels[j][f, c] - offs[c]) / scales[c])))

    # the file
    out = bytearray(124)
    def place(blob):
        nonlocal out
        while len(out) % 4:
            out += b"\0"
        o = len(out)
        out += blob
        return o
    ofs_text = place(bytes(text))
    nv = len(pos)
    arrays = [(0, 7, 3, pos.astype("<f4").tobytes())]
    if norm is not None:
        arrays.append((2, 7, 3, norm.astype("<f4").tobytes()))
    if uv is not None:
        arrays.append((1, 7, 2, uv.astype("<f4").tobytes()))
    arrays.append((4, 1, 4, np.clip(ji, 0, 255).astype("u1").tobytes()))
    arrays.append((5, 1, 4, wb.astype("u1").tobytes()))
    va = bytearray()
    placed = []
    for kind, fmt, size, blob in arrays:
        placed.append((kind, fmt, size, place(blob)))
    ofs_vertexarrays = place(b"".join(struct.pack("<5I", k, 0, f, s, o) for k, f, s, o in placed))
    # the other way round: the engine mirrors the model (y, src/engine/iqm.h),
    # which turns its faces inside out; so the faces seen are the front ones
    # (a cut view draws the back ones black, as sections)
    ofs_triangles = place(tris[:, ::-1].astype("<u4").tobytes())
    ofs_meshes = place(b"".join(struct.pack("<6I", mesh_names[k][0], mesh_names[k][1], v0, vn, t0, tn)
                                for k, (_, v0, vn, t0, tn) in enumerate(meshes)))
    ofs_joints = place(b"".join(struct.pack("<Ii3f4f3f", jn[j], parent[j], *rest_t2[j], *rest_r2[j], 1, 1, 1)
                                for j in range(nj)))
    ofs_poses = place(b"".join(struct.pack("<iI10f10f", p[0], p[1], *p[2], *p[3]) for p in poses))
    first, ab = 0, bytearray()
    for k, (nm, T, Q, rate, loop) in enumerate(anims):
        ab += struct.pack("<3IfI", an[k], first, len(T), rate, 1 if loop else 0)
        first += len(T)
    ofs_anims = place(bytes(ab))
    ofs_frames = place(bytes(framedata))
    header = struct.pack("<16s27I", b"INTERQUAKEMODEL\0", 2, len(out), 0,
                         len(text), ofs_text, len(meshes), ofs_meshes, len(placed), nv, ofs_vertexarrays,
                         len(tris), ofs_triangles, 0, nj, ofs_joints, nj, ofs_poses,
                         len(anims), ofs_anims, len(allt) if anims else 0, numchan, ofs_frames, 0, 0, 0, 0, 0)
    out[:124] = header
    with open(dst, "wb") as f:
        f.write(out)
    return {"joints": names, "vertices": nv, "triangles": len(tris), "meshes": [mm[0] for mm in meshes],
            "parents": list(parent), "rest": [tuple(map(float, q)) for q in rest_r2],
            "first": {a[0]: [tuple(map(float, q)) for q in frames_q[k][0]] for k, a in enumerate(anims)},
            "animations": [(a[0], len(a[1]), a[3], a[4]) for a in anims],
            "height": float(pos[:, 2].max() - pos[:, 2].min())}


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("glb")
    ap.add_argument("iqm")
    ap.add_argument("--scale", type=float, default=10.0, help="units of the game in a metre (10)")
    a = ap.parse_args(argv)
    got = convert(a.glb, a.iqm, a.scale)
    print("wrote %s: %d joints, %d vertices, %d triangles, %d animations, %.1f high"
          % (a.iqm, len(got["joints"]), got["vertices"], got["triangles"], len(got["animations"]), got["height"]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
