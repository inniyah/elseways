# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Synthetic test animations (BVH) with skeletons different from the
templates: a mocap-style biped (T-pose, 3 vertebrae, clavicles, toes) and a
quadruped (3 vertebrae, 2-bone neck, 3-bone tail, hocks). Units in cm, +Y up,
facing +Z, the character's left side at +X."""
import numpy as np

from .bvh import Motion
from .rotations import elementary


def _skeleton(spec):
    names = [n for n, _, _ in spec]
    idx = {n: i for i, n in enumerate(names)}
    parents = np.array([idx[p] if p else -1 for _, p, _ in spec])
    rest = np.array([pos for _, _, pos in spec], float)
    return names, parents, rest


def _mirror(spec, left="Left", right="Right"):
    out = list(spec)
    for n, p, pos in spec:
        if left in n:
            out.append((n.replace(left, right), p.replace(left, right) if p and left in p else p,
                        (-pos[0], pos[1], pos[2])))
    return out


def biped_walk(frames=60, fps=30):
    spec = [("Hips", None, (0, 95, 0)), ("Spine", "Hips", (0, 105, 0)), ("Spine1", "Spine", (0, 118, 0)),
            ("Spine2", "Spine1", (0, 132, 0)), ("Neck", "Spine2", (0, 148, 0)), ("Head", "Neck", (0, 158, 0)),
            ("Head_end", "Head", (0, 175, 0))]
    side = [("LeftShoulder", "Spine2", (8, 143, 0)), ("LeftArm", "LeftShoulder", (18, 143, 0)),
            ("LeftForeArm", "LeftArm", (45, 143, 0)), ("LeftHand", "LeftForeArm", (70, 143, 0)),
            ("LeftHand_end", "LeftHand", (80, 143, 0)),
            ("LeftUpLeg", "Hips", (9, 92, 0)), ("LeftLeg", "LeftUpLeg", (9, 50, 0)),
            ("LeftFoot", "LeftLeg", (9, 8, 0)), ("LeftToeBase", "LeftFoot", (9, 2, 12)),
            ("LeftToeBase_end", "LeftToeBase", (9, 2, 20))]
    names, parents, rest = _skeleton(_mirror(spec + side))
    t = np.arange(frames) / fps
    ph = 2 * np.pi * t                                   # one full step per second
    R = np.tile(np.eye(3), (frames, len(names), 1, 1))
    j = {n: i for i, n in enumerate(names)}
    X = lambda a: elementary("X", np.radians(a))
    Y = lambda a: elementary("Y", np.radians(a))
    Z = lambda a: elementary("Z", np.radians(a))
    for s, off in (("Left", 0.0), ("Right", np.pi)):
        p = ph + off
        R[:, j[s + "UpLeg"]] = X(-25 * np.sin(p))
        R[:, j[s + "Leg"]] = X(45 * np.maximum(0, np.sin(p + 0.9)) ** 1.5)
        R[:, j[s + "Foot"]] = X(-10 * np.sin(p))
        down = -70 if s == "Left" else 70                # from T-pose to arms down
        R[:, j[s + "Arm"]] = Z(np.full(frames, down)) @ X(20 * np.sin(p))
        R[:, j[s + "ForeArm"]] = X(-20 - 10 * np.sin(p))
    R[:, j["Spine"]] = Y(6 * np.sin(ph))
    R[:, j["Head"]] = X(4 * np.sin(2 * ph))
    trans = np.stack([np.zeros(frames), 2 * np.sin(2 * ph), 80 * t], axis=1)
    return Motion(names, parents, rest, R, trans, 1 / fps)


def quadruped_walk(frames=60, fps=30):
    spec = [("Pelvis", None, (0, 60, -35)), ("Spine1", "Pelvis", (0, 62, -15)), ("Spine2", "Spine1", (0, 63, 5)),
            ("Chest", "Spine2", (0, 62, 25)), ("Neck1", "Chest", (0, 70, 35)), ("Neck2", "Neck1", (0, 78, 42)),
            ("Head", "Neck2", (0, 82, 50)), ("Head_end", "Head", (0, 78, 68)),
            ("Tail1", "Pelvis", (0, 62, -42)), ("Tail2", "Tail1", (0, 58, -55)), ("Tail3", "Tail2", (0, 50, -65)),
            ("Tail3_end", "Tail3", (0, 42, -72))]
    side = [("LeftHip", "Pelvis", (8, 58, -35)), ("LeftKnee", "LeftHip", (9, 38, -30)),
            ("LeftHock", "LeftKnee", (9, 20, -40)), ("LeftPaw", "LeftHock", (9, 3, -38)),
            ("LeftPaw_end", "LeftPaw", (9, 1, -32)),
            ("LeftScapula", "Chest", (7, 62, 25)), ("LeftElbow", "LeftScapula", (8, 40, 27)),
            ("LeftWrist", "LeftElbow", (8, 15, 26)), ("LeftFrontPaw", "LeftWrist", (8, 3, 28)),
            ("LeftFrontPaw_end", "LeftFrontPaw", (8, 1, 33))]
    names, parents, rest = _skeleton(_mirror(spec + side))
    t = np.arange(frames) / fps
    ph = 2 * np.pi * t
    R = np.tile(np.eye(3), (frames, len(names), 1, 1))
    j = {n: i for i, n in enumerate(names)}
    X = lambda a: elementary("X", np.radians(a))
    Y = lambda a: elementary("Y", np.radians(a))
    phase = {"LeftHip": 0.0, "LeftScapula": 0.5 * np.pi, "RightHip": np.pi, "RightScapula": 1.5 * np.pi}
    for root, off in phase.items():
        p = ph + off
        R[:, j[root]] = X(-22 * np.sin(p))
        if "Hip" in root:
            k = root.replace("Hip", "Knee")
            R[:, j[k]] = X(-25 * np.maximum(0, np.sin(p + 0.8)))
            R[:, j[root.replace("Hip", "Hock")]] = X(30 * np.maximum(0, np.sin(p + 0.8)))
        else:
            R[:, j[root.replace("Scapula", "Wrist")]] = X(40 * np.maximum(0, np.sin(p + 0.8)))
    R[:, j["Tail1"]] = Y(18 * np.sin(ph))
    R[:, j["Tail2"]] = Y(12 * np.sin(ph - 0.5))
    R[:, j["Neck1"]] = X(6 * np.sin(2 * ph))
    trans = np.stack([np.zeros(frames), 1.5 * np.sin(2 * ph), 90 * t], axis=1)
    return Motion(names, parents, rest, R, trans, 1 / fps)
