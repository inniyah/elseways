# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Runtime deformation: forward kinematics and skinning (linear blend,
paper §4, and dual quaternions). NumPy only; meant to be used from the game."""
import numpy as np


def rotation(axis, angle):
    """3x3 rotation matrix (Rodrigues)."""
    axis = np.asarray(axis, dtype=float)
    axis = axis / np.linalg.norm(axis)
    K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + np.sin(angle) * K + (1 - np.cos(angle)) * K @ K


def forward_kinematics(rest, parents, local_rot, root_translation=None):
    """World transforms (4x4) of each joint.

    rest: (s, 3) rest positions; parents: (s,); local_rot: dict
    {joint: 3x3 matrix} or array (s, 3, 3): rotation of each joint about
    itself, relative to the rest pose, composed from parents to children
    (the BVH convention). root_translation: displacement of the root.
    At rest (no rotations) they are all the identity."""
    s = len(rest)
    if isinstance(local_rot, dict):
        R = np.tile(np.eye(3), (s, 1, 1))
        for j, r in local_rot.items():
            R[j] = r
    else:
        R = np.asarray(local_rot)
    M = np.zeros((s, 4, 4))
    for j in range(s):                       # padres primero
        L = np.eye(4)
        L[:3, :3] = R[j]
        L[:3, 3] = rest[j] - R[j] @ rest[j]  # rotate about rest[j]
        p = parents[j]
        if p >= 0:
            M[j] = M[p] @ L
        else:
            M[j] = L
            if root_translation is not None:
                M[j, :3, 3] += root_translation
    return M


def pose_motion(rig_joints, rig_parents, rig_bones, vertices, weights, motion, frame):
    """Deformed mesh in one frame of an animation of the target."""
    M = forward_kinematics(rig_joints, rig_parents, motion.rotations[frame],
                           motion.root_translation[frame])
    return skin(vertices, weights, bone_transforms(M, rig_parents, rig_bones))


def bone_transforms(joint_transforms, parents, bones):
    """The bone (parent → j) moves with the joint where it starts."""
    return joint_transforms[parents[bones]]


def skin(vertices, weights, transforms):
    """Linear blend skinning: v' = Σ_i w_i T_i v.
    vertices (n, 3), weights (n, nb), transforms (nb, 4, 4)."""
    vh = np.concatenate([vertices, np.ones((len(vertices), 1))], axis=1)
    blended = np.einsum("nb,bij->nij", weights, transforms)
    return np.einsum("nij,nj->ni", blended, vh)[:, :3]


def top_influences(weights, k=4):
    """The k largest influences per vertex, renormalized (game format).
    Returns (indices (n, k), weights (n, k))."""
    idx = np.argsort(-weights, axis=1)[:, :k]
    w = np.take_along_axis(weights, idx, axis=1)
    w = w / np.maximum(w.sum(axis=1, keepdims=True), 1e-300)
    return idx, w


def skin_sparse(vertices, indices, weights, transforms):
    """LBS with k influences per vertex (what a shader would do)."""
    vh = np.concatenate([vertices, np.ones((len(vertices), 1))], axis=1)
    T = transforms[indices]                              # (n, k, 4, 4)
    blended = (weights[..., None, None] * T).sum(axis=1)
    return np.einsum("nij,nj->ni", blended, vh)[:, :3]


# ---------------------------------------------------------------------------
# Dual-quaternion skinning (DQS) and LBS/DQS blend.
# Method: L. Kavan, S. Collins, J. Žára and C. O'Sullivan, "Skinning with Dual
# Quaternions" (I3D 2007) and "Geometric Skinning with Approximate Dual
# Quaternion Blending" (ACM TOG 27(4), 2008). Implemented from the
# papers. Only for rigid transforms (rotation and translation), which is
# what autorig's forward kinematics produces.
# ---------------------------------------------------------------------------
def is_rigid(transforms, tol=1e-4):
    R = np.asarray(transforms)[..., :3, :3]
    eye = np.einsum("...ji,...jk->...ik", R, R)
    return bool(np.allclose(eye, np.eye(3), atol=tol) and np.allclose(np.linalg.det(R), 1.0, atol=tol))


def _qmul(a, b):
    """Quaternion product (w, x, y, z), row-wise."""
    aw, ax, ay, az = np.moveaxis(a, -1, 0)
    bw, bx, by, bz = np.moveaxis(b, -1, 0)
    return np.stack([aw * bw - ax * bx - ay * by - az * bz,
                     aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw], axis=-1)


def dual_quaternions(transforms):
    """(k, 4, 4) rigid → (k, 2, 4): real (rotation) and dual (translation)
    parts, in (w, x, y, z): q_e = ½ (0, t) q_0."""
    from .rotations import matrix_to_quat
    T = np.asarray(transforms, dtype=float)
    q0 = matrix_to_quat(T[:, :3, :3])
    t = np.concatenate([np.zeros((len(T), 1)), T[:, :3, 3]], axis=1)
    qe = 0.5 * _qmul(t, q0)
    return np.stack([q0, qe], axis=1)


def _blend_dq(dq, indices, weights):
    """Per-vertex blend with the antipodality correction (each quaternion is
    brought to the hemisphere of the one with the largest weight) and
    normalization."""
    Q = dq[indices]                                                # (n, k, 2, 4)
    ref = Q[np.arange(len(Q)), np.argmax(weights, axis=1), 0]      # real part of the largest influence
    sgn = np.where(np.einsum("nkc,nc->nk", Q[:, :, 0], ref) < 0, -1.0, 1.0)
    b = np.einsum("nk,nkdc->ndc", weights * sgn, Q)
    norm = np.linalg.norm(b[:, 0], axis=1, keepdims=True)
    return b[:, 0] / norm, b[:, 1] / norm


def _dq_apply(b0, be, points, translate=True):
    w, v = b0[:, :1], b0[:, 1:]
    out = points + 2.0 * np.cross(v, np.cross(v, points) + w * points)
    if translate:
        we, ve = be[:, :1], be[:, 1:]
        out = out + 2.0 * (w * ve - we * v + np.cross(v, ve))
    return out


def skin_dq(vertices, indices, weights, transforms, normals=None):
    """DQS with k influences per vertex (indices (n, k), weights (n, k)).
    Returns positions, or (positions, normals) if normals are given."""
    if not is_rigid(transforms):
        raise ValueError("DQS needs rigid transforms (no scale or shear)")
    b0, be = _blend_dq(dual_quaternions(transforms), np.asarray(indices), np.asarray(weights, float))
    pos = _dq_apply(b0, be, np.asarray(vertices, float))
    if normals is None:
        return pos
    return pos, _dq_apply(b0, be, np.asarray(normals, float), translate=False)


def skin_method(vertices, indices, weights, transforms, method="lbs"):
    """Skinning with k influences per vertex: "lbs" (linear blend), "dqs"
    (dual quaternions: keeps volume in twists) or "mix" (average of both:
    softens DQS bulging in bends)."""
    if method == "lbs":
        return skin_sparse(vertices, indices, weights, transforms)
    d = skin_dq(vertices, indices, weights, transforms)
    if method == "dqs":
        return d
    if method == "mix":
        return 0.5 * (d + skin_sparse(vertices, indices, weights, transforms))
    raise ValueError(f"unknown skinning method: {method!r}")
