# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Tail tips reach the end of the tail (own design, outside the original method).

Nothing in the method pulls the end of a tail to the tip of the mesh: the
penalties only ask the chain for the template's length, so a long tail can
end two thirds of the way. After the discrete search, the end joint of each
tail is moved along the sphere graph to the farthest vertex "beyond" it, and
the tail's intermediate joints are spread again along the graph path with the
template's proportions, which follows the tail's curves.

"Beyond" means farther from the tail's base, with a path through the current
end at most a few sphere radii longer than the shortest one (a thick tail has
parallel routes in the graph). A leg is not beyond the tail's end, since the
shortest path from the hips to it does not go through the tail; as extra
safeguards, the extension keeps a direction close to the chain's and does not
go through spheres much wider than the one at the current end (bushy tails do
widen a little).

When the tail chain went somewhere else (e.g. up a stegosaurus' back plate),
the real tail is not beyond its end and nothing is moved; tail_gaps then
reports the gap and the pipeline warns about it.
"""
import numpy as np


def tail_tip_joints(skeleton, reduced):
    """Reduced indices of the leaf joints to extend: leaves whose name
    contains "tail" (as in every template with a tail)."""
    out = []
    for k, j in enumerate(reduced.joints):
        if reduced.degree[k] == 1 and k != 0 and "tail" in skeleton.names[j]:
            out.append(k)
    return out


def extend_tips(prob, disc, skeleton, emb, max_widen=2.5, max_turn_deg=75.0, slack_radii=4.0):
    """New embedding (vertex per reduced joint) with the tail ends moved to
    the end of their tails in the graph. Returns (emb, notes)."""
    r = prob.r
    C, R, D = disc.centers, disc.radii, disc.dist
    emb = np.array(emb).copy()
    notes = []
    cos_max = np.cos(np.radians(max_turn_deg))
    for k in tail_tip_joints(skeleton, r):
        x, y = emb[k], emb[r.parents[k]]
        path = disc.path(y, x)
        prev = C[path[-2]] if len(path) > 1 else C[y]
        d_in = C[x] - prev
        if np.linalg.norm(d_in) < 1e-9:
            d_in = C[x] - C[y]
        if np.linalg.norm(d_in) < 1e-9:
            continue
        d_in = d_in / np.linalg.norm(d_in)
        # "Beyond" x: farther from the base, and going through x costs at most
        # a few sphere radii more than the shortest path (a thick tail has
        # parallel routes, so the shortest path rarely goes exactly through x).
        slack = slack_radii * R[x]
        beyond = (np.isfinite(D[x]) & (D[x] > 0) & (D[y] > D[y, x])
                  & (D[y, x] + D[x] <= D[y] + slack))
        best = None
        for u in np.flatnonzero(beyond)[np.argsort(-D[y][beyond])]:
            step = C[u] - C[x]
            if step @ d_in < cos_max * np.linalg.norm(step):
                continue
            if np.max(R[disc.path(x, u)]) > max_widen * R[x]:
                continue
            best = u
            break
        if best is not None and D[x, best] > 0:
            emb[k] = best
            name = skeleton.names[r.joints[k]]
            notes.append(f"{name}: extended {D[x, best] / 0.9 * 100:.1f} % of the model's size to the end of the tail")
    return emb, notes


TAIL_GAP_WARNING = 7.0      # % of the model's size; well-placed tails measured 1.6-5.1 %


def tail_gaps(names, parents, bones, joints, weights, vertices):
    """{tail end joint: gap}: distance (% of the model's size) from each
    tail's end joint to the farthest vertex dominated by the tail's last bone,
    measured from the joint's parent. If the chain stops short, the rest of
    the tail still belongs to that bone, so a large gap reveals it."""
    v = np.asarray(vertices, float)
    size = float(np.ptp(v, axis=0).max())
    dom = np.asarray(weights).argmax(axis=1)
    has_child = {int(p) for p in parents if p >= 0}
    out = {}
    for j, name in enumerate(names):
        if "tail" not in name or j in has_child:
            continue
        b = list(bones).index(j)
        region = v[dom == b]
        if len(region) == 0:
            continue
        p = joints[parents[j]]
        tip = region[np.argmax(np.linalg.norm(region - p, axis=1))]
        out[name] = float(np.linalg.norm(tip - joints[j]) / size * 100)
    return out


TAIL_LIMB_WARNING = 3.0     # % of the model's size


def _segment_distance(a, b, c, d):
    """Shortest distance between the segments ab and cd (sampled, exact enough here)."""
    t = np.linspace(0.0, 1.0, 21)
    p = a + t[:, None] * (b - a)
    q = c + t[:, None] * (d - c)
    return float(np.min(np.linalg.norm(p[:, None] - q[None], axis=2)))


def tail_in_limbs(names, parents, foot, joints):
    """{tail joint: (leg joint, distance)}: tail bones that run along the lower
    part of a leg (distance in % of the model's size, below
    TAIL_LIMB_WARNING). Own design. Seen on a German shepherd with the hanging
    tail template: the tail chain went down a hind leg, so its end was at the
    end of "its" region (the leg) and tail_gaps did not notice. A real tail
    hangs between the legs, at least a leg's half-width away from them.

    Lower part of a leg: the bones of each foot chain except the two nearest
    the body (the attachment to the hips or shoulders and the thigh or upper
    arm), which a tail's base may legitimately pass close to."""
    q = np.asarray(joints, float)
    size = float(np.ptp(q, axis=0).max())
    parents = np.asarray(parents)
    limb = []                                     # (parent, child) bones of the lower legs
    for f in np.flatnonzero(np.asarray(foot)):
        chain = [int(f)]
        while parents[chain[-1]] >= 0:
            chain.append(int(parents[chain[-1]]))
        # chain: foot, ..., knee, thigh, hips, ..., root. The first joint with
        # several children (hips, shoulders) is where the leg hangs from.
        attach = next((i for i, j in enumerate(chain) if int(np.sum(parents == j)) > 1), len(chain) - 1)
        lower = chain[:max(attach - 2, 1)]        # their bones: from the knee / elbow down
        limb += [(int(parents[j]), j) for j in lower]
    out = {}
    for j, name in enumerate(names):
        if "tail" not in name or parents[j] < 0 or "tail" not in names[parents[j]]:
            continue                               # tail bones after the first one
        best = None
        for a, c in limb:
            d = _segment_distance(q[parents[j]], q[j], q[a], q[c]) / size * 100
            if best is None or d < best[1]:
                best = (names[c], d)
        if best is not None and best[1] < TAIL_LIMB_WARNING:
            out[name] = (best[0], best[1])
    return out
