# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Runtime helpers for games: sampling animations at any time, blending poses
and skinning a rigged character (NumPy only).

A pose is a pair (R, root): R (s, 3, 3) local rotations in autorig's
convention (relative to the rest pose, about each joint, composed from
parents to children) and root (3,) the root's displacement from the rest
position, in the model's units.

    from autorig.runtime import Character, sample, blend
    hero = Character.load("models/hero")               # hero_weights.npz + hero.obj
    walk = hero.retarget(load_bvh("walk.bvh"))         # once, at load time
    R, root = sample(walk, t, loop=True)               # any time, interpolated
    vertices = hero.skin(R, root, method="dqs")        # or hero.gpu_data(R, root)
"""
import numpy as np

from .deform import bone_transforms, dual_quaternions, forward_kinematics, skin_method
from .keyframes import slerp
from .rotations import matrix_to_quat, quat_to_matrix


def sample(motion, t, loop=True, accumulate_root=True):
    """Pose of a bvh.Motion at time t (seconds), interpolated between frames:
    rotations with slerp (short path), root linearly. loop: the motion
    repeats (time wraps; the last frame blends into the first) or, if False,
    t is clamped to the ends. accumulate_root: in a loop whose root moves
    forward (a run with root motion), every cycle adds its advance instead of
    jumping back to the start. Returns (R (s, 3, 3), root (3,))."""
    F, dt = motion.frames, motion.frame_time
    rot, rt = motion.rotations, np.asarray(motion.root_translation, float)
    if F == 1:
        return rot[0].copy(), rt[0].copy()
    if loop:
        period = F * dt
        cycles = np.floor(t / period)
        u = (t - cycles * period) / dt
        i = int(np.floor(u)) % F
        j = (i + 1) % F
        h = u - np.floor(u)
        advance = (rt[-1] - rt[0]) * F / (F - 1) if accumulate_root else np.zeros(3)
        p0, p1 = rt[i], rt[j] + (advance if j == 0 else 0)
        root = (1 - h) * p0 + h * p1 + cycles * advance
    else:
        u = float(np.clip(t / dt, 0, F - 1))
        i = min(int(np.floor(u)), F - 2)
        j, h = i + 1, u - i
        root = (1 - h) * rt[i] + h * rt[j]
    qa, qb = matrix_to_quat(rot[i]), matrix_to_quat(rot[j])
    return quat_to_matrix(slerp(qa, qb, np.full(len(qa), h))), root


def blend(pose_a, pose_b, w):
    """Blend of two poses (R, root): w = 0 gives pose_a, w = 1 pose_b; per
    joint slerp along the short path. For transitions (cross-fades) and for
    mixing animations (e.g. walk and run by speed)."""
    (Ra, ra), (Rb, rb) = pose_a, pose_b
    qa, qb = matrix_to_quat(np.asarray(Ra)), matrix_to_quat(np.asarray(Rb))
    w = float(np.clip(w, 0.0, 1.0))
    return quat_to_matrix(slerp(qa, qb, np.full(len(qa), w))), (1 - w) * np.asarray(ra, float) + w * np.asarray(rb, float)


class Character:
    """A rigged mesh ready to be posed: rest vertices, the skeleton and the k
    largest influences per vertex (as saved by Rig.save)."""

    def __init__(self, rig, vertices):
        """rig: a dict from pipeline.load_rig_npz (or a pipeline.Rig);
        vertices: the model's rest vertices, in the OBJ's original order."""
        if hasattr(rig, "influences"):                     # a pipeline.Rig
            idx, w = rig.influences(4)
            rig = dict(names=np.array(rig.names), parents=rig.parents, joints=rig.joints, bones=rig.bones,
                       influence_bones=idx, influence_weights=w)
        self.names = [str(n) for n in rig["names"]]
        self.parents = np.asarray(rig["parents"])
        self.joints = np.asarray(rig["joints"], float)
        self.bones = np.asarray(rig["bones"])
        self.indices = np.asarray(rig["influence_bones"])
        self.weights = np.asarray(rig["influence_weights"], float)
        self.vertices = np.asarray(vertices, float)

    @classmethod
    def load(cls, prefix):
        """Loads <prefix>_weights.npz and <prefix>.obj (as written by Rig.save
        next to the model)."""
        from .mesh import load_obj
        from .pipeline import load_rig_npz
        v, _ = load_obj(prefix + ".obj")
        return cls(load_rig_npz(prefix + "_weights.npz"), v)

    def index(self, name):
        return self.names.index(name)

    def rest_pose(self):
        """(R, root) of the rest pose: identities and no displacement."""
        return np.repeat(np.eye(3)[None], len(self.names), axis=0), np.zeros(3)

    def retarget(self, motion, mode="pose"):
        """A motion of another skeleton (BVH, glTF) transferred to this one.
        Do it once when loading, not every frame."""
        from .retarget import retarget
        return retarget(motion, self.joints, self.parents, self.names, mode=mode)

    def joint_matrices(self, R, root=None):
        """World transforms (s, 4, 4) of the joints for a pose."""
        return forward_kinematics(self.joints, self.parents, R, root)

    def joint_positions(self, R, root=None):
        """World positions (s, 3) of the joints for a pose (e.g. to attach a
        sword to a hand, or to place a foot on uneven ground)."""
        M = self.joint_matrices(R, root)
        return np.einsum("sij,sj->si", M[:, :3, :3], self.joints) + M[:, :3, 3]

    def bone_matrices(self, R, root=None):
        """(bones, 4, 4): the transform of every bone, as a skinning shader
        expects them (index = the bone indices of the influences)."""
        return bone_transforms(self.joint_matrices(R, root), self.parents, self.bones)

    def skin(self, R, root=None, method="lbs"):
        """Deformed vertices (n, 3) on the CPU: "lbs", "dqs" or "mix"."""
        return skin_method(self.vertices, self.indices, self.weights, self.bone_matrices(R, root), method)

    def gpu_data(self, R, root=None):
        """What a GPU skinning shader needs each frame: bone matrices
        (bones, 4, 4) and their dual quaternions (bones, 2, 4) in (w, x, y, z).
        The per-vertex indices and weights (self.indices, self.weights) are
        uploaded once."""
        T = self.bone_matrices(R, root)
        return T, dual_quaternions(T)
