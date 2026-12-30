# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""glTF / GLB reading without dependencies (NumPy only): meshes in rest
pose, skeleton, skinning weights and animations as bvh.Motion."""
import json, os, struct
import numpy as np


def _quat_mat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


class GLTF:
    def __init__(self, path):
        if path.lower().endswith(".glb"):
            d = open(path, "rb").read()
            jl = struct.unpack("<I", d[12:16])[0]
            self.g = json.loads(d[20:20 + jl])
            self.buffers = [d[20 + jl + 8:]]
        else:
            self.g = json.load(open(path))
            base = os.path.dirname(path)
            self.buffers = [open(os.path.join(base, b["uri"]), "rb").read() for b in self.g["buffers"]]
        self.parent = {c: i for i, nd in enumerate(self.g["nodes"]) for c in nd.get("children", [])}

    def acc(self, i):
        a = self.g["accessors"][i]; bv = self.g["bufferViews"][a["bufferView"]]; B = self.buffers[bv.get("buffer", 0)]
        comp = {5126: "f4", 5123: "u2", 5125: "u4", 5121: "u1", 5122: "i2", 5120: "i1"}[a["componentType"]]
        n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
        dt = np.dtype("<" + comp); off = bv.get("byteOffset", 0) + a.get("byteOffset", 0); stride = bv.get("byteStride", 0)
        if stride and stride != dt.itemsize * n:
            arr = np.array([np.frombuffer(B, dt, n, off + k * stride) for k in range(a["count"])])
        else:
            arr = np.frombuffer(B, dt, a["count"] * n, off).reshape(a["count"], n)
        return arr.astype(float) if comp == "f4" else arr.astype(np.int64)

    def local(self, i, trs=None):
        nd = self.g["nodes"][i]
        if trs is None and "matrix" in nd:
            return np.array(nd["matrix"]).reshape(4, 4).T
        t, r, s = trs if trs is not None else (nd.get("translation", [0, 0, 0]), nd.get("rotation", [0, 0, 0, 1]), nd.get("scale", [1, 1, 1]))
        M = np.eye(4); M[:3, :3] = _quat_mat(r) * np.asarray(s); M[:3, 3] = t
        return M

    def world(self, i):
        M = self.local(i); p = self.parent.get(i)
        return self.world(p) @ M if p is not None else M

    def meshes(self, skip=()):
        V, T = [], []
        for i, nd in enumerate(self.g["nodes"]):
            if "mesh" not in nd:
                continue
            mesh = self.g["meshes"][nd["mesh"]]
            if any(mesh.get("name", "").startswith(s) for s in skip):
                continue
            M = np.eye(4) if "skin" in nd else self.world(i)        # skinned meshes: already in bind space
            for pr in mesh["primitives"]:
                v = self.acc(pr["attributes"]["POSITION"])
                t = self.acc(pr["indices"]).reshape(-1, 3) if "indices" in pr else np.arange(len(v)).reshape(-1, 3)
                v = (M[:3, :3] @ v.T).T + M[:3, 3]
                T.append(t + sum(len(x) for x in V)); V.append(v)
        return np.concatenate(V), np.concatenate(T)

    def weights(self, skin=0):
        """Artist weights: matrix (n_vertices, n_skin_joints), with the same
        vertex order as meshes(). Vertices without skin: zero row."""
        rows = []
        for i, nd in enumerate(self.g["nodes"]):
            if "mesh" not in nd:
                continue
            for pr in self.g["meshes"][nd["mesh"]]["primitives"]:
                n = self.g["accessors"][pr["attributes"]["POSITION"]]["count"]
                W = np.zeros((n, len(self.g["skins"][skin]["joints"])))
                if nd.get("skin") == skin:
                    for k in range(4):
                        if f"JOINTS_{k}" not in pr["attributes"]:
                            break
                        J = self.acc(pr["attributes"][f"JOINTS_{k}"]).astype(int)
                        w = self.acc(pr["attributes"][f"WEIGHTS_{k}"]).astype(float)
                        a = self.g["accessors"][pr["attributes"][f"WEIGHTS_{k}"]]
                        if a.get("normalized") and a["componentType"] == 5121: w = w / 255.0
                        if a.get("normalized") and a["componentType"] == 5123: w = w / 65535.0
                        np.add.at(W, (np.repeat(np.arange(n), J.shape[1]), J.ravel()), w.ravel())
                rows.append(W)
        return np.concatenate(rows)

    def skeleton(self, skin=0):
        sk = self.g["skins"][skin]; joints = sk["joints"]
        names = [self.g["nodes"][j].get("name", f"j{j}") for j in joints]
        idx = {j: k for k, j in enumerate(joints)}
        parents = np.array([idx.get(self.parent.get(j), -1) for j in joints])
        W = np.array([self.world(j)[:3, 3] for j in joints])
        if "inverseBindMatrices" in sk:
            IB = self.acc(sk["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
            for k, ib in enumerate(IB):
                if not np.allclose(ib, np.eye(4)):
                    W[k] = np.linalg.inv(ib)[:3, 3]
        return names, parents, W, joints

    def animation_names(self):
        return [a.get("name", f"anim{i}") for i, a in enumerate(self.g.get("animations", []))]

    def motion(self, name, fps=30, skin=0):
        """Animation as bvh.Motion (rotations relative to the rest pose, about
        each joint, composed from parents to children; root translation)."""
        from .bvh import Motion
        names, parents, rest, joints = self.skeleton(skin)
        anim = next(a for i, a in enumerate(self.g["animations"]) if a.get("name", f"anim{i}") == name)
        tracks = {}
        t_end = 0.0
        for ch in anim["channels"]:
            node, path = ch["target"].get("node"), ch["target"]["path"]
            if node is None or path not in ("rotation", "translation", "scale"):
                continue
            sm = anim["samplers"][ch["sampler"]]
            times = self.acc(sm["input"]).ravel(); vals = self.acc(sm["output"])
            tracks[(node, path)] = (times, vals, sm.get("interpolation", "LINEAR"))
            t_end = max(t_end, times[-1])
        nf = max(2, int(round(t_end * fps)) + 1)
        ts = np.arange(nf) / fps

        def sample(node, path, default):
            if (node, path) not in tracks:
                return np.tile(default, (nf, 1))
            times, vals, interp = tracks[(node, path)]
            if interp == "CUBICSPLINE":
                vals = vals[1::3]
            out = np.empty((nf, vals.shape[1]))
            for k, t in enumerate(ts):
                i = int(np.clip(np.searchsorted(times, t) - 1, 0, len(times) - 2)) if len(times) > 1 else 0
                if len(times) == 1 or interp == "STEP":
                    out[k] = vals[i]; continue
                h = np.clip((t - times[i]) / max(times[i + 1] - times[i], 1e-12), 0, 1)
                a, b = vals[i], vals[i + 1]
                if path == "rotation":
                    if a @ b < 0: b = -b
                    q = (1 - h) * a + h * b; out[k] = q / np.linalg.norm(q)
                else:
                    out[k] = (1 - h) * a + h * b
            return out

        # World transforms of all the nodes in each joint's chain, per frame.
        nodes = self.g["nodes"]
        cache = {}

        def world_t(i):
            if i in cache:
                return cache[i]
            nd = nodes[i]
            T = sample(i, "translation", np.array(nd.get("translation", [0, 0, 0]), float))
            R = sample(i, "rotation", np.array(nd.get("rotation", [0, 0, 0, 1]), float))
            S = sample(i, "scale", np.array(nd.get("scale", [1, 1, 1]), float))
            L = np.tile(np.eye(4), (nf, 1, 1))
            for f in range(nf):
                L[f, :3, :3] = _quat_mat(R[f]) * S[f]; L[f, :3, 3] = T[f]
            p = self.parent.get(i)
            cache[i] = np.einsum("fij,fjk->fik", world_t(p), L) if p is not None else L
            return cache[i]

        G = np.stack([world_t(j) for j in joints], axis=1)                       # (F, s, 4, 4)
        G0 = np.stack([self.world(j) for j in joints], axis=0)                  # rest
        Wd = np.einsum("fsij,sjk->fsik", G[..., :3, :3], np.linalg.inv(G0[:, :3, :3]))   # rotation relative to the rest pose
        R = np.empty_like(Wd)
        for j, p in enumerate(parents):
            R[:, j] = Wd[:, j] if p < 0 else np.einsum("fji,fjk->fik", Wd[:, p], Wd[:, j])
        # Positions: the rest ones according to the nodes (consistent with G0).
        rest_nodes = G0[:, :3, 3]
        root = int(np.flatnonzero(parents < 0)[0])
        trans = G[:, root, :3, 3] - rest_nodes[root]
        return Motion(names, parents, rest_nodes, R, trans, 1.0 / fps)

