# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Joint axis systems at rest (for animating and exporting).

Convention (own):
- Y: along the bone, towards the main child (the one on the branch with the
  most joints; at leaves, in the direction of the incoming bone).
- Z: forward (model +Z) projected perpendicular to Y; if the bone already
  points almost forward or backward, upward (model +Y).
- X = Y × Z.

With these axes, a pose can be expressed as local node rotations (glTF
style): local_j = F_parentᵀ · R_j · F_j, with R_j the joint rotation in
autorig's convention (relative to the rest pose, world axes, composed from
parents to children).
"""
import numpy as np


def _subtree_sizes(parents):
    size = np.ones(len(parents), dtype=int)
    for j in range(len(parents) - 1, -1, -1):
        if parents[j] >= 0:
            size[parents[j]] += size[j]
    return size


def primary_children(parents):
    size = _subtree_sizes(parents)
    prim = np.full(len(parents), -1)
    for j in range(len(parents)):
        kids = np.flatnonzero(parents == j)
        if len(kids):
            prim[j] = kids[np.argmax(size[kids])]
    return prim


def bind_frames(rest, parents):
    """(s, 3, 3): X, Y, Z columns of each joint, in model axes."""
    rest = np.asarray(rest, float)
    parents = np.asarray(parents)
    prim = primary_children(parents)
    F = np.zeros((len(rest), 3, 3))
    for j in range(len(rest)):
        if prim[j] >= 0:
            y = rest[prim[j]] - rest[j]
        elif parents[j] >= 0:
            y = rest[j] - rest[parents[j]]
        else:
            y = np.array([0.0, 1.0, 0.0])
        n = np.linalg.norm(y)
        y = y / n if n > 1e-12 else np.array([0.0, 1.0, 0.0])
        ref = np.array([0.0, 0.0, 1.0]) if abs(y[2]) < 0.9 else np.array([0.0, 1.0, 0.0])
        z = ref - np.dot(ref, y) * y
        z /= np.linalg.norm(z)
        F[j] = np.stack([np.cross(y, z), y, z], axis=1)
    return F


def node_transforms(rest, parents, frames, R=None, root_translation=None):
    """Local node transforms (3x3 rotation, translation) of a pose.

    R: (s, 3, 3) rotations in autorig's convention (None = rest).
    Returns (rot (s,3,3), trans (s,3)): for the root they are world ones."""
    s = len(rest)
    R = np.tile(np.eye(3), (s, 1, 1)) if R is None else R
    rot = np.empty((s, 3, 3))
    trans = np.empty((s, 3))
    for j, p in enumerate(parents):
        if p < 0:
            rot[j] = R[j] @ frames[j]
            trans[j] = rest[j] + (0 if root_translation is None else root_translation)
        else:
            rot[j] = frames[p].T @ R[j] @ frames[j]
            trans[j] = frames[p].T @ (rest[j] - rest[p])
    return rot, trans


def inverse_bind_matrices(rest, frames):
    """(s, 4, 4): inverse of the node transform at rest [F_j | rest_j]."""
    M = np.tile(np.eye(4), (len(rest), 1, 1))
    M[:, :3, :3] = np.transpose(frames, (0, 2, 1))
    M[:, :3, 3] = -np.einsum("sji,sj->si", frames, rest)
    return M
