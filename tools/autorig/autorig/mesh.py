# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""OBJ mesh loading, vertex welding, diagnosis and normalization."""
from dataclasses import dataclass, field

import numpy as np


@dataclass
class Mesh:
    """Welded triangle mesh.

    vertices:   (n, 3) unique positions.
    triangles:  (m, 3) indices into `vertices`.
    source_map: (n_original,) for each vertex of the original file, the index
                of the welded vertex it corresponds to. Lets weights be mapped
                back to the original numbering (UV seams included).
    """
    vertices: np.ndarray
    triangles: np.ndarray
    source_map: np.ndarray = field(default=None)

    def __post_init__(self):
        if self.source_map is None:
            self.source_map = np.arange(len(self.vertices))


def load_obj(path):
    """Reads the positions and faces of an OBJ. Ignores UVs, normals and materials.

    Polygons are fan-triangulated. Returns (vertices, triangles) unwelded,
    with the file's numbering.
    """
    verts, tris = [], []
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            parts = line.split()
            if not parts:
                continue
            if parts[0] == "v":
                verts.append([float(x) for x in parts[1:4]])
            elif parts[0] == "f":
                idx = []
                for tok in parts[1:]:
                    i = int(tok.split("/")[0])
                    idx.append(i - 1 if i > 0 else len(verts) + i)
                for k in range(1, len(idx) - 1):
                    tris.append([idx[0], idx[k], idx[k + 1]])
    return np.array(verts, dtype=np.float64), np.array(tris, dtype=np.int64).reshape(-1, 3)


def weld(vertices, triangles, rel_tol=1e-7):
    """Merges vertices that share a position and cleans invalid triangles.

    Removes degenerate triangles (repeated indices after welding) and
    duplicate triangles. Returns a Mesh with `source_map`.
    """
    v = np.asarray(vertices, dtype=np.float64)
    scale = max(np.ptp(v, axis=0).max(), 1e-12)
    keys = np.round(v / (scale * rel_tol)).astype(np.int64)
    _, first, inverse = np.unique(keys, axis=0, return_index=True, return_inverse=True)
    inverse = inverse.ravel()
    # Keeps the order of first appearance so that the numbering is stable.
    order = np.argsort(first)
    rank = np.empty_like(order)
    rank[order] = np.arange(order.size)
    new_v = v[first[order]]
    source_map = rank[inverse]

    t = source_map[np.asarray(triangles, dtype=np.int64)]
    ok = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])
    t = t[ok]
    # Duplicates: same set of vertices with the same orientation.
    rot = np.argmin(t, axis=1)
    canon = np.stack([t[np.arange(len(t)), (rot + k) % 3] for k in range(3)], axis=1)
    _, keep = np.unique(canon, axis=0, return_index=True)
    t = t[np.sort(keep)]
    return Mesh(new_v, t, source_map)


def load_mesh(path):
    """OBJ -> Mesh soldada."""
    return weld(*load_obj(path))


def diagnose(mesh):
    """Report of common topological problems in game meshes."""
    t = mesh.triangles
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    und = np.sort(e, axis=1)
    _, counts = np.unique(und, axis=0, return_counts=True)
    # Orientation: in a well-oriented mesh each directed edge appears once.
    _, dcounts = np.unique(e, axis=0, return_counts=True)

    # Connected components by label propagation.
    n = len(mesh.vertices)
    label = np.arange(n)
    while True:
        lo = np.minimum(label[und[:, 0]], label[und[:, 1]])
        new = label.copy()
        np.minimum.at(new, und[:, 0], lo)
        np.minimum.at(new, und[:, 1], lo)
        new = new[new]
        if np.array_equal(new, label):
            break
        label = new
    used = np.unique(t)
    return {
        "vertices": int(n),
        "triangles": int(len(t)),
        "boundary_edges": int((counts == 1).sum()),
        "non_manifold_edges": int((counts > 2).sum()),
        "inconsistent_orientation_edges": int((dcounts > 1).sum()),
        "components": int(np.unique(label[used]).size),
        "watertight": bool((counts == 2).all() and (dcounts == 1).all()),
    }


@dataclass
class Normalization:
    """Uniform transformation that brings the mesh into the unit cube.

    The longest side of the bounding box becomes `size` and the box is
    centred at `center` (specification: 0.9 and (0.5, 0.5, 0.5)).
    """
    scale: float
    offset: np.ndarray

    @classmethod
    def fit(cls, vertices, size=0.9, center=0.5):
        lo, hi = vertices.min(axis=0), vertices.max(axis=0)
        scale = size / max((hi - lo).max(), 1e-12)
        offset = center - scale * 0.5 * (lo + hi)
        return cls(float(scale), offset)

    def forward(self, p):
        return np.asarray(p) * self.scale + self.offset

    def inverse(self, p):
        return (np.asarray(p) - self.offset) / self.scale


QUADRIC_CLUSTERS = True   # merged vertices where the triangles' planes meet best (v38), not at the average


def quadric_positions(v, t, cid, mean, cell):
    """Position of each merged vertex of a grid clustering (own design after the
    published out-of-core simplification): the point that best fits the planes of
    the triangles around the cluster (area-weighted quadrics), held near the
    cluster's mean and within one cell of it. Averaging pulls curved surfaces in
    and rounds edges; this keeps them."""
    n = len(mean)
    a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
    nrm = np.cross(b - a, c - a)
    area = np.linalg.norm(nrm, axis=1)
    nu = np.zeros_like(nrm)
    ok = area > 1e-20
    nu[ok] = nrm[ok] / area[ok, None]
    d = -(nu * a).sum(1)
    w = 0.5 * area
    A = np.zeros((n, 3, 3))
    B = np.zeros((n, 3))
    Af = w[:, None, None] * nu[:, :, None] * nu[:, None, :]
    Bf = (w * d)[:, None] * nu
    for k in range(3):
        np.add.at(A, cid[t[:, k]], Af)
        np.add.at(B, cid[t[:, k]], Bf)
    lam = 1e-3 * np.maximum(np.trace(A, axis1=1, axis2=2), 1e-30)
    pos = np.linalg.solve(A + lam[:, None, None] * np.eye(3), (-B + lam[:, None] * mean)[:, :, None])[:, :, 0]
    off = pos - mean
    dist = np.linalg.norm(off, axis=1)
    far = dist > cell
    pos[far] = mean[far] + off[far] / dist[far, None] * cell
    return pos


def simplify(vertices, triangles, max_triangles=20000):
    """Simplification by clustering vertices on a grid (NumPy only).

    Meant for computing the distance field of very detailed meshes: merges
    the vertices that fall in the same cell (at their centroid) and drops
    the triangles that degenerate. Increasingly large cells are tried until
    the count is below max_triangles. Does not keep UVs or fine topology; the
    result may be non-manifold, which the winding number tolerates."""
    v = np.asarray(vertices, dtype=np.float64)
    t = np.asarray(triangles, dtype=np.int64)
    if len(t) <= max_triangles:
        return v, t
    size = np.ptp(v, axis=0).max()
    cells = 400
    while True:
        h = size / cells
        key = np.floor((v - v.min(axis=0)) / h).astype(np.int64)
        _, cid = np.unique(key, axis=0, return_inverse=True)
        cid = cid.ravel()
        k = cid.max() + 1
        nv = np.stack([np.bincount(cid, weights=v[:, i], minlength=k) for i in range(3)], 1)
        nv /= np.bincount(cid, minlength=k)[:, None]
        if QUADRIC_CLUSTERS:
            nv = quadric_positions(v, t, cid, nv, h)
        nt = cid[t]
        ok = (nt[:, 0] != nt[:, 1]) & (nt[:, 1] != nt[:, 2]) & (nt[:, 0] != nt[:, 2])
        nt = nt[ok]
        rot = np.argmin(nt, axis=1)
        canon = np.stack([nt[np.arange(len(nt)), (rot + j) % 3] for j in range(3)], axis=1)
        _, keep = np.unique(canon, axis=0, return_index=True)
        nt = nt[np.sort(keep)]
        if len(nt) <= max_triangles or cells <= 40:
            return nv, nt
        cells = int(cells * 0.8)


CARD_OPEN = 0.2     # fraction of boundary edges above which a piece is a "card"


def card_vertices(mesh, min_open=CARD_OPEN):
    """Vertices of the open, sheet-like pieces of a model ("cards"): fur, hair
    or feather strips, mouth interiors made of single planes. Own design.

    A piece (connected component of the welded mesh) is a card when at least
    `min_open` of its edges are boundary edges: a closed or nearly closed body
    part has almost none (the German shepherd's body: 0.3 %, its eyes: 9 %),
    a strip of fur planes about half (43 %). Cards have no inside, so in the
    distance field they are thin walls that bend the medial graph (the
    shepherd's tail went down a leg). Returns a boolean mask over
    mesh.vertices; all False if nothing would be left, or if without the cards
    the model would shrink below 80 % of its size in some direction (then the
    "cards" are a real part of it, e.g. wings made of planes)."""
    t = np.asarray(mesh.triangles)
    n = len(mesh.vertices)
    e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    key = e[:, 0] * n + e[:, 1]
    uk, count = np.unique(key, return_counts=True)
    a, b = uk // n, uk % n
    from .attach import _components
    comp = _components(n, t)
    edges = np.bincount(comp[a], minlength=comp.max() + 1)
    open_ = np.bincount(comp[a], weights=(count == 1), minlength=comp.max() + 1)
    is_card = (edges > 0) & (open_ >= min_open * np.maximum(edges, 1))
    mask = is_card[comp]
    used = np.zeros(n, bool)
    used[t.ravel()] = True
    v = np.asarray(mesh.vertices, float)
    rest = used & ~mask
    if not rest.any():
        return np.zeros(n, bool)
    # The rest must still be the model: it spans most of its size in every direction
    # (fur cards can have more area than the body, so area is no guide).
    if (np.ptp(v[rest], axis=0) < 0.8 * np.ptp(v[used], axis=0)).any():
        return np.zeros(n, bool)
    return mask & used


SMALL_PIECE = 0.15  # size of a "small piece", relative to the model (bounding-box diagonals)
DOMINANT_PIECE = 0.9


def small_piece_vertices(mesh, small=SMALL_PIECE, dominant=DOMINANT_PIECE):
    """Vertices of small loose pieces next to a main body: eyes, teeth,
    tongue, claws modelled apart. Own design. Only when one piece spans at
    least `dominant` of the model's diagonal (a body with extras); models made
    of many similar pieces (a jointed mannequin) are left alone. A piece is
    small when its diagonal is below `small` of the model's. They hold no
    bones, but an open mouth full of teeth and tongue widens the head where
    the jaws part and pulls the head joint down (German shepherd: 11 % of
    the model's height). Returns a boolean mask over mesh.vertices."""
    from .attach import _components
    v = np.asarray(mesh.vertices, float)
    t = np.asarray(mesh.triangles)
    used = np.zeros(len(v), bool)
    used[t.ravel()] = True
    comp = _components(len(v), t)
    diag = np.linalg.norm(np.ptp(v[used], axis=0))
    ids = np.unique(comp[used])
    d = {c: np.linalg.norm(np.ptp(v[(comp == c) & used], axis=0)) / diag for c in ids}
    if max(d.values()) < dominant:
        return np.zeros(len(v), bool)
    small_ids = [c for c in ids if d[c] < small]
    return np.isin(comp, small_ids) & used


def loose_vertices(mesh):
    """Vertices left out of the fit (see card_vertices, small_piece_vertices)."""
    return card_vertices(mesh) | small_piece_vertices(mesh)
