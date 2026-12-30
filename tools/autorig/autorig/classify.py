# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Guessing which family of templates fits a model, from its shape (own
design). Used by the viewer's "automatic" choice and by run.py.

Two measures, both cheap and exact on the mesh:
- legs: the number of closed cross-sections of the mesh cut by a horizontal
  plane at 12 % of its height (higher cuts also hit tails and bellies);
- posture: height / length (length along Z, the facing direction).

Rules (checked on every test model: humans, quadrupeds and dinosaurs):
- 2 legs, upright body (height / length > 2): human;
- 2 legs, horizontal body: theropod (bipedal dinosaur, large bird);
- 3 or more legs: quadruped — horse if long-legged (height / length ≥ 0.8),
  reptile if very low (< 0.3), dog otherwise;
- anything else: human if upright, dog otherwise.
The model must be +Y up and face +Z, as for rigging.
"""
import numpy as np

GROUPS = {
    "human": ["humanoid", "humanoid_t"],
    "dog": ["dog", "dog_tailup"],
    "dog_paws": ["dog_paws", "dog_paws_tailup"],
    "horse": ["horse_alex"],
    "horse_tail": ["horse_alex_tail"],
    "horse_neck": ["horse_alex_neck"],
    "theropod": ["theropod"],
    "reptile": ["reptile"],
}

# Automatic choice: the shape gives a family, but a tall dog and a horse look alike
# (height / length overlaps). For quadrupeds the candidate families below are all
# rigged and pipeline.rig_mesh_any keeps the one that fits best.
AUTO_CANDIDATES = {
    "dog": ["dog", "horse_tail", "horse_neck", "horse"],
    "horse": ["horse_tail", "horse_neck", "horse", "dog"],
}


def slice_loops(vertices, triangles, y, min_perimeter=0.0):
    """Number of closed contours of the mesh cut by the plane at height y
    (contours shorter than min_perimeter are ignored)."""
    v, t = np.asarray(vertices, float), np.asarray(triangles)
    above = v[:, 1] > y
    cut = t[above[t].any(1) & ~above[t].all(1)]
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    segments = []
    for tri in cut:
        keys, pts = [], []
        for i, j in ((0, 1), (1, 2), (2, 0)):
            a, b = int(tri[i]), int(tri[j])
            if above[a] != above[b]:
                f = (y - v[a, 1]) / (v[b, 1] - v[a, 1])
                pts.append(v[a] + f * (v[b] - v[a]))
                keys.append((min(a, b), max(a, b)))
        if len(keys) == 2:
            parent[find(keys[0])] = find(keys[1])
            segments.append((keys[0], float(np.linalg.norm(pts[0] - pts[1]))))
    perimeter = {}
    for k, length in segments:
        r = find(k)
        perimeter[r] = perimeter.get(r, 0.0) + length
    return sum(1 for p in perimeter.values() if p > min_perimeter)


def guess_family(vertices, triangles):
    """(group, reason): the family of templates for this model (a key of
    GROUPS) and a short explanation of the choice."""
    v = np.asarray(vertices, float)
    ext = np.ptp(v, axis=0)
    height, length = ext[1], max(ext[2], 1e-12)
    legs = slice_loops(v, triangles, v[:, 1].min() + 0.12 * height, 0.02 * ext.max())
    posture = height / length
    upright = posture > 2.0
    shape = f"{legs} legs, height / length {posture:.2f}"
    if legs == 2:
        group = "human" if upright else "theropod"
    elif legs >= 3 and not upright:
        group = "horse" if posture >= 0.8 else "reptile" if posture < 0.3 else "dog"
    else:
        group = "human" if upright else "dog"
    return group, shape
