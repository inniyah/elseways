# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Weights across the seams of models made of separate pieces (own design).

Heat weights spread over each connected piece on its own, so two pieces that
touch (a body built from segments, a subdivision cage like waylow's "Alex"
horse) can follow different bones at the same place and open gaps when they
move. Near a seam (a vertex closer than `radius` to a vertex of another
piece) the weights are averaged over the neighbours of every piece within
`radius`, with Gaussian falloff, a few times, so the pieces move together
there. Vertices far from other pieces keep their weights.
"""
import numpy as np


def _neighbours(points, radius):
    """For each point, indices of the points within radius (grid hashing, NumPy only)."""
    cell = np.floor(points / radius).astype(np.int64)
    keys = {}
    for i, c in enumerate(map(tuple, cell)):
        keys.setdefault(c, []).append(i)
    out = []
    offs = [(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)]
    for i, c in enumerate(map(tuple, cell)):
        cand = []
        for o in offs:
            cand += keys.get((c[0] + o[0], c[1] + o[1], c[2] + o[2]), [])
        cand = np.array(cand)
        d = np.linalg.norm(points[cand] - points[i], axis=1)
        out.append((cand[d < radius], d[d < radius]))
    return out


def smooth_seams(points, pieces, weights, radius, iterations=3):
    """weights [n, bones] -> weights with the seams between pieces smoothed.
    points [n, 3]; pieces [n]: piece (connected component) of each point."""
    W = np.asarray(weights, float).copy()
    nb = _neighbours(np.asarray(points, float), radius)
    seam = [i for i, (j, _) in enumerate(nb) if np.any(pieces[j] != pieces[i])]
    for _ in range(iterations):
        new = W.copy()
        for i in seam:
            j, d = nb[i]
            w = np.exp(-(d / (0.5 * radius)) ** 2)
            new[i] = (w[:, None] * W[j]).sum(0) / w.sum()
        W = new
    W /= np.maximum(W.sum(1, keepdims=True), 1e-12)
    return W, len(seam)
