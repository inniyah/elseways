# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Skinning weights by heat equilibrium (paper §4; specification,
section "Skin attachment").

For each bone i, (-Δ + H) wⁱ = H pⁱ is solved over the surface. The
specification's symmetric form is used, (C + diag(H·A)) w = H·A·p, with C
the cotangent stiffness matrix, solved with a preconditioned conjugate
gradient (NumPy only) for all bones at once.
"""
import numpy as np

from . import constants as C_

HEAT_C = 1.0                 # Anexo A / paper
EQUIDISTANT = 1.00001        # Anexo A
OUTWARD_COS = 0.5            # Anexo A


class CSR:
    """Minimal symmetric sparse matrix (CSR format) for the product."""

    def __init__(self, rows, cols, vals, n):
        order = np.lexsort((cols, rows))
        rows, cols, vals = rows[order], cols[order], vals[order]
        # Sum of duplicates.
        key = rows * n + cols
        uk, start = np.unique(key, return_index=True)
        self.vals = np.add.reduceat(vals, start)
        self.rows = uk // n
        self.cols = uk % n
        self.n = n
        self.row_start = np.searchsorted(self.rows, np.arange(n))
        self.diag = np.zeros(n)
        d = self.rows == self.cols
        self.diag[self.rows[d]] = self.vals[d]

    def matmul(self, X):
        prod = self.vals[:, None] * X[self.cols]
        return np.add.reduceat(prod, self.row_start, axis=0)


def cotangent_stiffness(vertices, triangles):
    """Edge weights cot α + cot β and vertex area (sum of |a×b| of its
    triangles, i.e. twice the area). Returns (rows, cols, values of C,
    areas)."""
    v, t = vertices, triangles
    rows, cols, vals = [], [], []
    for k in range(3):
        i, j, o = t[:, (k + 1) % 3], t[:, (k + 2) % 3], t[:, k]   # edge ij, opposite o
        a, b = v[i] - v[o], v[j] - v[o]
        cot = (a * b).sum(axis=1) / (np.linalg.norm(np.cross(a, b), axis=1) + 1e-6)
        rows += [i, j, i, j]
        cols += [j, i, i, j]
        vals += [-cot, -cot, cot, cot]
    area = np.zeros(len(v))
    tw = np.linalg.norm(np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]), axis=1)
    for k in range(3):
        np.add.at(area, t[:, k], tw)
    return np.concatenate(rows), np.concatenate(cols), np.concatenate(vals), area + 1e-10


def vertex_normals(vertices, triangles):
    v, t = vertices, triangles
    fn = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-300)
    n = np.zeros_like(v)
    for k in range(3):
        np.add.at(n, t[:, k], fn)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-300)


def closest_on_segments(p, a, b):
    """Closest point of each segment (a_k, b_k) to each p. (N, K, 3)."""
    ab = b - a
    denom = np.maximum((ab ** 2).sum(axis=1), 1e-300)
    t = ((p[:, None, :] - a[None]) * ab[None]).sum(axis=2) / denom[None]
    t = np.clip(t, 0.0, 1.0)
    return a[None] + t[..., None] * ab[None]


def pcg(A, B, X0, tol=1e-8, max_iter=5000):
    """Conjugate gradient with a diagonal preconditioner, several columns.

    Each column's tolerance is relative to its right-hand side, but never
    smaller than tol·(largest norm of all): a zero column (a bone that
    receives heat at no vertex) converges to zero instead of iterating
    forever. Columns that converge are frozen."""
    Minv = 1.0 / np.where(A.diag > 0, A.diag, 1.0)
    X = X0.copy()
    R = B - A.matmul(X)
    Z = Minv[:, None] * R
    P = Z.copy()
    rz = (R * Z).sum(axis=0)
    bn = np.linalg.norm(B, axis=0)
    scale = np.maximum(bn, max(bn.max(), 1e-300) * 1e-6)
    active = np.linalg.norm(R, axis=0) > tol * scale
    it = 0
    for it in range(1, max_iter + 1):
        if not active.any():
            break
        AP = A.matmul(P)
        denom = (P * AP).sum(axis=0)
        ok = active & (denom > 0)
        alpha = np.where(ok, rz / np.where(ok, denom, 1.0), 0.0)
        X += alpha * P
        R -= alpha * AP
        active &= np.linalg.norm(R, axis=0) > tol * scale
        Z = Minv[:, None] * R
        rz_new = (R * Z).sum(axis=0)
        okb = active & (rz > 0)
        beta = np.where(okb, rz_new / np.where(okb, rz, 1.0), 0.0)
        P = np.where(active, Z + beta * P, 0.0)
        rz = rz_new
    res = np.linalg.norm(B - A.matmul(X), axis=0) / scale
    return X, it, res


def heat_weights(vertices, triangles, sdf, joints, parents, verbose=False):
    """Weights (n_vertices, n_bones) for the bones (parent → j) of every
    joint with a parent. Normalized coordinates. Returns (W, bones, info),
    with `bones` the index of the end joint of each bone."""
    v = np.asarray(vertices, dtype=np.float64)
    t = np.asarray(triangles, dtype=np.int64)
    n = len(v)
    bones = np.flatnonzero(parents >= 0)
    a, b = joints[parents[bones]], joints[bones]
    nb = len(bones)

    # Distance to the bones and nearest bones.
    W0 = np.zeros((n, nb))
    H = np.zeros(n)
    P = np.zeros((n, nb))
    normals = vertex_normals(v, t)
    for s in range(0, n, 4096):
        sl = slice(s, min(n, s + 4096))
        cp = closest_on_segments(v[sl], a, b)                   # (m, nb, 3)
        d = np.linalg.norm(v[sl][:, None, :] - cp, axis=2)
        dmin = d.min(axis=1)
        near = d <= dmin[:, None] * EQUIDISTANT
        W0[sl][np.arange(sl.stop - sl.start), d.argmin(axis=1)] = 1.0
        # Visibility and outward exit.
        mi, bi = np.nonzero(near)
        vert = v[sl][mi]
        bone_pt = cp[mi, bi]
        out_dir = vert - bone_pt
        outward = (out_dir / np.maximum(np.linalg.norm(out_dir, axis=1, keepdims=True), 1e-300)
                   * normals[sl][mi]).sum(axis=1) > OUTWARD_COS
        vis = np.zeros(len(mi), dtype=bool)
        if outward.any():
            vis[outward] = sdf.visible(vert[outward], bone_pt[outward],
                                       tol=C_.VISIBILITY_TOL, samples=C_.VISIBILITY_SAMPLES)
        k = np.bincount(mi[vis], minlength=sl.stop - sl.start)
        dd = dmin + 1e-8
        Hs = np.where(k > 0, k * HEAT_C / dd ** 2, 0.0)
        H[sl] = Hs
        Ps = np.zeros((sl.stop - sl.start, nb))
        Ps[mi[vis], bi[vis]] = 1.0 / k[mi[vis]]
        P[sl] = Ps

    rows, cols, vals, area = cotangent_stiffness(v, t)
    HA = H * area

    # Components without any heated vertex: the system would be singular.
    lab = _components(n, t)
    heated = np.bincount(lab, weights=(H > 0).astype(float)) > 0
    solve = heated[lab]
    info = {"vertices_with_heat": int((H > 0).sum()), "unheated_components": int((~heated).sum())}

    W = W0.copy()
    if solve.any():
        idx = np.flatnonzero(solve)
        remap = -np.ones(n, dtype=np.int64)
        remap[idx] = np.arange(len(idx))
        keep = solve[rows] & solve[cols]
        A = CSR(np.concatenate([remap[rows[keep]], np.arange(len(idx))]),
                np.concatenate([remap[cols[keep]], np.arange(len(idx))]),
                np.concatenate([vals[keep], HA[idx]]), len(idx))
        Bm = HA[idx, None] * P[idx]
        X, it, res = pcg(A, Bm, W0[idx])
        info.update(iterations=int(it), residual=float(res.max()))
        if verbose:
            print(f"  CG: {it} iterations, max relative residual {res.max():.1e}")
        if np.isfinite(X).all():
            W[idx] = X

    # Posprocesado.
    W = np.minimum(W, 1.0)
    W[W <= 1e-8] = 0.0
    s = W.sum(axis=1)
    empty = s <= 0
    W[empty] = W0[empty]
    W /= W.sum(axis=1, keepdims=True)
    info["vertices_without_weight"] = int(empty.sum())
    return W, bones, info


def _components(n, t):
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    label = np.arange(n)
    while True:
        lo = np.minimum(label[e[:, 0]], label[e[:, 1]])
        new = label.copy()
        np.minimum.at(new, e[:, 0], lo)
        np.minimum.at(new, e[:, 1], lo)
        new = new[new]
        if np.array_equal(new, label):
            return np.unique(label, return_inverse=True)[1].ravel()
        label = new
