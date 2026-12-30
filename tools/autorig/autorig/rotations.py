# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Rotation utilities (NumPy only). 3x3 matrices acting on column
vectors; quaternions (w, x, y, z)."""
import numpy as np


def axis_angle(axis, angle):
    """Rodrigues. axis (..., 3), angle (...) -> (..., 3, 3)."""
    axis = np.asarray(axis, dtype=float)
    angle = np.asarray(angle, dtype=float)
    n = np.linalg.norm(axis, axis=-1, keepdims=True)
    k = np.divide(axis, n, out=np.zeros_like(axis), where=n > 0)
    K = np.zeros(k.shape[:-1] + (3, 3))
    K[..., 0, 1], K[..., 0, 2] = -k[..., 2], k[..., 1]
    K[..., 1, 0], K[..., 1, 2] = k[..., 2], -k[..., 0]
    K[..., 2, 0], K[..., 2, 1] = -k[..., 1], k[..., 0]
    s, c = np.sin(angle)[..., None, None], np.cos(angle)[..., None, None]
    return np.eye(3) + s * K + (1 - c) * K @ K


def elementary(axis, angle):
    """Rotation about a coordinate axis ('X', 'Y' or 'Z'). angle (...)."""
    v = {"X": [1, 0, 0], "Y": [0, 1, 0], "Z": [0, 0, 1]}[axis]
    angle = np.asarray(angle, dtype=float)
    return axis_angle(np.broadcast_to(v, angle.shape + (3,)).astype(float), angle)


def euler_to_matrix(angles_deg, order):
    """BVH: R = R_order[0] · R_order[1] · R_order[2]. angles (..., 3) in
    degrees, in the same order as `order` (e.g. "ZXY")."""
    a = np.radians(np.asarray(angles_deg, dtype=float))
    R = elementary(order[0], a[..., 0])
    for i in (1, 2):
        R = R @ elementary(order[i], a[..., i])
    return R


def matrix_to_euler(R, order):
    """Inverse of euler_to_matrix for orders of three different axes. Degrees."""
    idx = {"X": 0, "Y": 1, "Z": 2}
    i, j, k = (idx[c] for c in order)
    # Sign of the permutation: +1 if (i, j, k) is even.
    sign = 1.0 if (j - i) % 3 == 1 else -1.0
    R = np.asarray(R, dtype=float)
    b = np.arcsin(np.clip(sign * R[..., i, k], -1.0, 1.0))
    a = np.arctan2(-sign * R[..., j, k], R[..., k, k])
    c = np.arctan2(-sign * R[..., i, j], R[..., i, i])
    # Gimbal lock: c = 0 is fixed.
    gl = np.abs(np.cos(b)) < 1e-9
    if np.any(gl):
        a = np.where(gl, np.arctan2(sign * R[..., k, j], R[..., j, j]), a)
        c = np.where(gl, 0.0, c)
    return np.degrees(np.stack([a, b, c], axis=-1))


def matrix_to_quat(R):
    """Quaternion (w, x, y, z) of a rotation matrix (Shepperd's method: it
    starts from the largest of w², x², y², z², which is also stable for
    180° rotations, where the antisymmetric elements of R vanish)."""
    R = np.asarray(R, dtype=float)
    shp = R.shape[:-2]
    M = R.reshape(-1, 3, 3)
    tr = M[:, 0, 0] + M[:, 1, 1] + M[:, 2, 2]
    cand = np.stack([tr, M[:, 0, 0], M[:, 1, 1], M[:, 2, 2]], axis=1)
    k = np.argmax(cand, axis=1)
    q = np.empty((len(M), 4))
    for i in range(len(M)):
        m = M[i]
        if k[i] == 0:
            s = 2.0 * np.sqrt(max(1.0 + tr[i], 1e-300))
            q[i] = [s / 4, (m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s]
        elif k[i] == 1:
            s = 2.0 * np.sqrt(max(1.0 + m[0, 0] - m[1, 1] - m[2, 2], 1e-300))
            q[i] = [(m[2, 1] - m[1, 2]) / s, s / 4, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s]
        elif k[i] == 2:
            s = 2.0 * np.sqrt(max(1.0 - m[0, 0] + m[1, 1] - m[2, 2], 1e-300))
            q[i] = [(m[0, 2] - m[2, 0]) / s, (m[0, 1] + m[1, 0]) / s, s / 4, (m[1, 2] + m[2, 1]) / s]
        else:
            s = 2.0 * np.sqrt(max(1.0 - m[0, 0] - m[1, 1] + m[2, 2], 1e-300))
            q[i] = [(m[1, 0] - m[0, 1]) / s, (m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, s / 4]
    q[q[:, 0] < 0] *= -1                                  # w ≥ 0 by convention
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    return q.reshape(shp + (4,))


def quat_to_matrix(q):
    q = np.asarray(q, dtype=float)
    q = q / np.linalg.norm(q, axis=-1, keepdims=True)
    w, x, y, z = q[..., 0], q[..., 1], q[..., 2], q[..., 3]
    R = np.empty(q.shape[:-1] + (3, 3))
    R[..., 0, 0] = 1 - 2 * (y * y + z * z); R[..., 0, 1] = 2 * (x * y - z * w); R[..., 0, 2] = 2 * (x * z + y * w)
    R[..., 1, 0] = 2 * (x * y + z * w); R[..., 1, 1] = 1 - 2 * (x * x + z * z); R[..., 1, 2] = 2 * (y * z - x * w)
    R[..., 2, 0] = 2 * (x * z - y * w); R[..., 2, 1] = 2 * (y * z + x * w); R[..., 2, 2] = 1 - 2 * (x * x + y * y)
    return R


def align(a, b):
    """Minimal rotation that takes direction a to direction b."""
    a = np.asarray(a, float) / np.linalg.norm(a)
    b = np.asarray(b, float) / np.linalg.norm(b)
    v = np.cross(a, b)
    c = float(np.dot(a, b))
    if c < -1 + 1e-9:                         # opposite: 180° about a perpendicular axis
        p = np.cross(a, [1.0, 0, 0])
        if np.linalg.norm(p) < 1e-6:
            p = np.cross(a, [0, 1.0, 0])
        return axis_angle(p, np.pi)
    s = np.linalg.norm(v)
    if s < 1e-12:
        return np.eye(3)
    return axis_angle(v, np.arctan2(s, c))
