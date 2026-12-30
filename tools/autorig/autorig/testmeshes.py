# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Synthetic meshes for tests (oriented with normals pointing outwards)."""
import numpy as np


def uv_sphere(radius=1.0, rings=24, segments=48, center=(0, 0, 0)):
    """Closed sphere; the poles are single vertices."""
    verts = [[0, radius, 0]]
    for i in range(1, rings):
        th = np.pi * i / rings
        for j in range(segments):
            ph = 2 * np.pi * j / segments
            verts.append([radius * np.sin(th) * np.cos(ph), radius * np.cos(th),
                          radius * np.sin(th) * np.sin(ph)])
    verts.append([0, -radius, 0])
    v = np.array(verts) + np.asarray(center, dtype=float)
    tris = []
    ring = lambda i, j: 1 + (i - 1) * segments + (j % segments)
    for j in range(segments):
        tris.append([0, ring(1, j + 1), ring(1, j)])
    for i in range(1, rings - 1):
        for j in range(segments):
            a, b = ring(i, j), ring(i, j + 1)
            c, d = ring(i + 1, j), ring(i + 1, j + 1)
            tris += [[a, b, d], [a, d, c]]
    last = len(v) - 1
    for j in range(segments):
        tris.append([last, ring(rings - 1, j), ring(rings - 1, j + 1)])
    return v, np.array(tris)


def torus(R=1.0, r=0.35, n_major=48, n_minor=24):
    verts, tris = [], []
    for i in range(n_major):
        u = 2 * np.pi * i / n_major
        for j in range(n_minor):
            w = 2 * np.pi * j / n_minor
            verts.append([(R + r * np.cos(w)) * np.cos(u), r * np.sin(w),
                          (R + r * np.cos(w)) * np.sin(u)])
    idx = lambda i, j: (i % n_major) * n_minor + (j % n_minor)
    for i in range(n_major):
        for j in range(n_minor):
            a, b, c, d = idx(i, j), idx(i + 1, j), idx(i, j + 1), idx(i + 1, j + 1)
            tris += [[a, c, d], [a, d, b]]
    return np.array(verts), np.array(tris)


def capsule(p0, p1, radius, rings=16, segments=24):
    """Capsule from p0 to p1: a sphere stretched along the Y axis and rotated."""
    assert rings % 2 == 0
    v, t = uv_sphere(radius, rings, segments)
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    axis = p1 - p0
    length = np.linalg.norm(axis)
    v = v.copy()
    v[:, 1] += np.where(v[:, 1] >= 0, length, 0.0)  # upper half up
    # Rotation that takes +Y to the direction of the axis.
    y = np.array([0.0, 1.0, 0.0])
    d = axis / length
    c = np.dot(y, d)
    if c < -0.999999:
        rot = np.diag([1.0, -1.0, -1.0])
    else:
        k = np.cross(y, d)
        K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
        rot = np.eye(3) + K + K @ K / (1 + c)
    return v @ rot.T + p0, t


def merge(*parts):
    """Joins several meshes into one (without merging them: intersecting pieces)."""
    vs, ts, off = [], [], 0
    for v, t in parts:
        vs.append(v)
        ts.append(t + off)
        off += len(v)
    return np.concatenate(vs), np.concatenate(ts)


def capsule_biped():
    """Biped character made of intersecting capsules: a typical "dirty" case
    (several pieces, self-intersections), +Y up, facing +Z."""
    parts = [
        capsule((0, 0.95, 0), (0, 1.45, 0), 0.17),        # torso
        uv_sphere(0.14, 16, 24, center=(0, 1.72, 0)),     # head
        capsule((0, 1.5, 0), (0, 1.6, 0), 0.06),          # neck
    ]
    for s in (-1, 1):
        parts += [
            capsule((s * 0.09, 0.95, 0), (s * 0.11, 0.5, 0.02), 0.08),     # thigh
            capsule((s * 0.11, 0.5, 0.02), (s * 0.12, 0.08, 0), 0.065),   # leg
            capsule((s * 0.12, 0.06, 0.0), (s * 0.12, 0.05, 0.14), 0.045),  # foot
            capsule((s * 0.10, 1.40, 0), (s * 0.45, 1.2, 0.03), 0.055),    # arm (comes out from inside the torso)
            capsule((s * 0.45, 1.2, 0.03), (s * 0.68, 1.0, 0.07), 0.045),  # forearm
        ]
    return merge(*parts)


def _limbs(shoulder_y=1.40, arm_r=0.055):
    parts = []
    for s in (-1, 1):
        parts += [
            capsule((s * 0.09, 0.95, 0), (s * 0.11, 0.5, 0.02), 0.08),
            capsule((s * 0.11, 0.5, 0.02), (s * 0.12, 0.08, 0), 0.065),
            capsule((s * 0.12, 0.06, 0.0), (s * 0.12, 0.05, 0.14), 0.045),
            capsule((s * 0.10, shoulder_y, 0), (s * 0.45, shoulder_y - 0.2, 0.03), arm_r),
            capsule((s * 0.45, shoulder_y - 0.2, 0.03), (s * 0.68, shoulder_y - 0.4, 0.07), 0.045),
        ]
    return parts


def capsule_bighead():
    """Big head with a short neck: neck between y = 1.45 and 1.55, head of radius 0.28."""
    return merge(capsule((0, 0.95, 0), (0, 1.35, 0), 0.17),
                 capsule((0, 1.40, 0), (0, 1.58, 0), 0.06),
                 uv_sphere(0.28, 20, 32, center=(0, 1.80, 0)), *_limbs())


def capsule_noneck():
    """Roly-poly character: trunk and head in a single piece, without a neck."""
    return merge(capsule((0, 0.95, 0), (0, 1.60, 0), 0.2), *_limbs())
