# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Signed distance field φ on a uniform grid of the unit cube.

φ < 0 inside the character, φ > 0 outside. Exact values at the nodes,
trilinear interpolation between them (the specification allows it instead
of the paper's adaptive octree).

Construction:
1. Exact distance in a narrow band around each triangle.
2. Propagation of the closest triangle from node to node; each node stores
   the exact distance to a candidate triangle (usually the closest).
3. Sign by generalized winding number: exact near the surface and
   interpolated from a coarse grid far from it, where it is smooth.
"""
import numpy as np

from .geometry import WindingNumber, point_triangle_distance, subdivide_to_size


class SignedDistanceGrid:
    # Size of the initial subdivision of a surface with buried parts, in
    # cells; doubtful pieces are subdivided further anyway.
    subdivide_cells = 4.0     # 2 gives the most faithful result; 4 is ~35 % faster (mean differences 1.5e-4)

    def __init__(self, vertices, triangles, resolution=128, coarse_stride=None,
                 seed_radius=1.5, ignore_buried=True, verbose=False):
        if resolution % 4:
            raise ValueError("resolution must be a multiple of 4")
        self.res = int(resolution)
        self.h = 1.0 / self.res
        self.R = self.res + 1
        v = np.asarray(vertices, dtype=np.float64)
        t = np.asarray(triangles, dtype=np.int64)
        self._verbose = bool(verbose)
        self._wn = WindingNumber(v, t)
        # Surface triangles: those buried inside another piece (meshes
        # made of intersecting pieces) do not count for the distance.
        if ignore_buried:
            self._a, self._b, self._c, self.surface_mask = self._exposed(v, t)
        else:
            self._a, self._b, self._c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
            self.surface_mask = np.ones(len(t), dtype=bool)

        n = self.R ** 3
        self._dist = np.full(n, np.inf)
        self._tri = np.full(n, -1, dtype=np.int64)
        self._seed(seed_radius * self.h)
        self._propagate()
        if coarse_stride is None:
            # Picks the coarse grid that minimizes the number of evaluations.
            cost = {}
            for st in (2, 4):
                band = np.count_nonzero(self._dist < np.sqrt(3) * st * self.h)
                cost[st] = (self.res // st + 1) ** 3 + band
            coarse_stride = min(cost, key=cost.get)
        winding = self._winding(v, t, coarse_stride)
        sign = np.where(winding > 0.5, -1.0, 1.0)
        self.winding = winding.reshape(self.R, self.R, self.R)
        self.values = (sign * self._dist).reshape(self.R, self.R, self.R)
        del self._dist, self._tri, self._wn

    def _exposed(self, v, t, offset=1e-4, threshold=0.5, max_depth=4):
        """Part of the surface exposed to the outside, as a triangle soup.

        The winding number is discontinuous right on the surface, so it is
        evaluated at points moved slightly outwards along the normal: there
        it is ~0 if the point is outside and ~1 or more if it is buried
        inside another piece. Each triangle is tested at its centroid and at
        three points towards its vertices: if all are exposed it is kept, if
        none is it is dropped, and if mixed it is split into four and tested
        again (up to `max_depth` levels), so that large triangles that only
        poke out a little do not drag buried parts along.

        Returns (a, b, c, mask): the soup and, per original triangle, whether
        any part of it is exposed."""
        a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
        origin = np.arange(len(t))
        bary = np.array([[2, 2, 2], [4, 1, 1], [1, 4, 1], [1, 1, 4]], float) / 6.0

        def probe(a, b, c):
            nrm = np.cross(b - a, c - a)
            ln = np.linalg.norm(nrm, axis=1, keepdims=True)
            nrm = np.divide(nrm, ln, out=np.zeros_like(nrm), where=ln > 0)
            pts = np.concatenate([w[0] * a + w[1] * b + w[2] * c + offset * nrm for w in bary])
            return self._wn(pts).reshape(len(bary), len(a)) < threshold

        exp0 = probe(a, b, c)
        if exp0.all():
            # Mesh without detectable buried parts: used as it is.
            self._log("  buried triangles ignored: 0")
            return a, b, c, np.ones(len(t), dtype=bool)
        # There are intersecting pieces: near the areas with buried parts the
        # surface is subdivided to the cell size, so that no large
        # triangle hides a buried part. Far away, it is left as it is.
        near = self._near_buried(a, b, c, ~exp0.all(axis=0), 2 * self.h)
        sa, sb, sc, so = subdivide_to_size(a[near], b[near], c[near], self.subdivide_cells * self.h)
        keep_far = np.flatnonzero(~near)
        a, b, c = np.concatenate([a[keep_far], sa]), np.concatenate([b[keep_far], sb]), np.concatenate([c[keep_far], sc])
        origin = np.concatenate([keep_far, np.flatnonzero(near)[so]])
        keep_a, keep_b, keep_c, keep_o = [], [], [], []
        for level in range(max_depth + 1):
            if len(a) == 0:
                break
            exp = probe(a, b, c)
            full = exp.all(axis=0)
            mixed = exp.any(axis=0) & ~full
            if level == max_depth:
                full = exp[0]                       # last level: the centroid decides
                mixed[:] = False
            keep_a.append(a[full]); keep_b.append(b[full]); keep_c.append(c[full])
            keep_o.append(origin[full])
            a, b, c, origin = a[mixed], b[mixed], c[mixed], origin[mixed]
            ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
            a, b, c = (np.concatenate([a, ab, ca, ab]), np.concatenate([ab, b, bc, bc]),
                       np.concatenate([ca, bc, c, ca]))
            origin = np.tile(origin, 4)
        A, B, Cc = np.concatenate(keep_a), np.concatenate(keep_b), np.concatenate(keep_c)
        mask = np.zeros(len(t), dtype=bool)
        mask[np.concatenate(keep_o)] = True
        self._log(f"  buried triangles ignored: {(~mask).sum()} of {len(t)} "
                  f"(surface soup: {len(A)} triangles)")
        return A, B, Cc, mask

    @staticmethod
    def _near_buried(a, b, c, bad, margin, n=64):
        """Triangles whose bounding box touches that of some triangle with
        buried parts (enlarged by `margin`). n³ grid of marks with a
        summed-area table to query boxes in O(1)."""
        lo = np.minimum(np.minimum(a, b), c)
        hi = np.maximum(np.maximum(a, b), c)
        cell = lambda x: np.clip(np.floor(x * n).astype(np.int64), 0, n - 1)
        mark = np.zeros((n, n, n), dtype=np.int64)
        for l, h in zip(cell(lo[bad] - margin), cell(hi[bad] + margin)):
            mark[l[0]:h[0] + 1, l[1]:h[1] + 1, l[2]:h[2] + 1] = 1
        S = np.zeros((n + 1, n + 1, n + 1), dtype=np.int64)
        S[1:, 1:, 1:] = mark.cumsum(0).cumsum(1).cumsum(2)
        l, h = cell(lo), cell(hi) + 1
        tot = (S[h[:, 0], h[:, 1], h[:, 2]] - S[l[:, 0], h[:, 1], h[:, 2]] - S[h[:, 0], l[:, 1], h[:, 2]]
               - S[h[:, 0], h[:, 1], l[:, 2]] + S[l[:, 0], l[:, 1], h[:, 2]] + S[l[:, 0], h[:, 1], l[:, 2]]
               + S[h[:, 0], l[:, 1], l[:, 2]] - S[l[:, 0], l[:, 1], l[:, 2]])
        return tot > 0

    def _log(self, *args):
        if self._verbose:
            print(*args)

    def _node_points(self, flat):
        R = self.R
        ix, rem = np.divmod(flat, R * R)
        iy, iz = np.divmod(rem, R)
        return np.stack([ix, iy, iz], axis=1) * self.h

    def _try_update(self, nodes, tris):
        """Computes node-triangle distances and keeps those that improve.

        Returns the updated nodes (unique)."""
        if nodes.size == 0:
            return nodes
        p = self._node_points(nodes)
        d = point_triangle_distance(p, self._a[tris], self._b[tris], self._c[tris])
        better = d < self._dist[nodes] - 1e-12
        nodes, tris, d = nodes[better], tris[better], d[better]
        order = np.argsort(d, kind="stable")
        nodes, tris, d = nodes[order], tris[order], d[order]
        nodes, first = np.unique(nodes, return_index=True)
        self._dist[nodes] = d[first]
        self._tri[nodes] = tris[first]
        return nodes

    def _seed(self, r0, max_pairs=2_000_000):
        h, R = self.h, self.R
        lo = np.minimum(np.minimum(self._a, self._b), self._c) - r0
        hi = np.maximum(np.maximum(self._a, self._b), self._c) + r0
        i0 = np.clip(np.ceil(lo / h), 0, R - 1).astype(np.int64)
        i1 = np.clip(np.floor(hi / h), 0, R - 1).astype(np.int64)
        cnt = np.maximum(i1 - i0 + 1, 0)
        npairs = cnt.prod(axis=1)
        csum = np.cumsum(npairs)
        start = 0
        while start < len(npairs):
            base = csum[start - 1] if start else 0
            stop = int(np.searchsorted(csum, base + max_pairs, side="right"))
            stop = max(stop, start + 1)
            sl = slice(start, stop)
            tri = np.repeat(np.arange(start, stop), npairs[sl])
            offs = np.concatenate([[0], np.cumsum(npairs[sl])[:-1]])
            local = np.arange(tri.size) - np.repeat(offs, npairs[sl])
            c = cnt[tri]
            ix = i0[tri, 0] + local // (c[:, 1] * c[:, 2])
            iy = i0[tri, 1] + (local // c[:, 2]) % c[:, 1]
            iz = i0[tri, 2] + local % c[:, 2]
            self._try_update((ix * R + iy) * R + iz, tri)
            start = stop
        self._log(f"  semillas: {np.isfinite(self._dist).sum()} nodos")

    def _propagate(self):
        R = self.R
        frontier = np.flatnonzero(self._tri >= 0)
        steps = 0
        while frontier.size:
            ix, rem = np.divmod(frontier, R * R)
            iy, iz = np.divmod(rem, R)
            nodes, tris = [], []
            for coord, stride in ((ix, R * R), (iy, R), (iz, 1)):
                for delta in (-1, 1):
                    ok = (coord + delta >= 0) & (coord + delta < R)
                    nodes.append(frontier[ok] + delta * stride)
                    tris.append(self._tri[frontier[ok]])
            frontier = self._try_update(np.concatenate(nodes), np.concatenate(tris))
            steps += 1
        self._log(f"  propagation: {steps} steps")

    def _winding(self, v, t, stride):
        R, h = self.R, self.h
        wn = self._wn
        # Rejilla gruesa completa.
        cidx = np.arange(0, R, stride)
        Rc = cidx.size
        gx, gy, gz = np.meshgrid(cidx, cidx, cidx, indexing="ij")
        coarse_pts = np.stack([gx.ravel(), gy.ravel(), gz.ravel()], axis=1) * h
        wc = wn(coarse_pts, query_block=1.0 / 16).reshape(Rc, Rc, Rc)
        self._log(f"  winding grueso: {Rc ** 3} puntos")

        # Trilinear interpolation of the coarse grid at all fine nodes.
        f = np.arange(R) / stride
        i = np.minimum(np.floor(f).astype(np.int64), Rc - 2)
        u = f - i
        w = np.zeros((R, R, R))
        for dx in (0, 1):
            wx = u if dx else 1 - u
            for dy in (0, 1):
                wy = u if dy else 1 - u
                for dz in (0, 1):
                    wz = u if dz else 1 - u
                    w += (wx[:, None, None] * wy[None, :, None] * wz[None, None, :]
                          * wc[np.ix_(i + dx, i + dy, i + dz)])
        w = w.ravel()

        # Near the surface interpolation is not good enough: exact evaluation.
        band = np.flatnonzero(self._dist < np.sqrt(3) * stride * h)
        w[band] = wn(self._node_points(band))
        self._log(f"  exact winding in band: {band.size} nodes")
        return w

    # ------------------------------------------------------------ persistence
    def save(self, path):
        """Saves the grid in a .npz (values, winding, surface mask)."""
        np.savez_compressed(path, values=self.values, winding=self.winding,
                            surface_mask=self.surface_mask)

    @classmethod
    def load(cls, path):
        d = np.load(path)
        return cls.from_values(d["values"], d["winding"], d["surface_mask"])

    @classmethod
    def from_values(cls, values, winding=None, surface_mask=None):
        """Creates the query from an already computed grid."""
        g = cls.__new__(cls)
        g.values = np.asarray(values, dtype=np.float64)
        g.R = g.values.shape[0]
        g.res = g.R - 1
        g.h = 1.0 / g.res
        g.winding = winding
        g.surface_mask = surface_mask
        return g

    def medial_cells(self, min_depth):
        """Cells with some point deeper than min_depth: (lo (n,3), side (n,))."""
        V, res = self.values, self.res
        cmin = V[:-1, :-1, :-1]
        for dx in (0, 1):
            for dy in (0, 1):
                for dz in (0, 1):
                    cmin = np.minimum(cmin, V[dx:res + dx, dy:res + dy, dz:res + dz])
        cells = np.argwhere(cmin < -min_depth)
        return cells * self.h, np.full(len(cells), self.h)

    # ---------------------------------------------------------------- queries
    def _locate(self, p):
        p = np.atleast_2d(np.asarray(p, dtype=np.float64))
        q = np.clip(p, 0.0, 1.0)
        outside = np.linalg.norm(p - q, axis=1)
        g = q / self.h
        i = np.minimum(np.floor(g).astype(np.int64), self.res - 1)
        return i, g - i, outside

    def _corners(self, i):
        V = self.values
        return {(dx, dy, dz): V[i[:, 0] + dx, i[:, 1] + dy, i[:, 2] + dz]
                for dx in (0, 1) for dy in (0, 1) for dz in (0, 1)}

    def value(self, p):
        """φ(p). Outside the cube it adds the distance to the cube (always positive)."""
        i, u, outside = self._locate(p)
        c = self._corners(i)
        x, y, z = u[:, 0], u[:, 1], u[:, 2]
        val = 0.0
        for (dx, dy, dz), cv in c.items():
            val = val + ((x if dx else 1 - x) * (y if dy else 1 - y)
                         * (z if dz else 1 - z) * cv)
        return val + outside

    def gradient(self, p):
        """Analytic ∇φ of the trilinear cell containing p. Shape (N, 3)."""
        i, u, _ = self._locate(p)
        c = self._corners(i)
        x, y, z = u[:, 0], u[:, 1], u[:, 2]
        gx = gy = gz = 0.0
        for (dx, dy, dz), cv in c.items():
            wx, wy, wz = (x if dx else 1 - x), (y if dy else 1 - y), (z if dz else 1 - z)
            sx, sy, sz = (1 if dx else -1), (1 if dy else -1), (1 if dz else -1)
            gx = gx + sx * wy * wz * cv
            gy = gy + wx * sy * wz * cv
            gz = gz + wx * wy * sz * cv
        return np.stack([gx, gy, gz], axis=1) / self.h

    def visible(self, a, b, tol=0.002, samples=100):
        """Does the segment a→b stay inside the character (with tolerance)?

        The points a + k(b - a)/samples, k = 1..samples+1 are sampled (the
        last one lies one step beyond b, as in the reference). It is false if
        any has φ > tol before the early-exit condition
        φ(point) + φ(b) + remaining length ≤ tol is met.
        a, b: (N, 3). Returns (N,) bool.
        """
        a = np.atleast_2d(a)
        b = np.atleast_2d(b)
        k = np.arange(1, samples + 2) / samples
        pts = a[:, None, :] + k[None, :, None] * (b - a)[:, None, :]
        n = a.shape[0]
        phi = self.value(pts.reshape(-1, 3)).reshape(n, -1)
        phib = self.value(b)
        remaining = np.linalg.norm(b - a, axis=1)[:, None] * np.abs(1 - k)[None, :]
        bad = phi > tol
        early = (phi + phib[:, None] + remaining) <= tol
        big = samples + 2
        first_bad = np.where(bad.any(axis=1), bad.argmax(axis=1), big)
        first_ok = np.where(early.any(axis=1), early.argmax(axis=1), big)
        # At each point the "outside" test comes before the early-exit test.
        return (first_bad > first_ok) | (first_bad == big)
