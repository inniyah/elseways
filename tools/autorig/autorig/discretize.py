# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Discretization of the interior (paper §3.1; specification, section
"Discretization: medial surface, spheres and graph").

1. Sample of the medial surface: points on cell faces where the gradient of
   φ changes sharply.
2. Sphere packing on those points, from the deepest to the shallowest.
3. Graph between sphere centres: intersecting spheres, or Gabriel edges
   that stay well inside the body.
4. Shortest paths between all pairs of vertices.
"""
from dataclasses import dataclass

import numpy as np

from . import constants as C


# --------------------------------------------------------------------- medial
def _cube_offsets(half):
    s = np.array([-1.0, 1.0])
    return np.stack(np.meshgrid(s, s, s, indexing="ij"), axis=-1).reshape(8, 3) * half


def _min_pairwise_cos(sdf, centers, half):
    """Minimum cosine between the gradients at the 8 corners of a cube of
    half side `half` centred at each point. A zero gradient counts as 0."""
    half = np.asarray(half, dtype=float)
    if half.ndim == 0:
        offs = _cube_offsets(float(half))[None]
    else:
        offs = _cube_offsets(1.0)[None] * half.reshape(-1, 1, 1)
    pts = (centers[:, None, :] + offs).reshape(-1, 3)
    g = sdf.gradient(pts).reshape(-1, 8, 3)
    n = np.linalg.norm(g, axis=2, keepdims=True)
    zero = n[..., 0] == 0
    u = np.divide(g, n, out=np.zeros_like(g), where=n > 0)
    cos = np.einsum("pij,pkj->pik", u, u)
    cos[zero[:, :, None] | zero[:, None, :]] = 0.0
    return cos.min(axis=(1, 2))


def medial_points(sdf, tau=C.TAU, min_cos=C.MEDIAL_MIN_COS, chunk=200_000):
    """Sample of the medial surface. Returns (points (M, 3), depth (M,)).

    Works with any field that provides medial_cells(): the uniform grid or
    the adaptive octree (cells of different sizes)."""
    min_depth = 2 * tau
    lo, size = sdf.medial_cells(min_depth)
    if len(lo) == 0:
        return np.zeros((0, 3)), np.zeros(0)

    # Quick rejection: the same test at the cell centre with a half side
    # equal to half of its diagonal.
    centers = lo + size[:, None] / 2
    keep = np.zeros(len(lo), dtype=bool)
    for s in range(0, len(lo), chunk):
        sl = slice(s, s + chunk)
        keep[sl] = _min_pairwise_cos(sdf, centers[sl], (0.5 * np.sqrt(3) * size[sl])[:, None]) <= min_cos
    lo, size = lo[keep], size[keep]

    # Points on the six faces of each cell, on a lattice of step ≤ τ.
    pts = []
    for sz in np.unique(size):
        cl = lo[size == sz]
        n = int(np.ceil(sz / tau - 1e-9))
        a = np.arange(n + 1)
        A, B = np.meshgrid(a, a, indexing="ij")
        A, B = A.ravel(), B.ravel()
        face = []
        for axis in range(3):
            others = [ax for ax in range(3) if ax != axis]
            for side in (0, n):
                f = np.zeros((A.size, 3))
                f[:, axis] = side
                f[:, others[0]] = A
                f[:, others[1]] = B
                face.append(f)
        face = np.unique(np.concatenate(face), axis=0) * (sz / n)
        pts.append((cl[:, None, :] + face[None]).reshape(-1, 3))
    pts = np.concatenate(pts)
    pts = np.unique(np.round(pts, 9), axis=0)                       # caras compartidas

    out_p, out_d = [], []
    probe = C.GRADIENT_PROBE * tau
    for s in range(0, len(pts), chunk):
        p = pts[s:s + chunk]
        depth = -sdf.value(p)
        deep = depth > min_depth
        p, depth = p[deep], depth[deep]
        if len(p):
            ok = _min_pairwise_cos(sdf, p, probe) <= min_cos
            out_p.append(p[ok])
            out_d.append(depth[ok])
    if not out_p:
        return np.zeros((0, 3)), np.zeros(0)
    return np.concatenate(out_p), np.concatenate(out_d)


# -------------------------------------------------------------------- spheres
def pack_spheres(points, depths, max_spheres=C.MAX_SPHERES, batch=4096):
    """Greedy packing: from the deepest to the shallowest, a point is
    accepted if it is not strictly inside any accepted sphere; its sphere
    has a radius equal to its depth. Returns (centres, radii)."""
    order = np.argsort(-depths, kind="stable")
    P, D = points[order], depths[order]
    centers = np.zeros((0, 3))
    radii = np.zeros(0)
    for s in range(0, len(P), batch):
        if len(radii) >= max_spheres:
            break
        p, d = P[s:s + batch], D[s:s + batch]
        # Drops in bulk what the existing spheres already cover.
        if len(radii):
            dist = np.linalg.norm(p[:, None, :] - centers[None], axis=2)
            free = ~(dist < radii[None]).any(axis=1)
            p, d = p[free], d[free]
        new_c, new_r = [], []
        for i in range(len(p)):
            if new_c:
                nc = np.asarray(new_c)
                if (np.linalg.norm(nc - p[i], axis=1) < np.asarray(new_r)).any():
                    continue
            new_c.append(p[i])
            new_r.append(d[i])
            if len(radii) + len(new_r) >= max_spheres:
                break
        if new_c:
            centers = np.concatenate([centers, np.asarray(new_c)])
            radii = np.concatenate([radii, np.asarray(new_r)])
    return centers, radii


# ---------------------------------------------------------------------- graph
def build_edges(sdf, centers, radii, samples=C.EDGE_DEPTH_SAMPLES):
    """Edges (i < j): intersecting spheres, or Gabriel edges whose segment
    stays at depth ≥ ½·min(r_i, r_j) at all its points."""
    n = len(centers)
    diff = centers[:, None, :] - centers[None]
    dist = np.linalg.norm(diff, axis=2)
    iu, ju = np.triu_indices(n, k=1)
    intersect = dist[iu, ju] < radii[iu] + radii[ju]

    # Gabriel: no other centre c strictly inside the sphere of
    # diameter ab, i.e. (c - a)·(c - b) ≥ 0 for every c.
    gabriel = np.zeros((n, n), dtype=bool)
    sq = (centers ** 2).sum(axis=1)
    for a in range(n):
        U = centers - centers[a]                       # c - a
        uu = sq - 2 * centers @ centers[a] + sq[a]     # |c - a|²
        # M[b, c] = |c - a|² - (c - a)·(b - a)
        M = uu[None, :] - U @ U.T
        gabriel[a] = ~(M < -1e-15).any(axis=1)
    gab = gabriel[iu, ju] & gabriel[ju, iu] & ~intersect

    cand = np.flatnonzero(gab)
    deep = np.zeros(len(iu), dtype=bool)
    if cand.size:
        a, b = centers[iu[cand]], centers[ju[cand]]
        t = np.linspace(0.0, 1.0, samples)
        pts = a[:, None, :] + t[None, :, None] * (b - a)[:, None, :]
        phi = sdf.value(pts.reshape(-1, 3)).reshape(len(cand), samples)
        need = 0.5 * np.minimum(radii[iu[cand]], radii[ju[cand]])
        deep[cand] = phi.max(axis=1) < -need
    keep = intersect | deep
    return np.stack([iu[keep], ju[keep]], axis=1), intersect[keep]


def all_pairs_shortest_paths(n, edges, lengths):
    """Vectorized Floyd-Warshall. Returns (dist (n, n), next (n, n)):
    next[i, j] is the vertex following i on a shortest path to j
    (-1 if there is no path)."""
    D = np.full((n, n), np.inf)
    np.fill_diagonal(D, 0.0)
    nxt = np.full((n, n), -1, dtype=np.int64)
    np.fill_diagonal(nxt, np.arange(n))
    i, j = edges[:, 0], edges[:, 1]
    D[i, j] = D[j, i] = lengths
    nxt[i, j] = j
    nxt[j, i] = i
    for k in range(n):
        cand = D[:, k:k + 1] + D[k:k + 1, :]
        better = cand < D
        if better.any():
            D = np.where(better, cand, D)
            nxt = np.where(better, nxt[:, k:k + 1], nxt)
    return D, nxt


class InflatedField:
    """View of a distance field "inflated" by δ: φ' = φ − δ. The medial
    surface (where the gradient is discontinuous) does not move, but all
    depths grow by δ, so parts thinner than 2τ can enter the graph. Only
    for the discretization (own design)."""

    def __init__(self, sdf, delta):
        self.sdf, self.delta = sdf, float(delta)

    def value(self, p):
        return self.sdf.value(p) - self.delta

    def gradient(self, p):
        return self.sdf.gradient(p)

    def medial_cells(self, min_depth):
        return self.sdf.medial_cells(min_depth - self.delta)


@dataclass
class Discretization:
    medial: np.ndarray          # (M, 3) sample of the medial surface
    medial_depth: np.ndarray    # (M,)
    centers: np.ndarray         # (n, 3) graph vertices
    radii: np.ndarray           # (n,)
    edges: np.ndarray           # (e, 2)
    edge_intersect: np.ndarray  # (e,) True if the edge comes from intersecting spheres
    dist: np.ndarray            # (n, n) shortest path length (inf if none)
    next_hop: np.ndarray        # (n, n)
    dropped: int = 0            # vertices dropped (small components)

    def path(self, a, b):
        """Sequence of vertices of a shortest path from a to b ([] if none)."""
        if self.next_hop[a, b] < 0:
            return []
        out = [a]
        while a != b:
            a = int(self.next_hop[a, b])
            out.append(a)
        return out

    def neighbors(self):
        """Adjacency list."""
        adj = [[] for _ in range(len(self.centers))]
        for i, j in self.edges:
            adj[i].append(int(j))
            adj[j].append(int(i))
        return adj

    def components(self):
        """Connected component label of each vertex."""
        return np.unique(np.isfinite(self.dist), axis=0, return_inverse=True)[1].ravel()


def discretize(sdf, tau=C.TAU, max_spheres=C.MAX_SPHERES, keep_largest=True):
    """Full discretization. With keep_largest the small components of the
    graph are dropped (tips of horns or tails too thin): no joint could be
    placed on them, because they would be unreachable."""
    medial, depth = medial_points(sdf, tau)
    centers, radii = pack_spheres(medial, depth, max_spheres)
    edges, inter = build_edges(sdf, centers, radii)
    lengths = np.linalg.norm(centers[edges[:, 0]] - centers[edges[:, 1]], axis=1)
    dist, nxt = all_pairs_shortest_paths(len(centers), edges, lengths)
    disc = Discretization(medial, depth, centers, radii, edges, inter, dist, nxt)
    if keep_largest and len(centers):
        lab = disc.components()
        main = np.argmax(np.bincount(lab))
        keep = np.flatnonzero(lab == main)
        if keep.size < len(centers):
            remap = np.full(len(centers), -1)
            remap[keep] = np.arange(keep.size)
            e = remap[edges]
            ok = (e >= 0).all(axis=1)
            sub_next = nxt[np.ix_(keep, keep)]
            disc = Discretization(medial, depth, centers[keep], radii[keep], e[ok], inter[ok],
                                  dist[np.ix_(keep, keep)], remap[sub_next])
            disc.dropped = len(centers) - keep.size
    return disc
