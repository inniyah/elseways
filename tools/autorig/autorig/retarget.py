# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Animation transfer between different skeletons.

Idea inspired by J. E. Ramírez Flores' thesis, "Improving automatic rigging
for 3D humanoid characters" (UPC, 2016, CC BY 3.0 ES), ch. 5: split the
skeletons into segments between joints of degree other than 2, match the
segments and distribute the joints by normalized length, with an initial
correction of the rest pose.

Own implementation:
1. Matching of reduced joints (the target's joints of degree ≠ 2) with
   source joints by normalized rest position (each axis normalized by its
   extent, lateral axis centred on the root), respecting the side (sign of X)
   and the class (branch, chain or leaf). It does not depend on names.
2. Each target bone takes the source bone at the same length fraction along
   the equivalent segment (segments can have different numbers of bones).
   The last bone of a limb ignores source parts the target lacks: a hand
   without fingers rotates with the source's wrist, not with a finger joint.
3. Each target joint rotates, in world coordinates, like its corresponding
   source bone: W_target(t) = W_source(t) · A, with A the rest alignment
   (corrects, e.g., T-pose versus A-pose). Trunk branches (hips, chest) keep
   A = identity; along each limb A is carried from bone to bone (the minimal
   rotation that fixes each bone's direction, applied on top of its parent's
   A), so the whole limb shares one twist (twist="chain", since v41.1;
   twist="bone" is the earlier per-bone minimal rotation).
4. The root moves like its equivalent source joint, scaled by the ratio of
   heights.
Both skeletons must have +Y up and face +Z.
"""
from dataclasses import dataclass, field

import numpy as np

from .bvh import Motion
from .frames import primary_children
from .rotations import align


def _normalized(rest, parents=None):
    """Each axis normalized by its own extent (height by height, width by
    width, length by length), centred in X and Z and with the floor at 0. It
    does not depend on the pose (T-pose versus A-pose) or on the overall
    shape (a flat crocodile). Also returns the height, to scale
    displacements."""
    lo, hi = rest.min(axis=0), rest.max(axis=0)
    ext = hi - lo
    ext = np.maximum(ext, 1e-3 * max(ext.max(), 1e-12))
    c = (lo + hi) / 2
    if parents is not None:
        # The lateral axis is centred on the root, which is on the body's mid
        # plane: the box centre shifts if the skeleton is not fully
        # symmetric (e.g. an elbow moved by snap: bend).
        c[0] = rest[int(np.flatnonzero(np.asarray(parents) < 0)[0]), 0]
    out = (rest - [c[0], lo[1], c[2]]) / ext
    return out, max(hi[1] - lo[1], 1e-12)


def _sides(P, idx, tol=0.12):
    """Side of each point: ±1 if it has a mirror image (x → -x) among the
    others, 0 if central. More robust than a fixed threshold in X."""
    out = {}
    for i in idx:
        m = P[i] * [-1, 1, 1]
        others = [k for k in idx if k != i]
        d = min((np.linalg.norm(P[k] - m) for k in others), default=np.inf)
        out[i] = int(np.sign(P[i, 0])) if d < tol and abs(P[i, 0]) > 1e-3 else 0
    return out


def _degree(parents):
    deg = np.zeros(len(parents), dtype=int)
    for j, p in enumerate(parents):
        if p >= 0:
            deg[j] += 1
            deg[p] += 1
    return deg


def _klass(deg):
    return np.where(deg >= 3, 2, np.where(deg == 1, 0, 1))      # 2 rama, 1 cadena, 0 hoja


def _path(parents, a, b):
    """Path in the (undirected) tree from a to b."""
    def up(x):
        out = [x]
        while parents[out[-1]] >= 0:
            out.append(int(parents[out[-1]]))
        return out
    ua, ub = up(a), up(b)
    sb = set(ub)
    lca = next(x for x in ua if x in sb)
    return ua[:ua.index(lca) + 1] + ub[:ub.index(lca)][::-1]


def best_rotation(a_list, b_list):
    """Rotation R that best takes the directions a_i to the b_i (Kabsch).
    With a single direction, or all parallel, the minimal rotation."""
    a = np.array([v / max(np.linalg.norm(v), 1e-12) for v in a_list])
    b = np.array([v / max(np.linalg.norm(v), 1e-12) for v in b_list])
    if len(a) == 1 or np.linalg.matrix_rank(a, tol=1e-3) < 2:
        # Direcciones paralelas u opuestas (p. ej., dos muslos): basta alinear
        # one; the rotation about that axis is free and the minimal one is taken.
        return align(a[0], b[0])
    H = a.T @ b
    U, _, Vt = np.linalg.svd(H)
    d = np.sign(np.linalg.det(Vt.T @ U.T))
    return Vt.T @ np.diag([1.0, 1.0, d]) @ U.T


@dataclass
class Mapping:
    joints: dict                       # reduced target joint -> source
    bone_source: dict                  # target joint u -> (x, y, moving) of the source
    align: dict                        # u -> matriz A
    root_source: int
    scale: float
    notes: list = field(default_factory=list)
    branches: dict = field(default_factory=dict)  # u -> [((a, b, w) source point, child)]: fitted per frame


def match_skeletons(src_rest, src_parents, tgt_rest, tgt_parents, side_tol=0.1, class_penalty=0.15, twist="chain"):
    """Matches the joints of two skeletons and computes the rest alignments.
    twist="chain" (default since v41.1): trunk branches keep the identity, the
    last bone of a limb ignores source parts the target lacks (fingers), and
    the alignment is carried down each limb (consistent twist). twist="bone":
    the method up to v41 (minimal rotation per bone, Kabsch at branches)."""
    src_parents, tgt_parents = np.asarray(src_parents), np.asarray(tgt_parents)
    S, hs = _normalized(np.asarray(src_rest, float), src_parents)
    T, ht = _normalized(np.asarray(tgt_rest, float), tgt_parents)
    sdeg, tdeg = _degree(src_parents), _degree(tgt_parents)
    troot = int(np.flatnonzero(tgt_parents < 0)[0])
    reduced = [j for j in range(len(T)) if tdeg[j] != 2 or j == troot]

    def side(x):
        # Trunk branches (hips, chest) versus lateral ones (hands
        # with fingers): trunk ones can be somewhat off the mid plane
        # (the embedding puts them on graph vertices); lateral ones are
        # far away (≈ 0.4 of the normalized width).
        return np.where(np.abs(x) > side_tol, np.sign(x), 0)

    # 1) Branches (and root) of the target: by normalized position, with
    #    branches of the source. They are on the trunk and do not depend on the pose.
    branch_t = [j for j in reduced if tdeg[j] >= 3 or j == troot]
    cand_s = np.flatnonzero(sdeg >= 3)
    if len(cand_s) < len(branch_t):
        cand_s = np.arange(len(S))
    cost = np.linalg.norm(T[branch_t][:, None, :] - S[cand_s][None], axis=2)
    cost[side(T[branch_t, 0])[:, None] != side(S[cand_s, 0])[None]] += 1.0
    joints, used = {}, set()
    for flat in np.argsort(cost, axis=None):
        i, k = np.unravel_index(flat, cost.shape)
        if branch_t[i] in joints or cand_s[k] in used:
            continue
        joints[branch_t[i]] = int(cand_s[k])
        used.add(int(cand_s[k]))

    # 2) Ends of the target: with source ends hanging from the
    #    equivalent branch without crossing another matched branch; same
    #    side and most similar outgoing direction (pose independent).
    matched_src = set(joints.values())
    sroot = int(np.flatnonzero(src_parents < 0)[0])
    leaves_s = [k for k in range(len(S)) if sdeg[k] == 1 and k != sroot]
    leaves_t = [j for j in reduced if j not in joints]
    side_t, side_s = _sides(T, leaves_t), _sides(S, leaves_s)
    options = []
    for j in reduced:
        if j in joints:
            continue
        b = int(tgt_parents[j])
        while b not in joints:
            b = int(tgt_parents[b])
        dt = T[j] - T[b]
        dt /= max(np.linalg.norm(dt), 1e-12)
        st = side_t[j]
        for k in leaves_s:
            path = _path(src_parents, joints[b], k)
            if any(x in matched_src for x in path[1:]):
                continue
            ds = S[k] - S[joints[b]]
            reach = float(np.linalg.norm(ds))
            ds /= max(reach, 1e-12)
            ss = side_s[k]
            c = -float(np.dot(dt, ds)) + (3.0 if st != ss else 0.0)
            options.append((c, j, k))
    for c, j, k in sorted(options):
        if j in joints or k in used:
            continue
        joints[j] = k
        used.add(k)
    # The direction picks the limb; if the source chain branches in it
    # (a hand with fingers), the continuation is the longest branch (the
    # middle finger, not the thumb), whatever the rest pose.
    src_xyz = np.asarray(src_rest, float)              # real lengths, not normalized per axis
    seg_len = np.array([np.linalg.norm(src_xyz[k] - src_xyz[src_parents[k]]) if src_parents[k] >= 0 else 0.0
                        for k in range(len(S))])
    for j in [j for j in reduced if j in joints and tdeg[j] == 1]:
        b = int(tgt_parents[j])
        while b not in joints:
            b = int(tgt_parents[b])
        path = _path(src_parents, joints[b], joints[j])
        forks = [x for x in path[1:-1] if sdeg[x] >= 3]
        if not forks:
            continue
        f = forks[-1]

        def depth(k, f=f):
            d, x = 0.0, k
            while x != f:
                d += seg_len[x]
                x = src_parents[x]
            return d
        def below(k, f=f):
            x = k
            while x >= 0:
                if x == f:
                    return True
                x = src_parents[x]
            return False
        under = [k for k in leaves_s if below(k) and (k == joints[j] or k not in used)]
        best = max(under, key=depth)
        if best != joints[j]:
            used.discard(joints[j])
            joints[j] = best
            used.add(best)
    # Segments of the target and their equivalent in the source.
    tpar_red = {}
    for j in reduced:
        p = tgt_parents[j]
        while p >= 0 and p not in joints:
            p = tgt_parents[p]
        tpar_red[j] = p
    bone_options = {}                       # u -> [(x, y, moving, fraction of the segment)]
    src_equiv = {j: joints[j] for j in reduced}
    src_point = {j: (joints[j], joints[j], 0.0) for j in reduced}   # (joint a, joint b, weight of b)
    for b in reduced:
        a = tpar_red[b]
        if a < 0:
            continue
        chain = [b]
        while chain[-1] != a:
            chain.append(int(tgt_parents[chain[-1]]))
        chain = chain[::-1]                                     # from a to b
        tl = np.linalg.norm(np.diff(tgt_rest[chain], axis=0), axis=1)
        tcum = np.concatenate([[0], np.cumsum(tl)]) / max(tl.sum(), 1e-12)
        sp = _path(src_parents, joints[a], joints[b])
        sl = np.linalg.norm(np.diff(src_rest[sp], axis=0), axis=1)
        scum = np.concatenate([[0], np.cumsum(sl)]) / max(sl.sum(), 1e-12)
        for i in range(len(chain) - 1):
            u = chain[i]
            fm = (tcum[i] + tcum[i + 1]) / 2
            k = min(int(np.searchsorted(scum, fm, side="right")) - 1, len(sp) - 2)
            x, y = sp[k], sp[k + 1]
            mover = x if src_parents[y] == x else y
            bone_options.setdefault(u, []).append((x, y, mover, chain[i + 1]))
            if 0 < i:
                src_equiv.setdefault(u, sp[int(np.argmin(np.abs(scum - tcum[i])))])
                # The exact point at the same length fraction (between two source joints).
                kk = min(int(np.searchsorted(scum, tcum[i], side="right")) - 1, len(sp) - 2)
                w = (tcum[i] - scum[kk]) / max(scum[kk + 1] - scum[kk], 1e-12)
                src_point.setdefault(u, (sp[kk], sp[kk + 1], float(np.clip(w, 0, 1))))

    # One option per joint: the one that rotates with its source equivalent
    # (or as close as possible in the tree); on a tie, towards the main child.
    prim = primary_children(tgt_parents)
    bone_source, A = {}, {}
    chosen = {}                                                 # u -> (x, y, mover, child) chosen
    for u, opts in bone_options.items():
        eq = src_equiv.get(u, opts[0][2])

        def score(o):
            return (len(_path(src_parents, o[2], eq)), 0 if o[3] == prim[u] else 1)

        x, y, mover, child = min(opts, key=score)
        if twist == "chain" and tdeg[child] == 1 and child in joints:
            # Last bone of a limb (hand, foot, head): if the source branches
            # before its end (a hand with fingers), the part the target does
            # not have (the fingers) must not drive it: it rotates like the
            # last fork (the wrist), aligned with the fork → end direction.
            # By length fraction it could fall on a finger joint, and curled
            # fingers bent the whole hand.
            sp = _path(src_parents, joints[tpar_red[child]], joints[child])
            forks = [k for k in sp[1:-1] if sdeg[k] >= 3]
            if forks and mover in sp and sp.index(mover) > sp.index(forks[-1]):
                x, y, mover = forks[-1], joints[child], forks[-1]
        chosen[u] = (x, y, mover, child)
        dt = [tgt_rest[o[3]] - tgt_rest[u] for o in opts]
        if twist == "chain":
            bone_source[u] = (x, y, joints[u] if u in joints else mover)
            continue
        if u in joints:
            # Reduced joint: rotates like its explicit source partner.
            # Alignment with the first bone of each segment leaving it.
            mover = joints[u]
            ds = []
            for o in opts:
                end = o[3]
                while end not in joints:
                    end = next(c for c in np.flatnonzero(tgt_parents == end))
                sp = _path(src_parents, joints[u], joints[end])
                ds.append(src_rest[sp[1]] - src_rest[sp[0]])
        else:
            ds = [src_rest[o[1]] - src_rest[o[0]] for o in opts]
        bone_source[u] = (x, y, mover)
        # Rest alignment with all child bones at once (Kabsch):
        # with a single child, the minimal rotation.
        A[u] = best_rotation(dt, ds)
    branches = {}
    if twist == "chain":
        A = _chain_alignment(chosen, src_rest, tgt_rest, tgt_parents, tdeg, troot)
        # Trunk branches with three or more segments (the chest: spine, neck and both
        # shoulders) are fitted every frame to where the source's equivalents of their
        # children are (see _fit_branch). With two (the hips: both thighs) the fit is
        # ill-conditioned and they keep rotating like their source joint.
        for u in bone_options:
            if tdeg[u] >= 3 or u == troot:
                kids = [int(c) for c in np.flatnonzero(tgt_parents == u) if int(c) in src_point]
                if len(kids) >= 3:
                    branches[u] = [(src_point[c], c) for c in kids]
    return Mapping(joints, bone_source, A, joints[troot], ht / hs, branches=branches)


def _chain_alignment(chosen, src_rest, tgt_rest, tgt_parents, tdeg, troot):
    """Rest alignments A (target bone → source bone) consistent along each
    limb.

    - Branches of the trunk and the root (hips, chest), and the spine between them:
      A = identity (they turn like their source relative to the rest pose). Both
      skeletons face +Z with +Y up, so the pelvis rotates like the pelvis.
      Aligning their child bones (Kabsch) was ill-conditioned: the two
      thighs are almost opposite and the vertical / forward part of their
      directions is tiny, which gave the hips 65° of constant tilt.
    - Every other bone starts from its parent bone's alignment and adds the
      minimal rotation that makes its rest direction match the source's:
      A_u = align(A_parent · d_target, d_source) · A_parent. The twist about
      each bone is thus carried down the limb (parallel transport) instead
      of being chosen bone by bone, which twisted the forearm against the
      upper arm (and the hand against the forearm) when the rest poses
      differ (T-pose versus arms down).
    """
    src_rest, tgt_rest = np.asarray(src_rest, float), np.asarray(tgt_rest, float)
    order, k = [troot], 0
    while k < len(order):                                       # parents before children
        order += [int(c) for c in np.flatnonzero(tgt_parents == order[k])]
        k += 1
    A = {}
    for u in order:
        if u not in chosen:
            continue
        if tdeg[u] >= 3 or u == troot:
            A[u] = np.eye(3)
            continue
        x, y, _, child = chosen[u]
        P = A.get(int(tgt_parents[u]), np.eye(3))
        end = child                                             # reduced joint ending this chain
        while tdeg[end] == 2 and end != troot:
            end = int(np.flatnonzero(tgt_parents == end)[0])
        if tdeg[end] >= 3 or end == troot:
            # Spine between two trunk branches (lower back): it rotates like its source
            # relative to the rest pose, like the branches. Aligning its rest direction
            # copied the source's spine curve instead (CMU's lower back curves backwards,
            # the template's forwards) and tilted the whole trunk ~10° back.
            A[u] = P
            continue
        dt, ds = tgt_rest[child] - tgt_rest[u], src_rest[y] - src_rest[x]
        if np.linalg.norm(dt) < 1e-12 or np.linalg.norm(ds) < 1e-12:
            A[u] = P
        else:
            A[u] = align(P @ dt, ds) @ P
    return A


def _branch_axes(tgt_rest, u, kids):
    """Pairs of children (i, j) whose vectors locate a branch: the longest vertical one
    (lower back to base of the neck) and the longest lateral one (shoulder to shoulder),
    with the same weight. Using every pair let the shoulders, in five pairs out of six,
    outweigh the spine."""
    pairs = [(i, j) for i in range(len(kids)) for j in range(i + 1, len(kids))]
    v = {pq: tgt_rest[kids[pq[0]]] - tgt_rest[kids[pq[1]]] for pq in pairs}
    up = max(pairs, key=lambda pq: abs(v[pq][1]) - abs(v[pq][0]))
    side = max(pairs, key=lambda pq: abs(v[pq][0]) - abs(v[pq][1]))
    return [up, side] if up != side else pairs


def _fit_branch(P, src_rest, tgt_rest, u, kids):
    """World rotation, per frame, of a trunk branch with several children (the chest).

    The chest is located by its children (lower back, base of the neck, both shoulders),
    each matched to the source point at the same length fraction along the skeleton
    (interpolated between two source joints, so a short target neck is not snapped to a
    chest vertebra). K(f) is the rotation that best takes the target's vectors between
    the children (at rest) to the source's vectors between their points in frame f, and
    A0 the same with the source at rest. The source's chest has turned G = K(f) · A0ᵀ
    since its rest pose, and the target's turns the same. Copying a single source
    vertebra instead lost what the rest of the spine does (in CMU walks the upper chest
    leans back while the lower back leans forward; in Quaternius' the lean is in the top
    two vertebrae)."""
    def point(X, sp):
        a, b, w = sp
        return (1 - w) * X[..., a, :] + w * X[..., b, :]
    pairs = _branch_axes(tgt_rest, u, [k[1] for k in kids])
    dt = [tgt_rest[kids[i][1]] - tgt_rest[kids[j][1]] for i, j in pairs]
    Q0 = [point(src_rest, k[0]) for k in kids]
    A0 = best_rotation(dt, [Q0[i] - Q0[j] for i, j in pairs])
    Q = [point(P, k[0]) for k in kids]                       # (F, 3) each
    out = np.empty((len(P), 3, 3))
    for f in range(len(P)):
        out[f] = best_rotation(dt, [Q[i][f] - Q[j][f] for i, j in pairs]) @ A0.T
    return out


def retarget(motion, tgt_rest, tgt_parents, tgt_names=None, mapping=None, mode="pose", twist="chain"):
    """Transfers `motion` (bvh.Motion) to a target skeleton. Returns a
    Motion of the target (rotations in autorig's convention).

    mode="pose": the target adopts the source's pose (its bones point like
      the source's). For similar skeletons with different rest poses (e.g.
      T-pose versus A-pose).
    twist: "chain" (default) or "bone" (method up to v41); see match_skeletons.
    mode="delta": the target keeps its rest posture and only receives each
      bone's change relative to the source's rest. For different species or
      proportions (e.g. a dog animation on a crocodile).
    """
    tgt_rest = np.asarray(tgt_rest, float)
    tgt_parents = np.asarray(tgt_parents)
    m = mapping or match_skeletons(motion.rest, motion.parents, tgt_rest, tgt_parents, twist=twist)
    Ws = motion.world_rotations()
    F, s = motion.frames, len(tgt_rest)
    W = np.empty((F, s, 3, 3))
    for u, p in enumerate(tgt_parents):
        if u in m.bone_source:
            A = m.align[u]
            Wm = Ws[:, m.bone_source[u][2]]
            W[:, u] = Wm @ A if mode == "pose" else A.T @ Wm @ A
        else:
            W[:, u] = W[:, p] if p >= 0 else np.eye(3)
    if mode == "pose" and getattr(m, "branches", None):
        P = motion.positions()
        for u, segs in m.branches.items():
            W[:, u] = _fit_branch(P, motion.rest, tgt_rest, u, segs)
    R = np.empty_like(W)
    for u, p in enumerate(tgt_parents):
        R[:, u] = W[:, u] if p < 0 else np.transpose(W[:, p], (0, 2, 1)) @ W[:, u]
    P = motion.positions()
    trans = (P[:, m.root_source] - motion.rest[m.root_source]) * m.scale
    names = list(tgt_names) if tgt_names is not None else [f"j{i}" for i in range(s)]
    out = Motion(names, tgt_parents, tgt_rest, R, trans, motion.frame_time)
    out.mapping = m
    return out
