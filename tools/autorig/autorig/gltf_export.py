# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""glTF 2.0 / GLB writing without dependencies (NumPy only): a rigged mesh with
its skeleton, skinning weights and animations, ready for a game engine.

    from autorig.gltf_export import export_glb
    export_glb("hgame.glb", vertices, triangles, rig, animations, name="hgame")

How autorig maps onto glTF
- Every joint is a node. Its rest transform is [F_j | rest_j] (frames.py), so
  the inverse bind matrices are the saved `inverse_bind`.
- A bone (parent -> j) moves with the joint where it starts
  (deform.bone_transforms), so an influence on bone b becomes an influence on
  joint parents[bones[b]] in JOINTS_0. With these, glTF skinning
  (world_j · inverse_bind_j) gives exactly autorig's joint matrices.
- Animations are sampled (LINEAR, slerp on quaternions): rotation channels for
  every joint and a translation channel for the root. A looping clip gets one
  more key at t = duration equal to the first frame (plus the cycle's advance
  for root motion), so engines that wrap time see no jump.

Coordinates: glTF is +Y up, metres, and autorig's frames assume the model
faces +Z, which is also glTF's "front". `transform` (scale, offset) maps model
units to metres: p' = scale · (p - offset).
"""
import json
import struct

import numpy as np

from .frames import bind_frames, inverse_bind_matrices, node_transforms
from .rotations import matrix_to_quat

FLOAT, UBYTE, USHORT, UINT = 5126, 5121, 5123, 5125
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963


class _Buffer:
    """One binary buffer; every array gets its own (4-byte aligned) bufferView."""

    def __init__(self, gltf):
        self.g = gltf
        self.chunks = []
        self.size = 0

    def add(self, array, component, type_, target=None, minmax=False, normalized=False):
        a = np.ascontiguousarray(array)
        data = a.tobytes()
        pad = (-self.size) % 4
        if pad:
            self.chunks.append(b"\0" * pad)
            self.size += pad
        view = {"buffer": 0, "byteOffset": self.size, "byteLength": len(data)}
        if target:
            view["target"] = target
        self.chunks.append(data)
        self.size += len(data)
        self.g["bufferViews"].append(view)
        ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[type_]
        acc = {"bufferView": len(self.g["bufferViews"]) - 1, "componentType": component,
               "count": int(a.size // ncomp), "type": type_}
        if normalized:
            acc["normalized"] = True
        if minmax:
            flat = a.reshape(-1, ncomp)
            acc["min"] = [_num(x) for x in flat.min(0)]
            acc["max"] = [_num(x) for x in flat.max(0)]
        self.g["accessors"].append(acc)
        return len(self.g["accessors"]) - 1

    def bytes(self):
        out = b"".join(self.chunks)
        return out + b"\0" * ((-len(out)) % 4)


def _num(x):
    return int(x) if np.issubdtype(type(x), np.integer) else float(x)


def vertex_normals(vertices, triangles):
    """Smooth normals weighted by area; vertices that share a position share
    the normal (no seams where the OBJ repeats a vertex)."""
    v = np.asarray(vertices, float)
    t = np.asarray(triangles)
    key = np.unique(np.round(v / (np.ptp(v) * 1e-7 + 1e-30)).astype(np.int64), axis=0, return_inverse=True)[1].ravel()
    fn = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    acc = np.zeros((key.max() + 1, 3))
    for k in range(3):
        np.add.at(acc, key[t[:, k]], fn)
    n = acc[key]
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    return np.where(ln > 1e-20, n / np.maximum(ln, 1e-30), [0.0, 1.0, 0.0])


def joint_influences(rig):
    """(JOINTS_0, WEIGHTS_0) per vertex from the saved influences (on bones):
    joint indices of the nodes, duplicates merged, weights normalised."""
    parents = np.asarray(rig["parents"])
    bones = np.asarray(rig["bones"])
    idx = np.asarray(rig["influence_bones"])
    w = np.asarray(rig["influence_weights"], float)
    j = parents[bones[idx]]                               # (n, k) joint of each influence
    n, k = j.shape
    J = np.zeros((n, 4), dtype=np.int64)
    W = np.zeros((n, 4))
    root = int(np.flatnonzero(parents < 0)[0])
    for i in range(n):
        d = {}
        for a in range(k):
            if w[i, a] > 0:
                d[int(j[i, a])] = d.get(int(j[i, a]), 0.0) + w[i, a]
        items = sorted(d.items(), key=lambda kv: -kv[1])[:4] or [(root, 1.0)]
        for a, (jj, ww) in enumerate(items):
            J[i, a], W[i, a] = jj, ww
    s = W.sum(1, keepdims=True)
    W = W / np.where(s > 0, s, 1)
    # float32 sums must be 1 within glTF's tolerance: put the rounding error on the largest weight
    W = W.astype(np.float32)
    W[:, 0] += np.float32(1) - W.sum(1, dtype=np.float32)
    J[W == 0] = 0
    return J, W


def _quat_xyzw(R):
    q = matrix_to_quat(R)                                 # (..., 4) w, x, y, z
    return np.concatenate([q[..., 1:], q[..., :1]], axis=-1)


def _continuous(q):
    """Flips quaternions so consecutive keys are on the same hemisphere."""
    q = q.copy()
    for f in range(1, len(q)):
        flip = np.sum(q[f] * q[f - 1], axis=-1) < 0
        q[f, flip] *= -1
    return q


def animation_tracks(motion, rest, parents, frames, scale=1.0, loop=False, root_motion=None):
    """Sampled tracks of a bvh.Motion already on this rig.

    rest: joint positions in output units (scaled); root translations of the
    motion are multiplied by `scale`. Returns (times (K,), rotations (K, s, 4)
    xyzw, root translation (K, 3), info dict)."""
    F, dt = motion.frames, motion.frame_time
    rt = np.asarray(motion.root_translation, float) * scale
    root = int(np.flatnonzero(np.asarray(parents) < 0)[0])
    rots, trans = [], []
    for f in range(F):
        r, t = node_transforms(rest, parents, frames, motion.rotations[f], rt[f])
        rots.append(_quat_xyzw(r))
        trans.append(t[root])
    rots, trans = np.array(rots), np.array(trans)
    advance = np.zeros(3)
    if loop and F > 1:
        advance = (rt[-1] - rt[0]) * F / (F - 1)
        height = float(np.ptp(np.asarray(rest)[:, 1])) or 1.0
        if root_motion is None:
            root_motion = float(np.hypot(advance[0], advance[2])) > 0.01 * height
        if not root_motion:
            advance = np.zeros(3)
        rots = np.concatenate([rots, rots[:1]])
        trans = np.concatenate([trans, trans[:1] + advance])
        times = np.arange(F + 1) * dt
    else:
        times = np.arange(F) * dt
        root_motion = bool(root_motion)
    rots = _continuous(rots)
    rots /= np.linalg.norm(rots, axis=-1, keepdims=True)
    info = {"loop": bool(loop), "root_motion": bool(root_motion), "duration": float(times[-1]),
            "advance": [round(float(x), 6) for x in advance]}
    return times, rots, trans, info


def build_gltf(vertices, triangles, rig, animations=(), name="character", transform=(1.0, (0, 0, 0)),
               copyright=None, extras=None, material_color=(0.8, 0.8, 0.8, 1.0)):
    """The glTF document (dict) and its binary buffer.

    vertices, triangles: the mesh in the OBJ's numbering (the rig's weights
    are per vertex in that numbering). rig: dict as load_rig_npz gives.
    animations: list of (name, bvh.Motion on this rig, loop, extras dict or None).
    transform: (scale, offset) from model units to output units."""
    scale, offset = float(transform[0]), np.asarray(transform[1], float)
    v = (np.asarray(vertices, float) - offset) * scale
    t = np.asarray(triangles, dtype=np.int64)
    names = [str(n) for n in rig["names"]]
    parents = np.asarray(rig["parents"])
    if len(rig["influence_bones"]) != len(v):
        raise ValueError(f"the rig has weights for {len(rig['influence_bones'])} vertices and the mesh has {len(v)}: "
                         "they are not the same mesh (or not in the same order)")
    joints = (np.asarray(rig["joints"], float) - offset) * scale
    frames = bind_frames(joints, parents)                  # rotations only: unchanged by scale and offset
    ibm = inverse_bind_matrices(joints, frames)
    J, W = joint_influences(rig)

    # only the vertices used by triangles (OBJ files may carry loose ones)
    used = np.unique(t)
    remap = np.full(len(v), -1)
    remap[used] = np.arange(len(used))
    v, J, W, t = v[used], J[used], W[used], remap[t]
    nrm = vertex_normals(v, t)

    g = {"asset": {"version": "2.0", "generator": "autorig gltf_export"},
         "scene": 0, "scenes": [{"name": name, "nodes": []}], "nodes": [], "meshes": [], "skins": [],
         "materials": [{"name": "default", "doubleSided": True,
                        "pbrMetallicRoughness": {"baseColorFactor": list(map(float, material_color)),
                                                 "metallicFactor": 0.0, "roughnessFactor": 0.8}}],
         "accessors": [], "bufferViews": [], "buffers": []}
    if copyright:
        g["asset"]["copyright"] = copyright
    if extras:
        g["asset"]["extras"] = extras
    buf = _Buffer(g)

    # skeleton nodes (index = joint index)
    rot0, tr0 = node_transforms(joints, parents, frames)
    q0 = _quat_xyzw(rot0)
    for j, n in enumerate(names):
        node = {"name": n, "rotation": [float(x) for x in q0[j] / np.linalg.norm(q0[j])],
                "translation": [float(x) for x in tr0[j]]}
        kids = [int(c) for c in np.flatnonzero(parents == j)]
        if kids:
            node["children"] = kids
        g["nodes"].append(node)
    roots = [int(r) for r in np.flatnonzero(parents < 0)]

    jtype = UBYTE if len(names) < 256 else USHORT
    attrs = {"POSITION": buf.add(v.astype(np.float32), FLOAT, "VEC3", ARRAY_BUFFER, minmax=True),
             "NORMAL": buf.add(nrm.astype(np.float32), FLOAT, "VEC3", ARRAY_BUFFER),
             "JOINTS_0": buf.add(J.astype(np.uint8 if jtype == UBYTE else np.uint16), jtype, "VEC4", ARRAY_BUFFER),
             "WEIGHTS_0": buf.add(W.astype(np.float32), FLOAT, "VEC4", ARRAY_BUFFER)}
    itype, idt = (USHORT, np.uint16) if len(v) < 65535 else (UINT, np.uint32)
    ind = buf.add(t.astype(idt).ravel(), itype, "SCALAR", ELEMENT_ARRAY_BUFFER)
    g["meshes"].append({"name": name, "primitives": [{"attributes": attrs, "indices": ind, "material": 0, "mode": 4}]})
    ibm_acc = buf.add(np.transpose(ibm, (0, 2, 1)).astype(np.float32), FLOAT, "MAT4")   # column-major
    g["skins"].append({"name": name, "joints": list(range(len(names))), "inverseBindMatrices": ibm_acc,
                       "skeleton": roots[0]})
    mesh_node = len(g["nodes"])
    g["nodes"].append({"name": name + "_mesh", "mesh": 0, "skin": 0})
    g["scenes"][0]["nodes"] = roots + [mesh_node]

    anims = []
    for aname, motion, loop, aextras in animations:
        times, rots, trans, info = animation_tracks(motion, joints, parents, frames, scale, loop,
                                                    (aextras or {}).get("root_motion"))
        tin = buf.add(times.astype(np.float32), FLOAT, "SCALAR", minmax=True)
        samplers, channels = [], []
        for j in range(len(names)):
            out = buf.add(rots[:, j].astype(np.float32), FLOAT, "VEC4")
            samplers.append({"input": tin, "output": out, "interpolation": "LINEAR"})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": j, "path": "rotation"}})
        for r in roots:
            out = buf.add(trans.astype(np.float32), FLOAT, "VEC3")
            samplers.append({"input": tin, "output": out, "interpolation": "LINEAR"})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": r, "path": "translation"}})
        ex = dict(info)
        ex.update({k: val for k, val in (aextras or {}).items() if k != "root_motion"})
        anims.append({"name": aname, "samplers": samplers, "channels": channels, "extras": ex})
    if anims:
        g["animations"] = anims
    data = buf.bytes()
    g["buffers"].append({"byteLength": len(data)})
    return g, data


def write_glb(path, gltf, data):
    js = json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    js += b" " * ((-len(js)) % 4)
    total = 12 + 8 + len(js) + 8 + len(data)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<III", 0x46546C67, 2, total))
        fh.write(struct.pack("<II", len(js), 0x4E4F534A))
        fh.write(js)
        fh.write(struct.pack("<II", len(data), 0x004E4942))
        fh.write(data)


def export_glb(path, vertices, triangles, rig, animations=(), **kw):
    """Writes a GLB; keyword arguments as in build_gltf. Returns the glTF dict."""
    g, data = build_gltf(vertices, triangles, rig, animations, **kw)
    write_glb(path, g, data)
    return g
