# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Placement of intermediate joints from features of the mesh (own design,
outside the original method).

snap: bend — knees and elbows: the joint is placed at the apex of the limb's
curve (fit of a two-segment polyline to the centreline, see bend.py), only if
the limb is clearly bent: bend ≥ BEND_MIN_DEG, polyline much better than the
straight line (improvement ≤ BEND_MAX_RATIO) and apex in the central zone of
the segment. Otherwise the template's position is kept.

snap: narrowing — the joint slides, along the segment between its parent and
its child, to the narrowest point of the body (minimum of the depth −φ),
provided the narrowing is clear: the minimum must be smaller than
`prominence` times the maximum thickness on each side. If it is not (a
character without a neck, for example), the template's position is kept.
"""
import numpy as np

PROMINENCE = 0.85      # the minimum must be < 85 % of the maximum on each side
BEND_MIN_DEG = 15.0
BEND_MAX_RATIO = 0.25
BEND_MARGIN = 0.25
BEND_MULTI_RATIO = 0.5    # several bends: a third segment reduces the deviation by more than half...
BEND_MULTI_RMS = 0.005    # ...and the two-segment deviation is noticeable (> 0.5 % of the length)
MARGIN = 0.10          # 10 % of the segment is ignored at each end
SAMPLES = 201


def _polyline(points, f):
    seg = np.linalg.norm(np.diff(points, axis=0), axis=1)
    arc = np.concatenate([[0], np.cumsum(seg)]) / max(seg.sum(), 1e-12)
    out = np.empty((len(f), 3))
    for d in range(3):
        out[:, d] = np.interp(f, arc, points[:, d])
    return out


def thickness_profile(sdf, a, j, b, samples=SAMPLES):
    """Depth along the polyline a → j → b. Returns (f, points, depth)."""
    f = np.linspace(0.0, 1.0, samples)
    P = _polyline(np.array([a, j, b]), f)
    return f, P, -sdf.value(P)


def snap_joints(sdf, skeleton, q, disc=None, prominence=PROMINENCE, margin=MARGIN):
    """Applies the template's snap attributes. Returns (positions, notes)."""
    q = np.array(q, dtype=float)
    notes = []
    snap = skeleton.snap or [None] * skeleton.size
    children = skeleton.children()
    for j, mode in enumerate(snap):
        if mode == "bend" and disc is not None:
            from .bend import bend_apex
            p, c = skeleton.parents[j], children[j][0]
            apex, ang, fr, ratio = bend_apex(disc, q[p], q[c], margin=BEND_MARGIN)
            name = skeleton.names[j]
            at_edge = abs(fr - BEND_MARGIN) < 0.03 or abs(fr - (1 - BEND_MARGIN)) < 0.03
            rms2, rms3 = getattr(bend_apex, "rms2", 0.0), getattr(bend_apex, "rms3", 0.0)
            multi = rms2 > BEND_MULTI_RMS and rms3 < BEND_MULTI_RATIO * rms2
            if apex is not None and ang >= BEND_MIN_DEG and ratio <= BEND_MAX_RATIO and not at_edge and not multi:
                q[j] = apex
                notes.append(f"{name}: limb bent {ang:.0f}° (polyline/straight {ratio:.2f}); "
                             f"placed at the apex, at {fr * 100:.0f} % of the segment")
            else:
                why = ("several bends in the segment and a single joint for them" if multi and ang >= BEND_MIN_DEG
                       else "apex at the edge of the valid zone, probably outside it"
                       if at_edge and ang >= BEND_MIN_DEG else "no clear bend")
                notes.append(f"{name}: {why} ({ang:.0f}°, polyline/straight {ratio:.2f}, at "
                             f"{fr * 100:.0f} %); template position kept")
            continue
        if mode != "narrowing":
            continue
        p, c = skeleton.parents[j], children[j][0]
        f, P, depth = thickness_profile(sdf, q[p], q[j], q[c])
        lo, hi = int(margin * (len(f) - 1)), int((1 - margin) * (len(f) - 1))
        i = lo + int(np.argmin(depth[lo:hi + 1]))
        left, right = depth[:i + 1].max(), depth[i:].max()
        clear = depth[i] < prominence * left and depth[i] < prominence * right
        name = skeleton.names[j]
        if clear:
            q[j] = P[i]
            notes.append(f"{name}: clear narrowing at {f[i] * 100:.0f} % of the segment "
                         f"(radius {depth[i]:.4f} versus {left:.4f} and {right:.4f}); placed there")
        else:
            notes.append(f"{name}: no clear narrowing (minimum radius {depth[i]:.4f} versus "
                         f"{left:.4f} and {right:.4f}); template position kept")
    return q, notes


def snap_narrowings(sdf, skeleton, q, **kw):
    """Compatibility: narrowings only."""
    return snap_joints(sdf, skeleton, q, None, **kw)
