# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Vectorized geometric primitives (NumPy only).

- closest_point_on_triangles: closest point of each triangle to each point
  (paired one to one), using the classic Voronoi-region classification
  (Ericson, "Real-Time Collision Detection", ch. 5).
- WindingNumber: generalized winding number (Jacobson, Kavan and
  Sorkine-Hornung, SIGGRAPH 2013) with a hierarchical far-field approximation.
"""
import numpy as np

FOUR_PI = 4.0 * np.pi


def _dot(a, b):
    return np.einsum("...i,...i->...", a, b)


def closest_point_on_triangles(p, a, b, c):
    """Closest point to p[i] on triangle (a[i], b[i], c[i]).

    All arguments have shape (N, 3). Returns (N, 3).
    """
    ab = b - a
    ac = c - a
    ap = p - a
    d1 = _dot(ab, ap)
    d2 = _dot(ac, ap)
    bp = p - b
    d3 = _dot(ab, bp)
    d4 = _dot(ac, bp)
    cp = p - c
    d5 = _dot(ab, cp)
    d6 = _dot(ac, cp)
    va = d3 * d6 - d5 * d4
    vb = d5 * d2 - d1 * d6
    vc = d1 * d4 - d3 * d2

    with np.errstate(divide="ignore", invalid="ignore"):
        # Face interior.
        denom = va + vb + vc
        v = vb / denom
        w = vc / denom
        res = a + ab * v[:, None] + ac * w[:, None]

        # Edge and vertex regions. They are assigned from lowest to highest priority
        # so that, in boundary cases, the same region wins as in the
        # sequential classification.
        m = (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0)  # arista BC
        t = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        res[m] = (b + (c - b) * t[:, None])[m]

        m = (vb <= 0) & (d2 >= 0) & (d6 <= 0)  # arista AC
        t = d2 / (d2 - d6)
        res[m] = (a + ac * t[:, None])[m]

        m = (d6 >= 0) & (d5 <= d6)  # vertex C
        res[m] = c[m]

        m = (vc <= 0) & (d1 >= 0) & (d3 <= 0)  # arista AB
        t = d1 / (d1 - d3)
        res[m] = (a + ab * t[:, None])[m]

        m = (d3 >= 0) & (d4 <= d3)  # vertex B
        res[m] = b[m]

        m = (d1 <= 0) & (d2 <= 0)  # vertex A
        res[m] = a[m]

    # Degenerate triangles: the closest of their three vertices.
    bad = ~np.isfinite(res).all(axis=1)
    if bad.any():
        cand = np.stack([a[bad], b[bad], c[bad]], axis=1)
        dd = np.linalg.norm(cand - p[bad][:, None, :], axis=2)
        res[bad] = cand[np.arange(cand.shape[0]), dd.argmin(axis=1)]
    return res


def subdivide_to_size(a, b, c, max_edge):
    """Splits each triangle into k² equal triangles, with k chosen so that
    no edge exceeds `max_edge`. Returns (a, b, c, origin)."""
    e = np.maximum(np.maximum(np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1)),
                   np.linalg.norm(a - c, axis=1))
    k_all = np.maximum(1, np.ceil(e / max_edge).astype(np.int64))
    outs = []
    for k in np.unique(k_all):
        idx = np.flatnonzero(k_all == k)
        # Barycentric template of the k² subtriangles.
        tri = []
        for i in range(k):
            for j in range(k - i):
                tri.append([(i, j), (i + 1, j), (i, j + 1)])
                if j < k - i - 1:
                    tri.append([(i + 1, j), (i + 1, j + 1), (i, j + 1)])
        tri = np.array(tri, dtype=float) / k                 # (S, 3, 2): weights of b and c
        wa = 1 - tri.sum(axis=2)
        A, B, C = a[idx], b[idx], c[idx]
        pts = (wa[None, :, :, None] * A[:, None, None] + tri[None, :, :, 0, None] * B[:, None, None]
               + tri[None, :, :, 1, None] * C[:, None, None])  # (n, S, 3, 3)
        pts = pts.reshape(-1, 3, 3)
        outs.append((pts[:, 0], pts[:, 1], pts[:, 2], np.repeat(idx, len(tri))))
    return tuple(np.concatenate([o[i] for o in outs]) for i in range(4))


def point_triangle_distance(p, a, b, c):
    """(Unsigned) distance from p[i] to triangle i. Shape (N,)."""
    return np.linalg.norm(p - closest_point_on_triangles(p, a, b, c), axis=1)


def solid_angles(p, a, b, c):
    """Signed solid angle of each triangle seen from each point.

    p: (P, 3); a, b, c: (T, 3). Returns (P, T).
    Van Oosterom and Strackee formula. Positive when the point is on the
    side opposite to the normal (b - a) x (c - a), i.e. "inside".
    Written component-wise to avoid (P, T, 3) temporaries.
    """
    px, py, pz = p[:, 0:1], p[:, 1:2], p[:, 2:3]
    ax, ay, az = a[:, 0] - px, a[:, 1] - py, a[:, 2] - pz
    bx, by, bz = b[:, 0] - px, b[:, 1] - py, b[:, 2] - pz
    cx, cy, cz = c[:, 0] - px, c[:, 1] - py, c[:, 2] - pz
    la = np.sqrt(ax * ax + ay * ay + az * az)
    lb = np.sqrt(bx * bx + by * by + bz * bz)
    lc = np.sqrt(cx * cx + cy * cy + cz * cz)
    det = (ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx))
    den = (la * lb * lc + (ax * bx + ay * by + az * bz) * lc
           + (bx * cx + by * cy + bz * cz) * la + (cx * ax + cy * ay + cz * az) * lb)
    return 2.0 * np.arctan2(det, den)


class WindingNumber:
    """Evaluator of the generalized winding number of a triangle mesh.

    w(p) = (1 / 4π) Σ_t Ω_t(p). It is 1 inside and 0 outside a closed,
    well-oriented mesh, and behaves smoothly with holes, loose pieces or
    self-intersections. A point is considered inside if w > 1/2.

    Hierarchical acceleration (Barnes-Hut style): triangles are grouped in an
    octree of cells. For each block of points the tree is traversed from the
    root; a distant group is approximated by a dipole (sum of area-weighted
    normals at its centroid) and a near one is opened. In near leaves the
    triangles are evaluated exactly.
    """

    def __init__(self, vertices, triangles, leaf_size=1.0 / 32, levels=5, beta=2.0,
                 query_block=1.0 / 64):
        v = np.asarray(vertices, dtype=np.float64)
        t = np.asarray(triangles, dtype=np.int64)
        self.a, self.b, self.c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
        self.leaf_size = float(leaf_size)
        self.beta = float(beta)
        self.query_block = float(query_block)

        cen = (self.a + self.b + self.c) / 3.0
        area_vec = 0.5 * np.cross(self.b - self.a, self.c - self.a)
        area = np.sqrt((area_vec ** 2).sum(axis=1))

        # Level 0 = leaves. Each level groups by cells of twice the size.
        self.levels = []
        member = np.arange(len(t))          # elements of the previous level
        keys = np.floor(cen / self.leaf_size).astype(np.int64)
        elem_key = keys
        for lev in range(levels):
            ukeys, cid = np.unique(elem_key, axis=0, return_inverse=True)
            cid = cid.ravel()
            order = np.argsort(cid, kind="stable")
            start = np.searchsorted(cid[order], np.arange(len(ukeys) + 1))
            # Aggregates always computed from the triangles.
            tri_cluster = cid if lev == 0 else cid[self.levels[-1]["tri_cluster"]]
            k = len(ukeys)
            wsum = np.bincount(tri_cluster, weights=area, minlength=k)
            cnt = np.bincount(tri_cluster, minlength=k)
            ctr = np.stack([np.bincount(tri_cluster, weights=area * cen[:, i], minlength=k)
                            for i in range(3)], axis=1)
            plain = np.stack([np.bincount(tri_cluster, weights=cen[:, i], minlength=k)
                              for i in range(3)], axis=1) / cnt[:, None]
            ok = wsum > 0
            ctr[ok] /= wsum[ok, None]
            ctr[~ok] = plain[~ok]
            nrm = np.stack([np.bincount(tri_cluster, weights=area_vec[:, i], minlength=k)
                            for i in range(3)], axis=1)
            rad = np.zeros(k)
            for corner in (self.a, self.b, self.c):
                d = corner - ctr[tri_cluster]
                np.maximum.at(rad, tri_cluster, np.sqrt((d ** 2).sum(axis=1)))
            self.levels.append(dict(center=ctr, normal=nrm, radius=rad,
                                    child_order=order, child_start=start,
                                    tri_cluster=tri_cluster))
            elem_key = np.floor_divide(ukeys, 2)
        self.levels.reverse()                 # levels[0] = root, levels[-1] = leaves

    @staticmethod
    def _expand(order, start, ids):
        """Children (indices of the lower level) of the groups `ids`."""
        lens = start[ids + 1] - start[ids]
        if lens.sum() == 0:
            return np.empty(0, dtype=np.int64)
        offs = np.repeat(start[ids] - np.concatenate([[0], np.cumsum(lens)[:-1]]), lens)
        return order[np.arange(lens.sum()) + offs]

    def __call__(self, points, query_block=None, chunk=4096):
        """Winding number at each point. points: (N, 3) -> (N,).

        query_block: size of the blocks of points that share a tree
        traversal. Small for dense points near the surface, large for
        scattered points.
        """
        qb = self.query_block if query_block is None else float(query_block)
        pts = np.asarray(points, dtype=np.float64)
        out = np.empty(pts.shape[0])
        if pts.shape[0] == 0:
            return out
        bkeys = np.floor(pts / qb).astype(np.int64)
        _, bid = np.unique(bkeys, axis=0, return_inverse=True)
        bid = bid.ravel()
        order = np.argsort(bid, kind="stable")
        starts = np.searchsorted(bid[order], np.arange(bid.max() + 2))
        for i in range(len(starts) - 1):
            idx = order[starts[i]:starts[i + 1]]
            for j in range(0, idx.size, chunk):
                sub = idx[j:j + chunk]
                out[sub] = self._block(pts[sub])
        return out

    def _block(self, p):
        lo, hi = p.min(axis=0), p.max(axis=0)
        qc = 0.5 * (lo + hi)
        qr = 0.5 * np.sqrt(((hi - lo) ** 2).sum())

        far_c, far_n = [], []
        active = np.arange(len(self.levels[0]["center"]))
        near_tris = None
        for li, L in enumerate(self.levels):
            d = L["center"][active] - qc
            dist = np.sqrt((d ** 2).sum(axis=1))
            far = dist > self.beta * (qr + L["radius"][active])
            if far.any():
                far_c.append(L["center"][active[far]])
                far_n.append(L["normal"][active[far]])
            near = active[~far]
            # child_* of each level indexes the next level (in the leaves,
            # the triangles).
            children = self._expand(L["child_order"], L["child_start"], near)
            if li + 1 < len(self.levels):
                active = children
            else:
                near_tris = children

        total = np.zeros(p.shape[0])
        if far_c:
            fc = np.concatenate(far_c)
            fn = np.concatenate(far_n)
            for s in range(0, len(fc), 512):
                d = fc[None, s:s + 512, :] - p[:, None, :]
                r2 = (d ** 2).sum(axis=2)
                total += ((d * fn[None, s:s + 512, :]).sum(axis=2) / (r2 * np.sqrt(r2))).sum(axis=1)
        if near_tris is not None and near_tris.size:
            step = max(1, int(400_000 // p.shape[0]))
            for s in range(0, near_tris.size, step):
                tt = near_tris[s:s + step]
                total += solid_angles(p, self.a[tt], self.b[tt], self.c[tt]).sum(axis=1)
        return total / FOUR_PI
