# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Symmetric rigs for symmetric models (own design, outside the original method).

The method only penalizes asymmetry softly, and its sphere graph is not
exactly symmetric even for a symmetric mesh (the field's cells and the order
in which spheres are packed are not), so the intermediate joints of the two
legs can end up at different heights. When the mesh is mirror-symmetric
about the plane x = x0 (+X / -X are the character's sides), every mirror pair
of joints takes the average of its two positions (one of them mirrored) and
every unpaired joint is moved onto the plane. Models that are not symmetric
(an arm raised, a weapon in one hand) are left untouched.
"""
import numpy as np

from . import constants as C


def mesh_symmetry(sdf, vertices, x0=0.5, samples=4000):
    """How well the mesh matches its mirror image about x = x0: the distance
    field at the mirrored vertices (zero if they land on the surface).
    Returns (median, 95th percentile) of |φ| in normalized units. Using the
    field (not vertex matching) also works when each side is tessellated
    differently."""
    v = np.asarray(vertices, float)
    if len(v) > samples:
        v = v[np.linspace(0, len(v) - 1, samples).astype(int)]
    m = v.copy()
    m[:, 0] = 2 * x0 - m[:, 0]
    d = np.abs(np.asarray(sdf.value(m)))
    return float(np.median(d)), float(np.percentile(d, 95))


def is_symmetric(sdf, vertices, x0=0.5, tol=C.TAU):
    """True if the mirrored surface lies on the surface: median |φ| below τ
    and 95th percentile below 2τ (τ is the field's own accuracy), or — "mostly
    symmetric" — median below τ and 75th percentile below 1.1τ: a mane, leg
    feathering or the overlaps of a subdivision cage leave a tail of
    asymmetric points (hblend: 95th percentile 2.2τ; "Alex": 6.8τ) while the
    body is symmetric. The pipeline only accepts the second case if
    averaging the mirror joints moves none of them much (a raised arm is
    also a small asymmetric part; see MOSTLY_SYMMETRIC_MAX_MOVE)."""
    return symmetry_kind(sdf, vertices, x0, tol) is not None


def symmetry_kind(sdf, vertices, x0=0.5, tol=C.TAU):
    """"exact", "mostly" or None (see is_symmetric)."""
    v = np.asarray(vertices, float)
    if len(v) > 4000:
        v = v[np.linspace(0, len(v) - 1, 4000).astype(int)]
    m = v.copy()
    m[:, 0] = 2 * x0 - m[:, 0]
    d = np.abs(np.asarray(sdf.value(m)))
    med, p75, p95 = np.median(d), np.percentile(d, 75), np.percentile(d, 95)
    if med <= tol and p95 <= 2 * tol:
        return "exact"
    if med <= tol and p75 <= 1.1 * tol:
        return "mostly"
    return None


MOSTLY_SYMMETRIC_MAX_MOVE = 0.05   # of the model's size


def symmetrize_joints(q, skeleton, sdf, x0=0.5):
    """Averages each mirror pair (one mirrored) and puts unpaired joints on
    the plane x = x0. If the average of a pair falls outside the body, one of
    the two placements is copied to the other side (the one deeper inside); a
    change that would leave a joint outside the body is not applied (that
    joint keeps its position). Returns (q, moved): the new
    positions and the largest displacement."""
    q = np.asarray(q, float).copy()
    out = q.copy()
    mirror = lambda p: np.array([2 * x0 - p[0], p[1], p[2]])
    for j, p in enumerate(skeleton.partner):
        if p < 0:
            out[j, 0] = x0
        elif j < p:
            # the average first; if it falls outside the body (two quite different placements,
            # e.g. one toe joint at the tip of the paw and its mirror above the fetlock), one of
            # the two placements mirrored to the other side, the one deeper inside
            cands = [(q[j] + mirror(q[p])) / 2, q[j], mirror(q[p])]
            best = None
            for a in cands:
                d = np.asarray(sdf.value(np.array([a, mirror(a)])))
                if np.all(d < 0) and (best is None or d.max() < best[0]):
                    best = (d.max(), a)
                    if a is cands[0]:
                        break
            if best is not None:
                out[j], out[p] = best[1], mirror(best[1])
    inside = np.asarray(sdf.value(out)) < 0
    out[~inside] = q[~inside]
    return out, float(np.max(np.linalg.norm(out - q, axis=1)))
