"""A looping autorig clip for the humanoid template, in place and with root motion, from
a capture of someone running (a BVH, as those of the CMU database).

    python3 clip_from_capture.py capture.bvh OUT [--cycle MIN MAX] [--keep-tpose] [--template humanoid]

  1. Without its first frame if it is a T pose (CMU's conversions have one), with the
     root relative (in these BVHs the hips at rest are at height 0), and turned to go
     towards +z (some recordings go towards -z or x).
  2. On the humanoid template (autorig.retarget).
  3. The cycle (two steps) whose first and last frames are most alike, away from the
     ends of the recording (starting and stopping).
  4. What is left between its end and its start shared out over the cycle, so that the
     loop doesn't jump.
  5. In place: without the mean advance. With root motion: straight on at a steady
     speed, measured on the template by the foot on the ground (the capture's own,
     scaled by height, fits other legs and the foot would slide).
Writes OUT.yaml and OUT_root_motion.yaml. autorig is looked for in ../.. (tools/autorig)
or in AUTORIG.
"""
import argparse
import os
import sys

import numpy as np

A = os.environ.get("AUTORIG", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, A)

from autorig.bvh import Motion, load_bvh                                   # noqa: E402
from autorig.keyframes import motion_to_clip, save_clip, slerp            # noqa: E402
from autorig.retarget import retarget                                     # noqa: E402
from autorig.rotations import matrix_to_quat, quat_to_matrix              # noqa: E402
from autorig.skeleton import find_template, load_template                 # noqa: E402


def prepare(m, drop_tpose):
    """Without the first T pose, and the root relative to its place at rest, which becomes
    the height at which the feet touch the ground."""
    rot, rt = m.rotations, np.asarray(m.root_translation, float)
    if drop_tpose:
        rot, rt = rot[1:], rt[1:]
    ground = m.rest[:, 1].min()
    rest = m.rest - [0, ground, 0]                        # the feet at rest at y = 0
    rt = rt + [0, ground, 0]                              # the same place in the world
    # turned about y to go towards +z
    root = int(np.flatnonzero(np.asarray(m.parents) < 0)[0])
    d = rt[-1] - rt[0]
    yaw = np.arctan2(d[0], d[2])                          # from +z
    if abs(yaw) > np.radians(10):
        c, s = np.cos(-yaw), np.sin(-yaw)
        Ry = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
        rot = rot.copy()
        rot[:, root] = Ry @ rot[:, root]
        p = rest[root] + rt
        rt = p @ Ry.T - rest[root]
        print(f"  turned {np.degrees(yaw):.0f} degrees to go towards +z")
    return Motion(m.names, m.parents, rest, rot, rt, m.frame_time)


def find_cycle(mot, margin=0.12, min_s=0.45, max_s=1.0):
    """(start, length, error) in frames of the cycle that closes best."""
    P = mot.positions()
    rel = P - P[:, :1] * [1, 0, 1]                        # without the advance over the ground
    F, dt = mot.frames, mot.frame_time
    lo = int(margin * F)
    best = (np.inf, 0, 0)
    for L in range(int(min_s / dt), int(max_s / dt) + 1):
        for s in range(lo, F - lo - L):
            e = np.abs(rel[s] - rel[s + L]).max()
            if e < best[0]:
                best = (e, s, L)
    return best[1], best[2], best[0]


def close_loop(R, rt, s, L):
    """Rotations and root of frames s..s+L-1, with the difference between frame s+L and
    frame s shared out evenly (the last runs into the first with no jump)."""
    q = matrix_to_quat(R[s:s + L + 1].reshape(-1, 3, 3)).reshape(L + 1, -1, 4)
    q0, q1 = q[0], q[-1]
    # for each joint, c = q0 q1^-1: what it lacks to come back to the start
    c = _mul(q0, _conj(q1))
    c = np.where(c[:, :1] < 0, -c, c)
    ident = np.zeros_like(c); ident[:, 0] = 1
    out = np.empty_like(q[:L])
    for i in range(L):
        ci = slerp(ident, c, np.full(len(c), i / L))
        out[i] = _mul(ci, q[i])
    R2 = quat_to_matrix(out.reshape(-1, 4)).reshape(L, -1, 3, 3)
    r = rt[s:s + L + 1].copy()
    return R2, r


def _mul(a, b):
    w1, x1, y1, z1 = np.moveaxis(a, -1, 0)
    w2, x2, y2, z2 = np.moveaxis(b, -1, 0)
    return np.stack([w1*w2-x1*x2-y1*y2-z1*z2, w1*x2+x1*w2+y1*z2-z1*y2,
                     w1*y2-x1*z2+y1*w2+z1*x2, w1*z2+x1*y2-y1*x2+z1*w2], -1)


def _conj(a):
    return a * [1, -1, -1, -1]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("capture")
    ap.add_argument("out")
    ap.add_argument("--keep-tpose", action="store_true", help="keep the first frame")
    ap.add_argument("--template", default="humanoid")
    ap.add_argument("--cycle", type=float, nargs=2, default=(0.45, 1.0), metavar=("MIN", "MAX"),
                    help="shortest and longest cycle in seconds (running: 0.45 1.0; walking: 0.8 1.6)")
    a = ap.parse_args(argv)

    src = prepare(load_bvh(a.capture), not a.keep_tpose)
    sk = load_template(find_template(a.template))
    J, par, names = np.asarray(sk.positions, float), np.asarray(sk.parents), list(sk.names)
    mot = retarget(src, J, par, names)                    # on the template
    s, L, err = find_cycle(mot, min_s=a.cycle[0], max_s=a.cycle[1])
    dt = mot.frame_time
    R, r = close_loop(mot.rotations, np.asarray(mot.root_translation, float), s, L)
    h = np.ptp(J[:, 1])
    advance = r[-1] - r[0]                                # in a cycle
    t = np.arange(L) / L
    # in place: without the straight trend (advance, drift sideways and in height)
    inplace = r[:L] - r[0] - np.outer(t, advance)
    inplace[:, 1] += r[0, 1]                              # the hips at their height
    # root motion: the same sway and straight on (along z) at a steady speed
    v_capture = float(np.linalg.norm(advance[[0, 2]]))
    # measured on the template: how fast the foot on the ground goes back, in place
    P = Motion(names, par, J, R, inplace, dt).positions()
    pts = [names.index(n) for n in ("lankle", "lfoot", "rankle", "rfoot")]
    ground, vel = P[:, pts, 1].min(), []
    for f in range(L):
        k = pts[int(np.argmin(P[f, pts, 1]))]
        vz = -(P[(f + 1) % L, k, 2] - P[f, k, 2]) / dt
        if P[f, k, 1] - ground < 0.015 * h and vz > 0:
            vel.append(vz)
    v = float(np.median(vel)) * L * dt if vel else v_capture   # advance in a cycle
    rm = inplace.copy(); rm[:, 2] += v * t
    T = L * dt
    print(f"  the foot on the ground: {v / T / h * 1.8:.2f} m/s (the capture, scaled: "
          f"{v_capture / T / h * 1.8:.2f})")
    print(f"{os.path.basename(a.capture)}: cycle {s}..{s + L} ({T:.3f} s, {120 / T:.0f} steps a minute), "
          f"closing {100 * err / h:.1f} % of the height, {v / T / h * 1.8:.2f} m/s for 1.8 m")
    name = os.path.basename(a.out)
    for root, nm in ((inplace, name), (rm, name + "_root_motion")):
        m = Motion(names, par, J, R, root, dt)
        clip = motion_to_clip(m, tol_deg=0.5, loop=True, skeleton=a.template, name=nm)
        save_clip(os.path.join(os.path.dirname(a.out) or ".", nm + ".yaml"), clip)
    return 0


if __name__ == "__main__":
    sys.exit(main())
