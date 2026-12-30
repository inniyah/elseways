# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Editing of keyframe clips (logic, no interface; used by the viewer).

The clip is edited in the space of its reference skeleton (the "editing
armature"): the template named in the clip ("skeleton" key), or the rig
itself if the clip has no reference. What is shown is the clip applied to the
rig (keyframes.clip_motion_for_rig: with a "pose" mode transfer if the
armature is a template). A mouse rotation is a rotation in world axes about a
joint; since "pose" mode copies the bones' world directions, that same
rotation is applied to the joint of the editing armature, and its children
follow it.
"""
import copy

import numpy as np

from .bvh import Motion
from .deform import forward_kinematics
from .keyframes import Clip, _axis_angle_key, _key_quat, save_clip
from .rotations import matrix_to_quat, quat_to_matrix
from .retarget import match_skeletons, retarget


class ClipEditor:
    def __init__(self, rig_joints, rig_parents, rig_names, data=None, skeleton=None, name="clip"):
        self.rig_joints = np.asarray(rig_joints, float)
        self.rig_parents = np.asarray(rig_parents)
        self.rig_names = list(rig_names)
        data = copy.deepcopy(data) if data else {}
        self.skeleton = str(data.get("skeleton") or skeleton or "")
        if self.skeleton:
            from .skeleton import find_template, load_template
            sk = load_template(find_template(self.skeleton))
            self.names, self.parents, self.rest = list(sk.names), np.asarray(sk.parents), np.asarray(sk.positions, float)
            self.mapping = match_skeletons(self.rest, self.parents, self.rig_joints, self.rig_parents)
        else:
            self.names, self.parents, self.rest = self.rig_names, self.rig_parents, self.rig_joints
            self.mapping = None
        self.height = float(np.ptp(self.rest[:, 1])) or 1.0
        from .frames import bind_frames
        frames = bind_frames(self.rest, self.parents)
        self.name = str(data.get("name") or name)
        self.duration = float(data.get("duration", 2.0))
        self.loop = bool(data.get("loop", False))
        self.interpolation = data.get("interpolation", "cubic")
        self.root_units = data.get("root_units", "height")
        # Keys as quaternions (w, x, y, z), per joint of the armature.
        self.keys = {}
        for n, ks in (data.get("joints") or {}).items():
            if n in self.names:
                self.keys[n] = sorted(((float(k["t"]), _key_quat(k, n, frames, self.names)) for k in ks),
                                      key=lambda x: x[0])
        self.root = [(float(k["t"]), np.asarray(k["position"], float)) for k in (data.get("root") or [])]
        self._undo, self._redo = [], []
        self._clip = None
        self.dirty = False

    # -------------------------------------------------------------- consulta
    def clip(self):
        if self._clip is None:
            d = self._as_dict(quat=True)
            self._clip = Clip.from_dict(d)
        return self._clip

    def local_rotations(self, t):
        """Local rotations (s, 3, 3) of the editing armature and root at t."""
        R, root = self.clip().pose(self.names, t, self.height)
        return R, root

    def rig_matrices(self, t, override=None, root_override=None):
        """Joint matrices of the rig at t (override: {name: local R} to show a
        rotation in progress before setting it as a key)."""
        R, root = self.local_rotations(t)
        if root_override is not None:
            root = np.asarray(root_override, float)
        if override:
            for n, r in override.items():
                R[self.names.index(n)] = r
        if self.mapping is not None:
            m = Motion(self.names, self.parents, self.rest, R[None], np.asarray(root, float)[None], 1 / 30)
            out = retarget(m, self.rig_joints, self.rig_parents, self.rig_names, mapping=self.mapping, mode="pose")
            R, root = out.rotations[0], out.root_translation[0]
        return forward_kinematics(self.rig_joints, self.rig_parents, R, root)

    def world_rotations(self, R):
        W = np.empty_like(R)
        for j, p in enumerate(self.parents):
            W[j] = R[j] if p < 0 else W[p] @ R[j]
        return W

    def rotated(self, t, name, dW, base=None):
        """Local rotation of `name` after applying dW (3x3, in world axes) about
        the joint itself, starting from its rotation at t (or from base)."""
        R, _ = self.local_rotations(t)
        j = self.names.index(name)
        if base is not None:
            R[j] = base
        W = self.world_rotations(R)
        p = self.parents[j]
        Wp = W[p] if p >= 0 else np.eye(3)
        return Wp.T @ (dW @ W[j])

    # ------------------------------------------------- inverse kinematics
    def chain(self, effector):
        """(root, middle, end) of the two-bone chain that ends at `effector`,
        or None if it does not have two ancestors."""
        e = self.names.index(effector)
        m = self.parents[e]
        r = self.parents[m] if m >= 0 else -1
        if m < 0 or r < 0:
            return None
        return self.names[r], self.names[m], effector

    def positions(self, R, root=None):
        """Joint positions of the editing armature."""
        M = forward_kinematics(self.rest, self.parents, R, root)
        return np.einsum("sij,sj->si", M[:, :3, :3], self.rest) + M[:, :3, 3]

    def ik_chain(self, effector, length=None):
        """Joints rotated when `effector` is dragged with inverse kinematics,
        from the top of the chain down to the effector's parent.

        length None ("auto"): up the skeleton until the first branching joint
        (one with several children, like the chest or the hips), which is not
        included: the limb or segment the joint belongs to (shoulder and elbow
        for the wrist, the shoulder alone for the elbow, the lower spine for
        the hips). If the effector hangs directly from a branching joint (the
        shoulder from the chest), the chain is empty and the joint is simply
        rotated instead. length n: the n joints above, crossing branches
        (fewer near the root). The root has no chain: dragging it moves the
        whole body (move_root)."""
        e = self.names.index(effector)
        children = np.bincount(self.parents[self.parents >= 0], minlength=len(self.names))
        chain = []
        j = self.parents[e]
        while j >= 0:
            if length is None:
                if children[j] > 1:
                    break
            elif len(chain) >= length:
                break
            chain.append(j)
            j = self.parents[j]
        return [self.names[x] for x in reversed(chain)]

    def solve_ik(self, t, effector, target, base=None, keep_orientation=False, length=None):
        """Inverse kinematics for the chain of `effector` (see ik_chain): new
        local rotations of its joints so that `effector` reaches `target` (in
        the editing armature's space). One bone: it points at the target. Two
        bones: analytic solution (law of cosines) keeping the plane in which
        the limb bends. Three or more: FABRIK. Out of reach, the chain stretches
        towards the target. base: starting local rotations (by default, the
        clip's at t). keep_orientation: the effector keeps its world
        orientation (e.g. a flat foot stays flat); its local rotation is then
        included in the result. Returns {name: local R}."""
        chain = self.ik_chain(effector, length)
        if not chain:
            return {}
        R, root = self.local_rotations(t)
        if base:
            for n, rr in base.items():
                R[self.names.index(n)] = rr
        idx = [self.names.index(n) for n in chain] + [self.names.index(effector)]
        P = self.positions(R, root)
        X = P[idx].copy()
        target = np.asarray(target, float)
        if len(chain) == 1:
            new = self._aim(X, target)
        elif len(chain) == 2:
            new = self._two_bone(R, idx, X, target)
        else:
            new = self._fabrik(X, target)
        if new is None:
            return {}
        return self._pose_chain(R, root, idx, new, keep_orientation)

    @staticmethod
    def _aim(X, target):
        """One bone: the end goes to the point of the bone's sphere nearest
        the target (the bone points at it)."""
        d = target - X[0]
        if np.linalg.norm(d) < 1e-9:
            return None
        return np.array([X[0], X[0] + np.linalg.norm(X[1] - X[0]) * d / np.linalg.norm(d)])

    def _two_bone(self, R, idx, X, target):
        """Two bones: new positions of the middle joint and the end, keeping the
        plane in which the limb bends."""
        r, m, e = idx
        pr, pm, pe = X
        a, b = np.linalg.norm(pm - pr), np.linalg.norm(pe - pm)
        to = target - pr
        dist = np.linalg.norm(to)
        if dist < 1e-9 or a < 1e-9 or b < 1e-9:
            return None
        u = to / dist
        d = np.clip(dist, abs(a - b) + 1e-6 * (a + b), (a + b) * (1 - 1e-6))
        # Bend plane: that of the current elbow / knee if it is clearly
        # bent; if the limb is nearly straight, that plane would be decided by a
        # minimal bend to any side, so the anatomical direction is used
        # (knees forward, elbows backward).
        # The bend is measured relative to the limb as it is (not relative
        # to the direction of the target) and, if clear, its plane is kept.
        W = self.world_rotations(R)
        cur = (pe - pr) / max(np.linalg.norm(pe - pr), 1e-12)
        cur_off = (pm - pr) - ((pm - pr) @ cur) * cur
        bend = None
        if np.linalg.norm(cur_off) >= 0.15 * a:
            n = np.cross(cur, cur_off)
            bend = np.cross(n / np.linalg.norm(n), u)
            if np.linalg.norm(bend) < 1e-6:                      # target along the plane's normal
                bend = None
        if bend is None:
            p0 = self.parents[r]
            hint = (W[p0] if p0 >= 0 else np.eye(3)) @ self._bend_hint(r, e)
            bend = hint - (hint @ u) * u
            if np.linalg.norm(bend) < 1e-6:
                bend = np.cross(u, [1.0, 0.0, 0.0])
        bend /= np.linalg.norm(bend)
        x = (a * a - b * b + d * d) / (2 * d)              # law of cosines
        h = np.sqrt(max(a * a - x * x, 0.0))
        return np.array([pr, pr + x * u + h * bend, pr + d * u])

    @staticmethod
    def _fabrik(X, target, iterations=60, tol=1e-7):
        """Three or more bones: FABRIK (Aristidou and Lasenby, 2011), starting
        from the current pose so that the chain keeps its general shape."""
        X = X.copy()
        lengths = np.linalg.norm(np.diff(X, axis=0), axis=1)
        base = X[0].copy()
        if np.linalg.norm(target - base) >= lengths.sum():        # out of reach: stretch towards it
            u = (target - base) / max(np.linalg.norm(target - base), 1e-12)
            return np.concatenate([[base], base + np.cumsum(lengths)[:, None] * u])
        for _ in range(iterations):
            X[-1] = target
            for i in range(len(X) - 2, -1, -1):                   # backwards, from the target
                d = X[i] - X[i + 1]
                X[i] = X[i + 1] + lengths[i] * d / max(np.linalg.norm(d), 1e-12)
            X[0] = base
            for i in range(1, len(X)):                            # forwards, from the fixed base
                d = X[i] - X[i - 1]
                X[i] = X[i - 1] + lengths[i - 1] * d / max(np.linalg.norm(d), 1e-12)
            if np.linalg.norm(X[-1] - target) < tol * max(lengths.sum(), 1e-12):
                break
        return X

    def _pose_chain(self, R, root, idx, new, keep_orientation):
        """Local rotations that put the chain's joints at the new positions:
        from the top down, each joint takes the minimal world rotation that
        turns its bone towards the new position of the next joint."""
        R = R.copy()
        W0 = self.world_rotations(R)
        e = idx[-1]
        out = {}
        for i, j in enumerate(idx[:-1]):
            P = self.positions(R, root)
            Q = _min_rotation(P[idx[i + 1]] - P[j], new[i + 1] - new[i])
            W = self.world_rotations(R)
            p = self.parents[j]
            Wp = W[p] if p >= 0 else np.eye(3)
            R[j] = Wp.T @ (Q @ W[j])
            out[self.names[j]] = R[j]
        if keep_orientation:
            W = self.world_rotations(R)
            out[self.names[e]] = W[self.parents[e]].T @ W0[e]     # the end does not rotate in the world
        return out

    # ------------------------------------------------------------ the root
    def root_position(self, t):
        """Root displacement at t (editing armature's units)."""
        return np.asarray(self.local_rotations(t)[1], float)

    def set_root_key(self, t, position, tol=1e-3):
        """Sets (or replaces) a key of the root's displacement at t (editing
        armature's units): moves the whole body."""
        self._snapshot()
        p = np.asarray(position, float)
        if self.root_units == "height":
            p = p / self.height
        if not self.root:
            self.root = [(0.0, np.zeros(3))]                 # the implicit rest position, kept at t = 0
        ks = [(tt, pp) for tt, pp in self.root if abs(tt - t) > tol]
        ks.append((float(t), p))
        self.root = sorted(ks, key=lambda x: x[0])
        self._changed()

    def _bend_hint(self, r, e):
        """Direction in which the middle joint of the chain r→e bends, in the
        rest pose (+Y up, facing +Z): a chain going down vertically (leg)
        bends forward; a lateral one (arm), backward."""
        v = self.rest[e] - self.rest[r]
        vertical = -v[1] > 0.7 * np.linalg.norm(v)
        return np.array([0.0, 0.0, 1.0 if vertical else -1.0])

    def set_keys(self, rotations, t, tol=1e-3):
        """Sets several keys at once (a single undo step)."""
        self._snapshot()
        for name, Rl in rotations.items():
            q = matrix_to_quat(np.asarray(Rl))
            ks = [(tt, qq) for tt, qq in self.keys.get(name, []) if abs(tt - t) > tol]
            ks.append((float(t), q))
            self.keys[name] = sorted(ks, key=lambda x: x[0])
        self._changed()

    def key_times(self, name=None):
        if name is not None:
            return [t for t, _ in self.keys.get(name, [])]
        return sorted({round(t, 4) for ks in self.keys.values() for t, _ in ks})

    # ---------------------------------------------------------------- editing
    def _snapshot(self):
        self._undo.append(copy.deepcopy((self.keys, self.root, self.duration, self.loop, self.interpolation)))
        self._redo.clear()
        if len(self._undo) > 200:
            self._undo.pop(0)

    def _changed(self):
        self._clip = None
        self.dirty = True

    def set_key(self, name, t, R, tol=1e-3):
        """Sets (or replaces) the key of `name` at time t."""
        self._snapshot()
        q = matrix_to_quat(np.asarray(R))
        ks = [(tt, qq) for tt, qq in self.keys.get(name, []) if abs(tt - t) > tol]
        ks.append((float(t), q))
        self.keys[name] = sorted(ks, key=lambda x: x[0])
        self._changed()

    def delete_key(self, name, t, tol=1 / 60):
        ks = self.keys.get(name, [])
        keep = [(tt, q) for tt, q in ks if abs(tt - t) > tol]
        if len(keep) == len(ks):
            return False
        self._snapshot()
        if keep:
            self.keys[name] = keep
        else:
            del self.keys[name]
        self._changed()
        return True

    def set_duration(self, d):
        self._snapshot()
        self.duration = max(float(d), 1 / 30)
        self._changed()

    def set_loop(self, loop):
        self._snapshot()
        self.loop = bool(loop)
        self._changed()

    def set_interpolation(self, interp):
        self._snapshot()
        self.interpolation = interp
        self._changed()

    def undo(self):
        if not self._undo:
            return False
        self._redo.append(copy.deepcopy((self.keys, self.root, self.duration, self.loop, self.interpolation)))
        self.keys, self.root, self.duration, self.loop, self.interpolation = self._undo.pop()
        self._changed()
        return True

    def redo(self):
        if not self._redo:
            return False
        self._undo.append(copy.deepcopy((self.keys, self.root, self.duration, self.loop, self.interpolation)))
        self.keys, self.root, self.duration, self.loop, self.interpolation = self._redo.pop()
        self._changed()
        return True

    # ------------------------------------------------------------------ saving
    def _as_dict(self, quat=False):
        joints = {}
        for n, ks in self.keys.items():
            out = []
            for t, q in ks:
                if quat:
                    out.append({"t": t, "quat": [float(x) for x in q]})
                else:
                    ax, ang = _axis_angle_key(q)
                    out.append({"t": round(t, 4), "axis": [round(float(x), 4) for x in ax], "angle": round(ang, 2)})
            joints[n] = out
        root = [{"t": round(t, 4), "position": [round(float(x), 5) for x in p]} for t, p in self.root] or \
               [{"t": 0.0, "position": [0.0, 0.0, 0.0]}]
        d = {"name": self.name}
        if self.skeleton:
            d["skeleton"] = self.skeleton
        d.update({"duration": round(self.duration, 4), "loop": self.loop, "interpolation": self.interpolation,
                  "root_units": self.root_units, "joints": joints, "root": root})
        return d

    def save(self, path):
        save_clip(path, self._as_dict())
        self.dirty = False


def _min_rotation(a, b):
    """Minimal rotation (3x3) that takes direction a to direction b."""
    from .rotations import axis_angle
    a = np.asarray(a, float) / np.linalg.norm(a)
    b = np.asarray(b, float) / np.linalg.norm(b)
    c = np.cross(a, b)
    s, co = np.linalg.norm(c), float(np.clip(a @ b, -1.0, 1.0))
    if s < 1e-12:
        if co > 0:
            return np.eye(3)
        perp = np.cross(a, [1.0, 0.0, 0.0])
        if np.linalg.norm(perp) < 1e-6:
            perp = np.cross(a, [0.0, 1.0, 0.0])
        return axis_angle(perp, np.pi)
    return axis_angle(c, np.arctan2(s, co))


def load_clip_data(path):
    """Dictionary of a YAML clip (with PyYAML if available; otherwise the built-in reader)."""
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    try:
        import yaml
        return yaml.safe_load(text)
    except ImportError:
        from .miniyaml import loads_nested
        return loads_nested(text)
