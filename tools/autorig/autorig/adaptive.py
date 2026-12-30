# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Adaptive signed distance field (octree), as in the paper (§3.1;
specification, section "Signed distance field").

Top-down construction: a cell is split if, at any of the 19 points that
would become new corners of its children, the exact distance differs from
the cell's trilinear interpolation by more than τ. Cells that certainly do
not touch the interior (φ(centre) > half diagonal) are not split. Leaves
store exact φ at their 8 corners; inside a leaf φ is trilinear.

- Exact distance: pruning by groups of triangles with bounding spheres.
- Sign: generalized winding number, but inherited without computing it when
  a point falls inside the surface-free ball of an already known corner (a
  corner at distance d has the same sign as everything closer than d).
Same query interface as SignedDistanceGrid.
"""
import numpy as np

from . import constants as C
from .geometry import WindingNumber, closest_point_on_triangles

_CORNERS = np.array([[dx, dy, dz] for dx in (0, 1) for dy in (0, 1) for dz in (0, 1)])
_LATTICE = np.array([[i, j, k] for i in range(3) for j in range(3) for k in range(3)])  # medio paso
_NEW = np.array([not (l % 2 == 0).all() for l in _LATTICE])                              # 19 nuevos
_CHILD_OF_CORNER = _LATTICE[~_NEW] // 2                                                   # esquinas


class DistanceQuery:
    """Exact (unsigned) distance from points to a triangle soup."""

    def __init__(self, a, b, c, cluster=1.0 / 64):
        self.a, self.b, self.c = a, b, c
        cen = (a + b + c) / 3
        keys = np.floor(cen / cluster).astype(np.int64)
        _, cid = np.unique(keys, axis=0, return_inverse=True)
        cid = cid.ravel()
        k = cid.max() + 1
        self.order = np.argsort(cid, kind="stable")
        self.start = np.searchsorted(cid[self.order], np.arange(k + 1))
        cnt = np.bincount(cid, minlength=k)
        self.center = np.stack([np.bincount(cid, weights=cen[:, i], minlength=k) for i in range(3)], 1) / cnt[:, None]
        rad = np.zeros(k)
        for p in (a, b, c):
            np.maximum.at(rad, cid, np.linalg.norm(p - self.center[cid], axis=1))
        self.radius = rad
        self.block = cluster
        # Supergroups (cells 4 times larger) for two-level pruning.
        skeys = np.floor(self.center / (4 * cluster)).astype(np.int64)
        _, sid = np.unique(skeys, axis=0, return_inverse=True)
        sid = sid.ravel(); ks = sid.max() + 1
        self.sorder = np.argsort(sid, kind="stable")
        self.sstart = np.searchsorted(sid[self.sorder], np.arange(ks + 1))
        w = np.bincount(sid, minlength=ks).astype(float)
        self.scenter = np.stack([np.bincount(sid, weights=self.center[:, i], minlength=ks) for i in range(3)], 1) / w[:, None]
        srad = np.zeros(ks)
        np.maximum.at(srad, sid, np.linalg.norm(self.center - self.scenter[sid], axis=1) + self.radius)
        self.sradius = srad

    def __call__(self, pts, ub=None, chunk=4096, pair_budget=4_000_000):
        """Exact distance from each point to the triangle soup.

        Per-point pruning: group k is only examined for p if its lower bound
        |c_k - p| - r_k does not exceed an upper bound of the distance: the
        smaller of min_k |c_k - p| + r_k and, if given, `ub` (e.g. the known
        distance of a neighbouring corner plus the distance between them)."""
        out = np.empty(len(pts))
        counts = np.diff(self.start)
        c2 = (self.center ** 2).sum(axis=1)
        for s0 in range(0, len(pts), chunk):
            p = pts[s0:s0 + chunk]
            n = len(p)
            # Nivel 1: supergrupos.
            sc2 = (self.scenter ** 2).sum(axis=1)
            sd = np.sqrt(np.maximum((p ** 2).sum(axis=1)[:, None] + sc2[None] - 2.0 * (p @ self.scenter.T), 0.0))
            bound = (sd + self.sradius[None]).min(axis=1)
            if ub is not None:
                bound = np.minimum(bound, ub[s0:s0 + chunk] + 1e-12)
            spi, ski = np.nonzero(sd - self.sradius[None] <= bound[:, None])
            # Level 2: the groups of the surviving supergroups.
            sr = np.diff(self.sstart)[ski]
            cpi = np.repeat(spi, sr)
            coff = np.arange(sr.sum()) - np.repeat(np.cumsum(sr) - sr, sr)
            cki = self.sorder[np.repeat(self.sstart[ski], sr) + coff]
            dc = np.sqrt(((p[cpi] - self.center[cki]) ** 2).sum(axis=1))
            tight = np.full(n, np.inf)
            np.minimum.at(tight, cpi, dc + self.radius[cki])
            bound = np.minimum(bound, tight)
            ok = dc - self.radius[cki] <= bound[cpi]
            pi, ki = cpi[ok], cki[ok]
            reps = counts[ki]
            best = np.full(len(p), np.inf)
            cum = np.cumsum(reps)
            b0 = 0
            while b0 < len(pi):
                base = cum[b0 - 1] if b0 else 0
                b1 = int(np.searchsorted(cum, base + pair_budget, side="right"))
                b1 = max(b1, b0 + 1)
                r = reps[b0:b1]
                P = np.repeat(pi[b0:b1], r)
                offs = np.arange(r.sum()) - np.repeat(np.cumsum(r) - r, r)
                T = self.order[np.repeat(self.start[ki[b0:b1]], r) + offs]
                cp = closest_point_on_triangles(p[P], self.a[T], self.b[T], self.c[T])
                d = np.sqrt(((cp - p[P]) ** 2).sum(axis=1))
                np.minimum.at(best, P, d)
                b0 = b1
            out[s0:s0 + chunk] = best
        return out


class SurfaceTooComplex(Exception):
    """The exposed (subdivided) surface is too large for the octree."""


class AdaptiveDistanceField:
    def __init__(self, vertices, triangles, tau=C.TAU, max_depth=9, min_depth=4,
                 ignore_buried=True, max_surface=20000, verbose=False):
        from .sdf import SignedDistanceGrid
        v = np.asarray(vertices, dtype=np.float64)
        t = np.asarray(triangles, dtype=np.int64)
        self.tau = tau
        self.D = max_depth
        self._verbose = verbose
        wn = WindingNumber(v, t)
        # Exposed surface (same logic as the uniform grid).
        helper = SignedDistanceGrid.__new__(SignedDistanceGrid)
        helper._wn, helper.h, helper._verbose = wn, 1.0 / 128, verbose
        if ignore_buried:
            a, b, c, self.surface_mask = helper._exposed(v, t)
        else:
            a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
            self.surface_mask = np.ones(len(t), dtype=bool)
        if len(a) > max_surface:
            raise SurfaceTooComplex(f"surface of {len(a)} triangles after subdividing the intersecting pieces")
        self._dist = DistanceQuery(a, b, c)
        self._wn = wn
        self.winding_evaluations = 0
        self._build(min_depth)
        del self._dist, self._wn

    def _log(self, *a):
        if self._verbose:
            print(*a)

    # ----------------------------------------------------------- construction
    def _signed(self, pts, anchors, anchor_vals):
        """Exact φ at pts. anchors (n, 8, 3) / anchor_vals (n, 8): known corners
        near each point, to inherit the sign and to bound the distance
        (|φ(corner)| + distance to the corner)."""
        ub = None
        if anchors is not None:
            dist = np.linalg.norm(anchors - pts[:, None, :], axis=2)
            ub = (np.abs(anchor_vals) + dist).min(axis=1)
        d = self._dist(pts, ub)
        sign = np.zeros(len(pts))
        if anchors is not None:
            inside_ball = dist < np.abs(anchor_vals) - 1e-12
            has = inside_ball.any(axis=1)
            k = inside_ball.argmax(axis=1)
            sign[has] = np.sign(anchor_vals[np.arange(len(pts)), k][has])
        need = sign == 0
        if need.any():
            self.winding_evaluations += int(need.sum())
            w = self._wn(pts[need], query_block=1.0 / 16)    # puntos dispersos: bloques grandes
            sign[need] = np.where(w > 0.5, -1.0, 1.0)
        return sign * d

    def _build(self, min_depth):
        D, S = self.D, 2 ** self.D
        # Root: cell [0,1]^3.
        lo = np.zeros((1, 3), dtype=np.int64)
        depth = np.zeros(1, dtype=np.int64)
        corner_pts = _CORNERS[None] * 1.0
        vals = self._signed(corner_pts[0], None, None)[None]
        leaves_lo, leaves_d, leaves_v = [], [], []
        while len(lo):
            d0 = depth[0]
            size_i = S >> d0                                 # side in units of the maximum depth
            size = size_i / S
            if d0 == D:                                       # maximum depth: leaves
                leaves_lo.append(lo); leaves_d.append(depth); leaves_v.append(vals)
                break
            # The 19 new points of the 3x3x3 lattice of each cell.
            new_i = lo[:, None, :] + _LATTICE[_NEW][None] * (size_i // 2)
            keys = (new_i[..., 0] * (S + 1) + new_i[..., 1]) * (S + 1) + new_i[..., 2]
            ukeys, inv = np.unique(keys.ravel(), return_inverse=True)
            first = np.zeros(len(ukeys), dtype=np.int64)
            first[inv[::-1]] = np.arange(inv.size)[::-1]
            cell_of = first // _NEW.sum()
            upts_i = new_i.reshape(-1, 3)[first]
            upts = upts_i / S
            anchors = (lo[cell_of][:, None, :] + _CORNERS[None] * size_i) / S
            nv = self._signed(upts, anchors, vals[cell_of])
            newv = nv[inv].reshape(len(lo), -1)                  # (n, 19)
            # Interpolation error at the 19 points.
            f = _LATTICE[_NEW] / 2.0                              # (19, 3) in [0,1]
            wts = np.stack([np.where(c[0], f[:, 0], 1 - f[:, 0]) * np.where(c[1], f[:, 1], 1 - f[:, 1])
                            * np.where(c[2], f[:, 2], 1 - f[:, 2]) for c in _CORNERS], axis=1)  # (19, 8)
            interp = vals @ wts.T
            err = np.abs(interp - newv).max(axis=1)
            center_val = newv[:, list(np.flatnonzero(_NEW)).index(13)]
            outside = center_val > np.sqrt(3) * size / 2
            split = ((err > self.tau) | (d0 < min_depth)) & ~outside & (d0 < D)
            # Hojas.
            leaf = ~split
            leaves_lo.append(lo[leaf]); leaves_d.append(depth[leaf]); leaves_v.append(vals[leaf])
            if not split.any():
                break
            # Children: values at the 27 positions.
            full = np.zeros((split.sum(), 27))
            full[:, ~_NEW] = vals[split][:, [np.flatnonzero((_CORNERS == c).all(1))[0] for c in _CHILD_OF_CORNER]]
            full[:, _NEW] = newv[split]
            lat = _LATTICE
            child_lo, child_v = [], []
            for c in _CORNERS:
                child_lo.append(lo[split] + c * (size_i // 2))
                idx = [int(np.flatnonzero((lat == c + q).all(1))[0]) for q in _CORNERS]
                child_v.append(full[:, idx])
            lo = np.concatenate(child_lo)
            vals = np.concatenate(child_v)
            depth = np.full(len(lo), d0 + 1)
            self._log(f"  depth {d0 + 1}: {len(lo)} cells, {len(ukeys)} new points")
        self.leaf_lo = np.concatenate(leaves_lo)
        self.leaf_depth = np.concatenate(leaves_d)
        self.leaf_vals = np.concatenate(leaves_v)
        self._index()
        self._log(f"  leaves: {len(self.leaf_lo)}, winding evaluated at {self.winding_evaluations} points")

    def _index(self):
        S = 2 ** self.D
        self.leaf_size = (S >> self.leaf_depth) / S
        self._levels = []
        for d in np.unique(self.leaf_depth):
            sel = np.flatnonzero(self.leaf_depth == d)
            cell = self.leaf_lo[sel] // (S >> d)
            n = 2 ** d
            key = (cell[:, 0] * n + cell[:, 1]) * n + cell[:, 2]
            o = np.argsort(key)
            self._levels.append((int(d), key[o], sel[o]))

    # ---------------------------------------------------------- persistencia
    def save(self, path):
        np.savez_compressed(path, kind="adaptive", leaf_lo=self.leaf_lo, leaf_depth=self.leaf_depth,
                            leaf_vals=self.leaf_vals, max_depth=self.D, tau=self.tau,
                            surface_mask=self.surface_mask)

    @classmethod
    def load(cls, path):
        d = np.load(path)
        g = cls.__new__(cls)
        g.leaf_lo, g.leaf_depth, g.leaf_vals = d["leaf_lo"], d["leaf_depth"], d["leaf_vals"]
        g.D, g.tau, g.surface_mask = int(d["max_depth"]), float(d["tau"]), d["surface_mask"]
        g._verbose = False
        g._index()
        return g

    # -------------------------------------------------------------- consultas
    def _leaf_of(self, q):
        out = np.full(len(q), -1, dtype=np.int64)
        for d, keys, sel in self._levels:
            n = 2 ** d
            cell = np.minimum(np.floor(q * n).astype(np.int64), n - 1)
            key = (cell[:, 0] * n + cell[:, 1]) * n + cell[:, 2]
            pos = np.minimum(np.searchsorted(keys, key), len(keys) - 1)
            hit = keys[pos] == key
            out[hit] = sel[pos[hit]]
        return out

    def _locate(self, p):
        p = np.atleast_2d(np.asarray(p, dtype=np.float64))
        q = np.clip(p, 0.0, 1.0)
        outside = np.linalg.norm(p - q, axis=1)
        leaf = self._leaf_of(q)
        S = 2 ** self.D
        size = self.leaf_size[leaf]
        u = np.clip((q - self.leaf_lo[leaf] / S) / size[:, None], 0.0, 1.0)
        return leaf, u, size, outside

    def value(self, p):
        leaf, u, _, outside = self._locate(p)
        V = self.leaf_vals[leaf]
        x, y, z = u[:, 0:1], u[:, 1:2], u[:, 2:3]
        w = np.concatenate([(x if c[0] else 1 - x) * (y if c[1] else 1 - y) * (z if c[2] else 1 - z)
                            for c in _CORNERS], axis=1)
        return (w * V).sum(axis=1) + outside

    def gradient(self, p):
        leaf, u, size, _ = self._locate(p)
        V = self.leaf_vals[leaf]
        x, y, z = u[:, 0], u[:, 1], u[:, 2]
        g = np.zeros((len(V), 3))
        for k, c in enumerate(_CORNERS):
            wx, wy, wz = (x if c[0] else 1 - x), (y if c[1] else 1 - y), (z if c[2] else 1 - z)
            sx, sy, sz = (1 if c[0] else -1), (1 if c[1] else -1), (1 if c[2] else -1)
            g[:, 0] += sx * wy * wz * V[:, k]
            g[:, 1] += wx * sy * wz * V[:, k]
            g[:, 2] += wx * wy * sz * V[:, k]
        return g / size[:, None]

    def visible(self, a, b, tol=C.VISIBILITY_TOL, samples=C.VISIBILITY_SAMPLES):
        from .sdf import SignedDistanceGrid
        return SignedDistanceGrid.visible(self, a, b, tol, samples)

    def medial_cells(self, min_depth):
        """Leaves with some point deeper than min_depth: (lo (n,3), side (n,))."""
        keep = self.leaf_vals.min(axis=1) < -min_depth
        S = 2 ** self.D
        return self.leaf_lo[keep] / S, self.leaf_size[keep]

    def sample_grid(self, res=128):
        """φ on a uniform grid (for previews and checks)."""
        idx = np.arange(res + 1) / res
        X, Y, Z = np.meshgrid(idx, idx, idx, indexing="ij")
        P = np.stack([X.ravel(), Y.ravel(), Z.ravel()], axis=1)
        out = np.concatenate([self.value(P[s:s + 500_000]) for s in range(0, len(P), 500_000)])
        return out.reshape(res + 1, res + 1, res + 1)
