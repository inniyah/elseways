# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Reading and writing BVH (motion capture).

Convention: at rest all rotations are the identity and each joint is at the
sum of its ancestors' OFFSETs. In each frame, the rotation of a joint turns
its children about it, and rotations compose from parents to children. It is
the same convention as autorig.deform.forward_kinematics: BVH rotations can be
used directly as poses.
"""
from dataclasses import dataclass

import numpy as np

from .rotations import euler_to_matrix, matrix_to_euler


@dataclass
class Motion:
    names: list
    parents: np.ndarray          # (s,)
    rest: np.ndarray             # (s, 3) rest positions
    rotations: np.ndarray        # (F, s, 3, 3) local rotation of each joint
    root_translation: np.ndarray # (F, 3) displacement of the root from the rest pose
    frame_time: float

    @property
    def frames(self):
        return len(self.rotations)

    def world_rotations(self):
        """(F, s, 3, 3): accumulated rotation of each joint."""
        W = np.empty_like(self.rotations)
        for j, p in enumerate(self.parents):
            W[:, j] = self.rotations[:, j] if p < 0 else W[:, p] @ self.rotations[:, j]
        return W

    def positions(self):
        """(F, s, 3): joint positions in each frame."""
        W = self.world_rotations()
        P = np.empty((self.frames, len(self.names), 3))
        for j, p in enumerate(self.parents):
            if p < 0:
                P[:, j] = self.rest[j] + self.root_translation
            else:
                off = self.rest[j] - self.rest[p]
                P[:, j] = P[:, p] + np.einsum("fij,j->fi", W[:, p], off)
        return P


def load_bvh(path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        tokens = fh.read().split()
    pos = 0

    def take():
        nonlocal pos
        pos += 1
        return tokens[pos - 1]

    names, parents, offsets, channels = [], [], [], []
    stack = []
    assert take().upper() == "HIERARCHY"
    while True:
        tok = take()
        if tok in ("ROOT", "JOINT"):
            names.append(take())
            parents.append(stack[-1] if stack else -1)
            stack.append(len(names) - 1)
            channels.append([])
        elif tok == "End":
            take()                                    # "Site"
            names.append(names[stack[-1]] + "_end")
            parents.append(stack[-1])
            stack.append(len(names) - 1)
            channels.append([])
        elif tok == "{":
            continue
        elif tok == "}":
            stack.pop()
        elif tok == "OFFSET":
            offsets.append([float(take()) for _ in range(3)])
        elif tok == "CHANNELS":
            channels[stack[-1]] = [take() for _ in range(int(take()))]
        elif tok == "MOTION":
            break
    take()                                            # "Frames:"
    nframes = int(take())
    take(); take()                                    # "Frame" "Time:"
    frame_time = float(take())
    ncols = sum(len(c) for c in channels)
    data = np.array(tokens[pos:pos + nframes * ncols], dtype=float).reshape(nframes, ncols)

    s = len(names)
    parents = np.array(parents)
    offsets = np.array(offsets)
    rest = np.zeros((s, 3))
    for j, p in enumerate(parents):
        rest[j] = offsets[j] + (rest[p] if p >= 0 else 0)
    rot = np.tile(np.eye(3), (nframes, s, 1, 1))
    trans = np.zeros((nframes, 3))
    col = 0
    for j, ch in enumerate(channels):
        rch = [c for c in ch if c.endswith("rotation")]
        if rch:
            order = "".join(c[0].upper() for c in rch)
            ang = np.stack([data[:, col + ch.index(c)] for c in rch], axis=1)
            rot[:, j] = euler_to_matrix(ang, order)
        if parents[j] < 0:
            for axis, c in enumerate(("Xposition", "Yposition", "Zposition")):
                if c in ch:
                    trans[:, axis] = data[:, col + ch.index(c)] - offsets[j][axis]
        col += len(ch)
    return Motion(names, parents, rest, rot, trans, frame_time)


def save_bvh(path, motion, order="ZXY", skip_end_sites=True):
    """Writes a BVH. Joints without children are written as End Sites."""
    names, parents, rest = motion.names, motion.parents, motion.rest
    children = [[] for _ in names]
    for j, p in enumerate(parents):
        if p >= 0:
            children[p].append(j)
    root = int(np.flatnonzero(parents < 0)[0])
    lines, written = ["HIERARCHY"], []

    def emit(j, depth):
        ind = "  " * depth
        off = rest[j] - (rest[parents[j]] if parents[j] >= 0 else 0)
        if parents[j] >= 0 and not children[j] and skip_end_sites:
            lines.append(f"{ind}End Site")
            lines.append(f"{ind}{{")
            lines.append(f"{ind}  OFFSET {off[0]:.6f} {off[1]:.6f} {off[2]:.6f}")
            lines.append(f"{ind}}}")
            return
        kind = "ROOT" if parents[j] < 0 else "JOINT"
        lines.append(f"{ind}{kind} {names[j]}")
        lines.append(f"{ind}{{")
        lines.append(f"{ind}  OFFSET {off[0]:.6f} {off[1]:.6f} {off[2]:.6f}")
        rot = " ".join(f"{c}rotation" for c in order)
        if parents[j] < 0:
            lines.append(f"{ind}  CHANNELS 6 Xposition Yposition Zposition {rot}")
        else:
            lines.append(f"{ind}  CHANNELS 3 {rot}")
        written.append(j)
        for c in children[j]:
            emit(c, depth + 1)
        if not children[j]:
            lines.append(f"{ind}  End Site")
            lines.append(f"{ind}  {{")
            lines.append(f"{ind}    OFFSET 0 0 0")
            lines.append(f"{ind}  }}")
        lines.append(f"{ind}}}")

    emit(root, 0)
    lines.append("MOTION")
    lines.append(f"Frames: {motion.frames}")
    lines.append(f"Frame Time: {motion.frame_time:.6f}")
    eul = {j: matrix_to_euler(motion.rotations[:, j], order) for j in written}
    for f in range(motion.frames):
        vals = []
        for j in written:
            if parents[j] < 0:
                vals += list(rest[j] + motion.root_translation[f])
            vals += list(eul[j][f])
        lines.append(" ".join(f"{x:.5f}" for x in vals))
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")
