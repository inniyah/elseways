# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Keyframe animation with quaternions.

A clip stores, for each joint (by name), keys (time, quaternion) of the
joint's rotation in autorig's convention: relative to the rest pose, about
the joint itself, composed from parents to children. That is why a clip
written for a template (e.g. "humanoid") applies as is to every model rigged
with it (and, through clip_motion_for_rig, to rigs with another rest pose).

Interpolation:
- "linear": slerp along the short path between consecutive keys.
- "cubic": spherical cubic Bézier per segment (De Casteljau with slerp),
  with tangents from the neighbouring keys weighted by the real time between
  keys (non-uniform Catmull-Rom): smooth at any key spacing.
Each joint's quaternions are adjusted to the hemisphere of the previous key
(q and -q are the same rotation): it never goes the long way round.

Author format (dict / YAML):
    duration: 1.0
    loop: true
    interpolation: cubic
    joints:
      lknee:
        - {t: 0.0, axis: [1, 0, 0], angle: 0}
        - {t: 0.5, axis: [1, 0, 0], angle: 40}
      lelbow:
        - {t: 0.0, quat: [1, 0, 0, 0]}
        - {t: 0.4, axis: [0, 1, 0], angle: 90, space: local}   # the joint's own axes
    root:
      - {t: 0.0, position: [0, 0, 0]}
"""
from dataclasses import dataclass, field

import numpy as np

from .rotations import matrix_to_quat, quat_to_matrix, axis_angle


# ------------------------------------------------------------- cuaterniones
def qmul(a, b):
    aw, ax, ay, az = np.moveaxis(np.asarray(a, float), -1, 0)
    bw, bx, by, bz = np.moveaxis(np.asarray(b, float), -1, 0)
    return np.stack([aw * bw - ax * bx - ay * by - az * bz,
                     aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw], axis=-1)


def qconj(q):
    return np.asarray(q, float) * [1, -1, -1, -1]


def qlog(q):
    """Logarithm of a unit quaternion: (..., 3), axis · half angle."""
    q = np.asarray(q, float)
    v = q[..., 1:]
    s = np.linalg.norm(v, axis=-1, keepdims=True)
    ang = np.arctan2(s, q[..., :1])
    return np.where(s > 1e-12, v / np.maximum(s, 1e-300) * ang, v)


def qexp(v):
    v = np.asarray(v, float)
    a = np.linalg.norm(v, axis=-1, keepdims=True)
    k = np.where(a > 1e-12, np.sin(a) / np.maximum(a, 1e-300), 1.0)
    return np.concatenate([np.cos(a), v * k], axis=-1)


def slerp(a, b, h, shortest=True):
    """Spherical interpolation. a, b (..., 4); h (...). With shortest, along
    the short path (q and -q are the same rotation)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    h = np.asarray(h, float)[..., None]
    d = (a * b).sum(axis=-1, keepdims=True)
    if shortest:
        b = np.where(d < 0, -b, b)
        d = np.abs(d)
    th = np.arccos(np.clip(d, -1.0, 1.0))
    s = np.sin(th)
    near = s < 1e-6
    wa = np.where(near, 1 - h, np.sin((1 - h) * th) / np.where(near, 1, s))
    wb = np.where(near, h, np.sin(h * th) / np.where(near, 1, s))
    q = wa * a + wb * b
    return q / np.linalg.norm(q, axis=-1, keepdims=True)


def squad(q0, q1, s0, s1, h):
    """Shoemake's squad (kept for reference; clips use bezier_segment). The
    keys and their controls are already in consistent hemispheres, so the
    inner interpolations are not inverted."""
    return slerp(slerp(q0, q1, h, False), slerp(s0, s1, h, False),
                 2 * np.asarray(h) * (1 - np.asarray(h)), False)


def _squad_controls(q, loop):
    """Squad control points for a sequence of keys (n, 4)."""
    n = len(q)
    s = np.empty_like(q)
    for i in range(n):
        if not loop and (i == 0 or i == n - 1):
            s[i] = q[i]                        # ends: no pushing backwards
            continue
        if loop:
            prev, nxt = q[(i - 1) % n], q[(i + 1) % n]
        else:
            prev, nxt = q[max(i - 1, 0)], q[min(i + 1, n - 1)]
        qi = q[i]
        prev = prev if np.dot(prev, qi) >= 0 else -prev
        nxt = nxt if np.dot(nxt, qi) >= 0 else -nxt
        inv = qconj(qi)
        s[i] = qmul(qi, qexp(-(qlog(qmul(inv, nxt)) + qlog(qmul(inv, prev))) / 4))
    return s


def _tangents(times, q, loop, duration=None):
    """Angular velocity (rad/s, in each key's axes) at each key: derivative
    of the parabola through the key and its neighbours, with the real times
    (non-uniform Catmull-Rom). At the ends of a non-looping clip, the
    difference towards the only neighbour."""
    n = len(q)
    w = np.zeros((n, 3))
    if n < 2:
        return w
    for i in range(n):
        has_p = loop or i > 0
        has_n = loop or i < n - 1
        if has_n:
            j = (i + 1) % n
            dtn = (times[j] - times[i]) % duration if loop else times[j] - times[i]
            qn = q[j] if np.dot(q[j], q[i]) >= 0 else -q[j]
            dn = 2 * qlog(qmul(qconj(q[i]), qn)) / max(dtn, 1e-9)
        if has_p:
            k = (i - 1) % n
            dtp = (times[i] - times[k]) % duration if loop else times[i] - times[k]
            qp = q[k] if np.dot(q[k], q[i]) >= 0 else -q[k]
            dp = -2 * qlog(qmul(qconj(q[i]), qp)) / max(dtp, 1e-9)
        if has_p and has_n:
            w[i] = (dtn * dp + dtp * dn) / max(dtp + dtn, 1e-12)
        else:
            w[i] = dn if has_n else dp
    return w


def bezier_segment(qa, qb, wa, wb, dt, h):
    """Spherical cubic Bézier between qa and qb (duration dt) with angular
    velocities wa, wb at its ends; De Casteljau evaluation with slerp."""
    a = qmul(qa, qexp(np.asarray(wa) * dt / 6.0))
    b = qmul(qb, qexp(-np.asarray(wb) * dt / 6.0))
    l1, l2, l3 = slerp(qa, a, h), slerp(a, b, h), slerp(b, qb, h)
    return slerp(slerp(l1, l2, h), slerp(l2, l3, h), h)


# ---------------------------------------------------------------------- clip
@dataclass
class Track:
    times: np.ndarray            # (n,) crecientes
    quats: np.ndarray            # (n, 4), in the same hemisphere as the previous one
    controls: np.ndarray = None  # (n, 3) tangents (angular velocities) for cubic interpolation


@dataclass
class Clip:
    duration: float
    tracks: dict                                      # nombre -> Track
    root_times: np.ndarray = field(default_factory=lambda: np.zeros(1))
    root_positions: np.ndarray = field(default_factory=lambda: np.zeros((1, 3)))
    loop: bool = False
    interpolation: str = "cubic"
    root_in_heights: bool = False                     # root positions in character heights
    skeleton: str = ""                                # reference template (rotations relative to its rest pose)

    # ----------------------------------------------------------- construction
    @classmethod
    def from_dict(cls, data, frames=None, names=None):
        """frames/names: the rig's joint axes and their names, only needed if
        some key uses space: local."""
        loop = bool(data.get("loop", False))
        interp = data.get("interpolation", "cubic")
        tracks = {}
        for name, keys in (data.get("joints") or {}).items():
            keys = sorted(keys, key=lambda k: k["t"])
            t = np.array([float(k["t"]) for k in keys])
            q = np.array([_key_quat(k, name, frames, names) for k in keys])
            for i in range(1, len(q)):                # same hemisphere as the previous one
                if np.dot(q[i], q[i - 1]) < 0:
                    q[i] = -q[i]
            tracks[name] = Track(t, q, None)
        root = data.get("root") or [{"t": 0.0, "position": [0, 0, 0]}]
        root = sorted(root, key=lambda k: k["t"])
        rt = np.array([float(k["t"]) for k in root])
        rp = np.array([[float(x) for x in k["position"]] for k in root])
        dur = float(data.get("duration", max([rt.max()] + [tr.times.max() for tr in tracks.values()])))
        if interp == "cubic":                          # tangents with the real times
            for tr in tracks.values():
                tr.controls = _tangents(tr.times, tr.quats, loop, dur)
        return cls(dur, tracks, rt, rp, loop, interp, data.get("root_units") == "height",
                   str(data.get("skeleton") or ""))

    # ------------------------------------------------------------ muestreo
    def _segment(self, times, t):
        """Key indices and fraction for time t (looping if needed)."""
        n = len(times)
        if n == 1:
            return 0, 0, 0.0
        if self.loop:
            t = t % self.duration
            if t >= times[-1] or t < times[0]:        # segment crossing the end of the cycle
                span = self.duration - times[-1] + times[0]
                h = ((t - times[-1]) % self.duration) / span if span > 0 else 0.0
                return n - 1, 0, h
        t = np.clip(t, times[0], times[-1])
        i = min(int(np.searchsorted(times, t, side="right")) - 1, n - 2)
        h = (t - times[i]) / (times[i + 1] - times[i])
        return i, i + 1, h

    def rotation(self, name, t):
        tr = self.tracks.get(name)
        if tr is None:
            return np.array([1.0, 0, 0, 0])
        i, j, h = self._segment(tr.times, t)
        a, b = tr.quats[i], tr.quats[j]
        if self.interpolation == "cubic" and tr.controls is not None and len(tr.times) > 1:
            dt = tr.times[j] - tr.times[i]
            if j <= i:                                      # segment crossing the end of the cycle
                dt = self.duration - tr.times[i] + tr.times[j]
            b = b if np.dot(a, b) >= 0 else -b
            return bezier_segment(a, b, tr.controls[i], tr.controls[j], dt, h)
        return slerp(a, b, h)

    def cycle_offset(self):
        """Root advance per cycle in a loop that moves (e.g. a run); zero if the
        loop comes back to its place or is not a loop."""
        rp, rt = self.root_positions, self.root_times
        if not self.loop or len(rp) < 2 or np.linalg.norm(rp[-1] - rp[0]) < 1e-6 or rt[-1] <= rt[0]:
            return np.zeros(3)
        return (rp[-1] - rp[0]) * self.duration / (rt[-1] - rt[0])

    def root_position(self, t):
        rp, rt = self.root_positions, self.root_times
        d = self.cycle_offset()
        if self.loop and np.any(d):
            # Loop that moves forward: each cycle adds the advance; the last segment
            # links to the start of the next cycle (rp[0] + d), and the tangents
            # do not use the positions at the other end as neighbours.
            cycles = np.floor(t / self.duration)
            tt = t - cycles * self.duration
            base = cycles * d
            if tt >= rt[-1] or tt < rt[0]:
                span = self.duration - rt[-1] + rt[0]
                h = ((tt - rt[-1]) % self.duration) / span if span > 0 else 0.0
                return base + (1 - h) * rp[-1] + h * (rp[0] + d)
            i = min(int(np.searchsorted(rt, tt, side="right")) - 1, len(rt) - 2)
            j = i + 1
            h = (tt - rt[i]) / (rt[j] - rt[i])
            p0, p1 = rp[i], rp[j]
            if self.interpolation != "cubic" or len(rt) < 3:
                return base + (1 - h) * p0 + h * p1
            pm = rp[i - 1] if i > 0 else rp[-1] - d
            pp = rp[j + 1] if j + 1 < len(rp) else rp[0] + d
        else:
            i, j, h = self._segment(rt, t)
            p0, p1 = rp[i], rp[j]
            if self.interpolation != "cubic" or len(rt) < 3:
                return (1 - h) * p0 + h * p1
            n = len(rp)
            pm = rp[(i - 1) % n if self.loop else max(i - 1, 0)]
            pp = rp[(j + 1) % n if self.loop else min(j + 1, n - 1)]
            base = 0.0
        m0, m1 = (p1 - pm) / 2, (pp - p0) / 2              # Catmull-Rom
        h2, h3 = h * h, h * h * h
        return base + ((2 * h3 - 3 * h2 + 1) * p0 + (h3 - 2 * h2 + h) * m0
                       + (-2 * h3 + 3 * h2) * p1 + (h3 - h2) * m1)

    def pose(self, names, t, height=1.0):
        """(rotations (s, 3, 3), root translation) for a list of names.
        height: the character's height, if the root is in heights."""
        q = np.array([self.rotation(n, t) for n in names])
        return quat_to_matrix(q), self.root_position(t) * (height if self.root_in_heights else 1.0)

    def sample(self, names, parents, rest, fps=30, frames=None):
        """Samples at regular frames: returns a bvh.Motion."""
        from .bvh import Motion
        height = float(np.ptp(np.asarray(rest)[:, 1]))
        n = frames or max(2, int(round(self.duration * fps)) + (0 if self.loop else 1))
        R, T = [], []
        for f in range(n):
            r, p = self.pose(names, f / fps, height)
            R.append(r)
            T.append(p)
        return Motion(list(names), np.asarray(parents), np.asarray(rest), np.array(R), np.array(T), 1 / fps)


def _key_quat(k, name, frames, names):
    if "quat" in k:
        q = np.asarray(k["quat"], float)
        q = q / np.linalg.norm(q)
    else:
        R = axis_angle(np.asarray(k["axis"], float), np.radians(float(k["angle"])))
        q = matrix_to_quat(R)
    if k.get("space", "rest") == "local":
        if frames is None or names is None:
            raise ValueError("keys with space: local need the rig's axes")
        F = frames[list(names).index(name)]
        q = matrix_to_quat(F @ quat_to_matrix(q) @ F.T)
    return q


def load_clip(path, frames=None, names=None):
    """Reads a YAML clip (with PyYAML if available; otherwise with the built-in minimal reader)."""
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    return Clip.from_dict(_load_yaml_text(text), frames, names)


def _load_yaml_text(text):
    """PyYAML's C loader if there is one; otherwise the built-in reader, which
    is about 8 times faster than PyYAML in pure Python on clips (and gives
    the same result); pure PyYAML only for what the built-in reader rejects."""
    try:
        import yaml
        if hasattr(yaml, "CSafeLoader"):
            return yaml.load(text, Loader=yaml.CSafeLoader)
    except ImportError:
        yaml = None
    from .miniyaml import loads_nested
    try:
        return loads_nested(text)
    except Exception:
        if yaml is None:
            raise
        return yaml.safe_load(text)


# ---------------------------------------------------------------------------
# From a sampled animation (bvh.Motion) to an editable keyframe clip
# ---------------------------------------------------------------------------
def _qangle(a, b):
    """Angle (degrees) between rotations given as quaternions (..., 4)."""
    d = np.abs((np.asarray(a) * np.asarray(b)).sum(axis=-1))
    return np.degrees(2 * np.arccos(np.clip(d, -1.0, 1.0)))


def _reduce(times, values, err_fn, interp_fn, tol):
    """Greedy reduction: keys at the ends and, while some frame deviates more
    than tol from the interpolation between keys, the worst one is added.
    Returns the key indices."""
    keys = [0, len(times) - 1]
    while True:
        worst, at = tol, None
        for a, b in zip(keys[:-1], keys[1:]):
            if b - a < 2:
                continue
            idx = np.arange(a + 1, b)
            h = (times[idx] - times[a]) / (times[b] - times[a])
            e = err_fn(interp_fn(values[a], values[b], h), values[idx])
            k = int(np.argmax(e))
            if e[k] > worst:
                worst, at = e[k], int(idx[k])
        if at is None:
            return keys
        keys = sorted(keys + [at])


def _cubic_eval(tk, qk, wk, t):
    """Evaluates a cubic track (keys tk, qk, tangents wk) at times t."""
    i = np.clip(np.searchsorted(tk, t, side="right") - 1, 0, len(tk) - 2)
    dt = tk[i + 1] - tk[i]
    h = (t - tk[i]) / dt
    return bezier_segment(qk[i], qk[i + 1], wk[i], wk[i + 1], dt[:, None], h)


def _reduce_cubic(times, q, tol, loop, duration=None):
    """Like _reduce, but measuring the error with the cubic interpolation
    the clip is played with: each time the worst frame of the whole track is
    added, because the tangents depend on the neighbouring keys."""
    keys = [0, len(times) - 1]
    while True:
        tk, qk = times[keys], q[keys]
        ck = _tangents(tk, qk, loop, duration)
        e = _qangle(_cubic_eval(tk, qk, ck, times), q)
        e[keys] = 0.0
        k = int(np.argmax(e))
        if e[k] <= tol or len(keys) >= len(times):
            return keys
        keys = sorted(keys + [k])


def _axis_angle_key(q):
    """Quaternion → (axis, angle in degrees) to write readable keys."""
    q = np.asarray(q, float) / np.linalg.norm(q)
    if q[0] < 0:
        q = -q
    s = np.linalg.norm(q[1:])
    if s < 1e-9:
        return [1.0, 0.0, 0.0], 0.0
    return list(q[1:] / s), float(np.degrees(2 * np.arctan2(s, q[0])))


def motion_to_clip(motion, tol_deg=0.5, root_tol=0.003, loop=None, skeleton=None, name=None, keys="axis_angle",
                   interpolation="cubic"):
    """Converts a bvh.Motion (on a template skeleton) into a keyframe clip
    (dict in the author format): per joint, the fewest keys such that no
    frame deviates more than tol_deg degrees, measured with the playback
    interpolation; the root, with an error below root_tol heights.
    skeleton: reference template of the clip (rotations relative to its rest).
    keys: "axis_angle" (axis and angle in degrees, to edit by hand) or "quat".
    interpolation: "cubic" (fewer keys for smooth motion) or "linear"
    (slerp)."""
    key_format = keys
    names = list(motion.names)
    F, dt = motion.frames, motion.frame_time
    times = np.arange(F) * dt
    Q = matrix_to_quat(motion.rotations)                        # (F, s, 4)
    height = float(np.ptp(np.asarray(motion.rest)[:, 1])) or 1.0
    joints = {}
    for j, n in enumerate(names):
        q = Q[:, j].copy()
        for f in range(1, F):                                    # hemisferio continuo
            if q[f] @ q[f - 1] < 0:
                q[f] = -q[f]
        if np.all(_qangle(q, q[0]) < tol_deg * 0.5):
            if _qangle(q[0], [1, 0, 0, 0]) < tol_deg * 0.5:
                continue                                          # joint still at rest
            keys = [0]
        else:
            keys = (_reduce_cubic(times, q, tol_deg, bool(loop), F * dt) if interpolation == "cubic"
                    else _reduce(times, q, _qangle, lambda a, b, h: slerp(a, b, h), tol_deg))
        if key_format == "quat":
            joints[n] = [{"t": round(float(times[k]), 4), "quat": [round(float(x), 5) for x in q[k]]} for k in keys]
        else:
            out_keys = []
            for k in keys:
                ax, ang = _axis_angle_key(q[k])
                out_keys.append({"t": round(float(times[k]), 4), "axis": [round(float(x), 4) for x in ax],
                                 "angle": round(ang, 2)})
            joints[n] = out_keys
    rt = np.asarray(motion.root_translation) / height
    duration = float(F * dt if loop else (F - 1) * dt)
    if interpolation == "cubic":
        # As with rotations: keys chosen by measuring with the curve the root
        # will be played with (Catmull-Rom, with the advance accumulated in loops).
        root_keys = [0, F - 1]
        while True:
            c = Clip(duration, {}, times[root_keys], rt[root_keys], bool(loop), "cubic")
            e = np.linalg.norm(np.array([c.root_position(tt) for tt in times]) - rt, axis=1)
            e[root_keys] = 0.0
            k = int(np.argmax(e))
            if e[k] <= root_tol or len(root_keys) >= F:
                break
            root_keys = sorted(root_keys + [k])
    else:
        root_keys = _reduce(times, rt, lambda a, b: np.linalg.norm(a - b, axis=-1),
                            lambda a, b, h: (1 - h)[:, None] * a + h[:, None] * b, root_tol)
    root = [{"t": round(float(times[k]), 4), "position": [round(float(x), 5) for x in rt[k]]} for k in root_keys]
    out = {}
    if name:
        out["name"] = name
    if skeleton:
        out["skeleton"] = skeleton
    out.update({"duration": round(duration, 4), "loop": bool(loop),
                "interpolation": interpolation, "root_units": "height", "joints": joints, "root": root})
    return out


def save_clip(path, clip):
    """Writes a clip (dict) as readable YAML, without needing PyYAML."""
    lines = []
    for k in ("name", "skeleton", "duration", "loop", "interpolation", "root_units"):
        if k in clip:
            v = clip[k]
            v = str(v).lower() if isinstance(v, bool) else v
            lines.append(f"{k}: {v}")
    lines.append("joints:")
    for n, keys in clip["joints"].items():
        lines.append(f"  {n}:")
        for kk in keys:
            body = ", ".join(f"{a}: {b}" if not isinstance(b, list) else f"{a}: [{', '.join(str(x) for x in b)}]"
                             for a, b in kk.items())
            lines.append(f"    - {{{body}}}")
    lines.append("root:")
    for kk in clip["root"]:
        lines.append(f"  - {{t: {kk['t']}, position: [{', '.join(str(x) for x in kk['position'])}]}}")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def clip_motion_for_rig(clip, rig_joints, rig_parents, rig_names, fps=30, frames=None):
    """Motion of the clip for a specific rig. If the clip names its reference
    skeleton ("skeleton" key: a template), it is sampled on that template and
    transferred to the rig in "pose" mode: this way it also works for rigs
    with another rest pose (e.g. a humanoid clip, arms at 45°, on a
    humanoid_t rig, in T). Without a reference skeleton, it is applied as is
    by names (the rig must have the rest pose the author assumed)."""
    ref = getattr(clip, "skeleton", None)
    if not ref:
        return clip.sample(rig_names, rig_parents, rig_joints, fps=fps, frames=frames)
    from .skeleton import find_template, load_template
    from .retarget import retarget
    sk = load_template(find_template(ref))
    src = clip.sample(sk.names, sk.parents, sk.positions, fps=fps, frames=frames)
    return retarget(src, rig_joints, rig_parents, list(rig_names), mode="pose")
