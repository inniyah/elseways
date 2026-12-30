# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Measure of a limb's curvature in the mesh (own design).

The limb's centreline is the path of the sphere graph between the vertices
closest to the neighbouring joints (parent and child), with those two joints
as ends and a light smoothing. The apex of the curve is the point of that
line farthest from the parent-child straight line, searched between 15 % and
85 % of the way; the bend angle is the deviation between the two segments
parent→apex and apex→child (0° = straight).
"""
import numpy as np

MARGIN = 0.15


def centerline(disc, a, b):
    va = int(np.argmin(np.linalg.norm(disc.centers - a, axis=1)))
    vb = int(np.argmin(np.linalg.norm(disc.centers - b, axis=1)))
    path = disc.path(va, vb)
    pts = np.vstack([a, disc.centers[path], b]) if path else np.vstack([a, b])
    if len(pts) > 3:                                        # 1-2-1 smoothing of the interior
        sm = pts.copy()
        sm[1:-1] = (pts[:-2] + 2 * pts[1:-1] + pts[2:]) / 4
        pts = sm
    return pts


def _seg_dist(P, a, b):
    ab = b - a
    t = np.clip(((P - a) @ ab) / max(ab @ ab, 1e-300), 0, 1)
    return np.linalg.norm(P - (a + t[:, None] * ab), axis=1)


def bend_apex(disc, a, b, margin=MARGIN, samples=60):
    """Fit of a two-segment polyline to the centreline.

    The centreline is resampled by arc length and, for each candidate point
    between 15 % and 85 %, the squared error of the polyline
    a → candidate → b is measured. The best candidate is the apex. Returns
    (apex, bend angle in degrees, fraction of the way, improvement), with
    improvement = polyline error / error of the straight line a → b (small =
    the limb is clearly bent)."""
    pts = centerline(disc, a, b)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    arc = np.concatenate([[0], np.cumsum(seg)])
    s = np.linspace(0, arc[-1], samples)
    P = np.stack([np.interp(s, arc, pts[:, d]) for d in range(3)], axis=1)
    f = s / max(arc[-1], 1e-12)
    straight = (_seg_dist(P, a, b) ** 2).sum()
    best = (np.inf, None)
    for k in np.flatnonzero((f >= margin) & (f <= 1 - margin)):
        e = (_seg_dist(P[:k + 1], a, P[k]) ** 2).sum() + (_seg_dist(P[k:], P[k], b) ** 2).sum()
        if e < best[0]:
            best = (e, k)
    if best[1] is None:
        return None, 0.0, 0.5, 1.0
    k = best[1]
    # Are there several bends in the segment? Best three-segment polyline.
    best3 = np.inf
    idx = np.flatnonzero((f >= 0.1) & (f <= 0.9))
    for i1 in idx:
        for i2 in idx[idx > i1 + 2]:
            e = ((_seg_dist(P[:i1 + 1], a, P[i1]) ** 2).sum() + (_seg_dist(P[i1:i2 + 1], P[i1], P[i2]) ** 2).sum()
                 + (_seg_dist(P[i2:], P[i2], b) ** 2).sum())
            best3 = min(best3, e)
    bend_apex.three_vs_two = best3 / max(best[0], 1e-300)
    L = max(arc[-1], 1e-12)
    bend_apex.rms2 = float(np.sqrt(best[0] / samples) / L)     # mean deviation of the two-segment polyline
    bend_apex.rms3 = float(np.sqrt(best3 / samples) / L)
    apex = P[k]
    u, v = apex - a, b - apex
    cos = np.dot(u, v) / max(np.linalg.norm(u) * np.linalg.norm(v), 1e-12)
    return apex, float(np.degrees(np.arccos(np.clip(cos, -1, 1)))), float(f[k]), float(best[0] / max(straight, 1e-300))
