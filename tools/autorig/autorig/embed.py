# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Discrete embedding of the reduced skeleton in the graph (paper §3.3-3.5;
specification, sections "Candidate vertices", "Discrete penalty",
"Discrete search" and "Chain splitting").

Path convention (behaviour observed in the reference): each path is taken
from the shortest-path tree that ends at its destination. In b4 and in the
taken set, the path from x to y comes from the tree ending at y; in chain
splitting (b7 and final joints), the path from y to x comes from the tree
ending at x. With unique shortest paths they coincide.
"""
import heapq
import time
from dataclasses import dataclass

import numpy as np

from . import constants as C

# Annex A (pending legal review): weights γ1…γ9 and other constants.
PENALTY_WEIGHTS = np.array([0.027, 0.023, 0.007, 0.046, 0.014, 0.012, 0.072, 0.005, 0.033])
PLAY_FACTOR = 0.7
FAT_CANDIDATES = 50
EXTREMITY_RADIUS_FACTOR = 2.0
EXTREMITY_COS = 0.8
SHARED_MIN_RADIUS = 0.02
REJECT = np.inf
RULED_OUT = 2.0


def _unit(v):
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return np.divide(v, n, out=np.zeros_like(v), where=n > 0)


def ramp(x, a, A, b, B):
    """A for x ≤ a, B for x ≥ b, linear in between."""
    return np.interp(x, [a, b], [A, B])


def split_paths(pts, lens, total, fractions):
    """Splits paths (polylines) into points according to length fractions.

    pts: (n, L, 3) points from y (index 0) to x, padded at the end.
    lens: (n,) number of valid points. total: (n,) length D = d_G(y, x).
    fractions: (m,) fraction of each bone. Returns (n, m, 3): the position of
    the c-th joint of the chain (the last one is x itself).
    """
    n, L, _ = pts.shape
    if L < 2:                                                        # single-point paths (zero-length chain)
        return np.repeat(pts[:, :1, :], len(fractions), axis=1)
    seg = np.linalg.norm(np.diff(pts, axis=1), axis=2)              # (n, L-1)
    valid = np.arange(L - 1)[None, :] < (lens[:, None] - 1)
    seg = np.where(valid, seg, 0.0)
    arc = np.concatenate([np.zeros((n, 1)), np.cumsum(seg, axis=1)], axis=1)  # (n, L)
    targets = total[:, None] * np.cumsum(fractions)[None, :]        # (n, m)
    end = arc[:, 1:]                                                 # end of each segment
    ok = (end[:, None, :] > targets[:, :, None] - 1e-6) & valid[:, None, :]
    has = ok.any(axis=2)
    j = ok.argmax(axis=2)                                            # (n, m)
    rows = np.arange(n)[:, None]
    a0, a1 = arc[rows, j], arc[rows, j + 1]
    p0, p1 = pts[rows, j], pts[rows, j + 1]
    with np.errstate(invalid="ignore", divide="ignore"):
        f = np.clip((targets - a0) / (a1 - a0), 0.0, 1.0)
    f = np.nan_to_num(f)
    out = p0 + f[..., None] * (p1 - p0)
    fallback = (~has) | (lens[:, None] <= 1)
    out[fallback] = np.broadcast_to(pts[:, :1, :], out.shape)[fallback]
    return out


class EmbeddingProblem:
    def __init__(self, disc, reduced, weights=PENALTY_WEIGHTS, hints=None):
        self.d = disc
        self.r = reduced
        self.w = np.asarray(weights, dtype=float)
        self.C = disc.centers
        self.R = disc.radii
        self.D = disc.dist
        self.n = len(self.C)
        adj = disc.neighbors()
        m = max(1, max((len(a) for a in adj), default=0))
        self.nb = np.full((self.n, m), -1, dtype=np.int64)
        for i, a in enumerate(adj):
            self.nb[i, :len(a)] = a
        self.min_y = min(1.0, self.C[:, 1].min()) if self.n else 0.0
        self._paths = {}
        self._static = {}            # (k, y) -> terms that only depend on x and the parent
        self.candidates = self._candidates(hints or {})
        self.evaluations = 0

    # ------------------------------------------------------------ candidatos
    def extremity_mask(self):
        C, R, nb = self.C, self.R, self.nb
        out = np.zeros(self.n, dtype=bool)
        for v in range(self.n):
            ws = nb[v][nb[v] >= 0]
            if ws.size == 0:
                continue
            counts = R[v] <= EXTREMITY_RADIUS_FACTOR * R[ws]          # neighbours not much smaller
            out_dir = _unit(C[ws] - C[v])                              # (w, 3)
            in_dir = _unit(C[v] - C[ws])                               # (u, 3): from each u
            straight = (in_dir @ out_dir.T) > EXTREMITY_COS            # (u, w)
            straight &= counts[None, :]
            out[v] = (~straight.any(axis=1)).any()
        return out

    def _candidates(self, hints):
        r = self.r
        R = self.R
        order = np.argsort(-R, kind="stable")
        if self.n > FAT_CANDIDATES:
            thr = R[order[FAT_CANDIDATES - 1]]
            fat = np.flatnonzero(R >= thr)
        else:
            fat = np.arange(self.n)
        extremity = np.flatnonzero(self.extremity_mask())
        cands = []
        for k in range(r.size):
            name = r.names[k]
            if name in hints:
                cands.append(np.asarray(hints[name], dtype=np.int64))
            elif r.fat[k]:
                cands.append(fat)
            elif r.degree[k] == 1:
                cands.append(extremity)
            else:
                cands.append(np.arange(self.n))
        return cands

    # --------------------------------------------------------------- caminos
    def paths_to(self, y):
        """Paths from each vertex to y: (P (n, L) padded with -1, lens)."""
        if y not in self._paths:
            nxt = self.d.next_hop
            cur = np.arange(self.n)
            cols = [cur]
            reach = nxt[:, y] >= 0
            while True:
                step = np.where(cur >= 0, nxt[np.maximum(cur, 0), y], -1)
                step = np.where(cur == y, -1, step)
                if (step < 0).all():
                    break
                cols.append(step)
                cur = step
            P = np.stack(cols, axis=1)
            P[~reach] = -1
            lens = (P >= 0).sum(axis=1)
            self._paths[y] = (P, lens)
        return self._paths[y]

    def paths_from(self, y, X):
        """Paths from y to each vertex of X, each from the tree that ends at
        its destination. Returns (P (|X|, L) padded with -1, lens)."""
        nxt = self.d.next_hop
        X = np.asarray(X)
        cur = np.full(len(X), y, dtype=np.int64)
        reach = nxt[y, X] >= 0
        cols = [np.where(reach, cur, -1)]
        while True:
            active = (cur >= 0) & (cur != X) & reach
            if not active.any():
                break
            cur = np.where(active, nxt[np.maximum(cur, 0), X], -1)
            cols.append(cur)
        P = np.stack(cols, axis=1)
        lens = (P >= 0).sum(axis=1)
        return P, lens

    def _static_terms(self, k, X, y, s, play, L, b):
        """Terms that only depend on the candidate x and the parent's vertex y:
        b1, b2 relative to the parent, b5, b6, b7 and b8. Cached per (k, y)."""
        r, C, R, D = self.r, self.C, self.R, self.D
        nX = len(X)
        p = r.parents[k]
        # b1: short or long chains.
        reach = np.isfinite(s)
        with np.errstate(invalid="ignore", divide="ignore"):
            b1 = ramp(L / (s + play), 0.5, 0.0, 2.0, 3.0) ** 3
        b1[~reach | (s + play < 0.5 * L)] = REJECT
        b[:, 0] = b1

        # b2 relative to the parent.
        u = C[X] - C[y]
        nn = (u ** 2).sum(axis=1)
        tdir = _unit(r.positions[k] - r.positions[p])
        cos = _unit(u) @ tdir
        val = 0.5 * np.maximum(0.0, (4 * (1 - cos)) ** 2 - 0.1)
        val[cos < 0] = REJECT
        val[nn < 1e-16] = 0.0
        b[:, 1] = val
        reach = np.isfinite(s)
        # b5: feet far from the ground.
        if r.foot[k]:
            b[:, 4] = C[X, 1] - self.min_y

        # b6: zero-length chain.
        same = X == y
        b[:, 5] = same.astype(float)

        # b7: orientation of the chain's bones.
        cols = None
        chain = r.chains[k]
        tb = np.diff(r.full.positions[chain], axis=0)                 # template bones
        if len(tb) == 1:
            d = (C[X] - C[y])[:, None, :]
        else:
            F, lF = self.paths_from(y, X)                             # tree ending at x
            pts = C[np.maximum(F, 0)]
            pts[F < 0] = 0.0
            joints = split_paths(pts, lF, np.where(reach, s, 0.0), r.fractions[k])
            seq = np.concatenate([np.broadcast_to(C[y], (nX, 1, 3)), joints], axis=1)
            d = np.diff(seq, axis=1)
        dn = np.linalg.norm(d, axis=2)
        cos = (_unit(d) * _unit(tb)[None]).sum(axis=2)
        e = (tb ** 2).sum(axis=1)[None] * 50 * ((1 - cos) * ramp(cos, -0.5, 6.0, 0.0, 1.0)) ** 2
        b7 = e.sum(axis=1)
        b7[(dn < 1e-12).any(axis=1)] = REJECT
        b7[same] = 0.0
        b[:, 6] = b7

        # b8: end joint in the middle of a limb.
        if r.degree[k] == 1:
            wdir = _unit(C[X] - C[y])                                  # (nX, 3)
            W = self.nb[X]                                             # (nX, m)
            okw = W >= 0
            Ws = np.maximum(W, 0)
            big = ~(R[X][:, None] > 2 * R[Ws])
            c1 = (_unit(C[Ws] - C[y]) * wdir[:, None, :]).sum(axis=2) > 0.95
            c2 = (_unit(C[Ws] - C[X][:, None, :]) * wdir[:, None, :]).sum(axis=2) > 0.8
            b8 = (okw & big & c1 & c2).any(axis=1).astype(float)
            b8[same] = 0.0
            b[:, 7] = b8


    # ---------------------------------------------------------------- penalty
    def placement_cost(self, k, X, emb, taken):
        """Cost of placing reduced joint k at each vertex of X, given the
        partial embedding `emb` (vertex per joint, -1 if not placed) and the
        set `taken`. Returns (costs (|X|,), weighted terms (|X|, 9))."""
        self.evaluations += len(X)
        r, C, R, D = self.r, self.C, self.R, self.D
        X = np.asarray(X)
        nX = len(X)
        b = np.zeros((nX, 9))
        p = r.parents[k]
        if p < 0:
            return np.zeros(nX), b
        y = emb[p]
        s = D[y, X]
        play = PLAY_FACTOR * (R[X] + R[y])
        L = r.lengths[k]

        cached = X is self.candidates[k] and (k, y) in self._static
        if cached:
            b[:] = self._static[(k, y)]
        else:
            self._static_terms(k, X, y, s, play, L, b)
            if X is self.candidates[k]:
                self._static[(k, y)] = b.copy()

        # b2 (siblings already placed): depends on the partial placement.
        for i in range(r.size):
            if emb[i] < 0 or i == k or i == p or r.parents[i] != p:
                continue
            u = C[X] - C[emb[i]]
            nn = (u ** 2).sum(axis=1)
            tdir = _unit(r.positions[k] - r.positions[i])
            cos = _unit(u) @ tdir
            val = 0.5 * np.maximum(0.0, (2 * (1 - cos)) ** 2 - 0.5)
            val[cos < -0.5] = REJECT
            val[nn < 1e-16] = 0.0
            b[:, 1] += val

        # b3: symmetry.
        kk = r.partner[k]
        if kk >= 0 and emb[kk] >= 0:
            pp = r.parents[kk]
            a = s
            bb = D[emb[kk], emb[pp]]
            a2 = a + play
            b2 = bb + PLAY_FACTOR * (R[emb[kk]] + R[emb[pp]])
            with np.errstate(invalid="ignore", divide="ignore"):
                nrat = np.minimum(2.0, np.maximum(a / (bb + 1e-8), bb / (a + 1e-8)))
                rho = np.maximum(bb / a2, a / b2)
            b[:, 2] = np.maximum(0.0, (0.2 * nrat + 0.8 * rho) ** 3 - 1.2)

        # b4: chains sharing vertices.
        P, lens = self.paths_to(y)
        PX, lX = P[X], lens[X]
        cols = np.arange(PX.shape[1])[None, :]
        walk = (cols < (lX[:, None] - 1)) & (PX >= 0)                 # without the last one (y)
        safe = np.maximum(PX, 0)
        hit = walk & taken[safe]
        thin = hit & (R[safe] < SHARED_MIN_RADIUS)
        sig = (hit * (0.5 / (cols + 1.0) ** 2)).sum(axis=1)
        b4 = np.where(sig > 0, sig + 0.5, 0.0)
        b4[thin.any(axis=1)] = REJECT
        b[:, 3] = b4

        # b9: far apart in the skeleton, close in the graph.
        for i in range(r.size):
            if emb[i] < 0 or i == k or i == p:
                continue
            a = r.lca(k, i)
            sig = R[X] + R[emb[i]]
            g = D[X, emb[i]]
            h = D[X, emb[a]] + D[emb[a], emb[i]]
            with np.errstate(invalid="ignore"):
                b[:, 8] += ((h + sig) / (g + sig) > 2).astype(float)

        with np.errstate(over="ignore", invalid="ignore"):
            weighted = b * self.w[None, :]
            weighted = np.nan_to_num(weighted, nan=np.inf)
            cost = weighted.sum(axis=1)
        cost[(weighted > 1).any(axis=1)] = RULED_OUT
        return cost, weighted

    # ----------------------------------------------------------------- search
    def _lower_bound_rest(self, k_placed, emb, taken):
        """Sum, over every unplaced joint whose parent is placed, of the
        minimum of its placement cost."""
        r = self.r
        total = 0.0
        for j in range(k_placed + 1, r.size):
            if r.parents[j] <= k_placed:
                c, _ = self.placement_cost(j, self.candidates[j], emb, taken)
                total += c.min() if len(c) else RULED_OUT
                if total >= 1:
                    break
        return total

    def search(self, max_expansions=200_000, time_limit=300.0, bound=1.0):
        """bound: pruning threshold (1 in the specification). With a smaller
        value, e.g. the residual of another variant already rigged, branches
        that cannot improve it are discarded: the result is the same if a
        solution better than bound exists, and "no solution" otherwise."""
        bound = min(1.0, float(bound))
        r = self.r
        start = time.time()
        heap = []
        counter = 0
        empty = np.full(r.size, -1, dtype=np.int64)
        heapq.heappush(heap, (0.0, counter, -1, empty, 0.0, np.zeros(self.n, dtype=bool)))
        expansions = 0
        while heap:
            lb, _, last, emb, acc, taken = heapq.heappop(heap)
            if last == r.size - 1:
                return EmbeddingResult(emb, acc, True, expansions, time.time() - start,
                                       self.evaluations, "")
            expansions += 1
            if expansions > max_expansions or time.time() - start > time_limit:
                return EmbeddingResult(None, np.inf, False, expansions, time.time() - start,
                                       self.evaluations, "search limit reached")
            k = last + 1
            X = self.candidates[k]
            cost, _ = self.placement_cost(k, X, emb, taken)
            keep = acc + cost < bound
            p = r.parents[k]
            for x, c in zip(X[keep], cost[keep]):
                e2 = emb.copy()
                e2[k] = x
                t2 = taken.copy()
                if p >= 0:
                    P, lens = self.paths_to(emb[p])
                    t2[P[x, :lens[x]]] = True
                acc2 = acc + c
                lb2 = acc2 + self._lower_bound_rest(k, e2, t2)
                if lb2 >= bound:
                    continue
                counter += 1
                heapq.heappush(heap, (lb2, counter, k, e2, acc2, t2))
        return EmbeddingResult(None, np.inf, False, expansions, time.time() - start,
                               self.evaluations, "no admissible embedding exists" if bound >= 1.0
                               else f"no embedding improves the residual {bound:.4f}")

    # ---------------------------------------------------------------- joints
    def joint_positions(self, emb):
        """Reinserts the degree-2 joints by splitting each chain path according
        to the template's proportions. Returns (s, 3) in normalized units, in
        the order of the full skeleton."""
        r = self.r
        out = np.zeros((r.full.size, 3))
        root = r.joints[0]
        out[root] = self.C[emb[0]]
        for k in range(1, r.size):
            x, y = emb[k], emb[r.parents[k]]
            F, lF = self.paths_from(y, [x])
            path = F[0, :lF[0]]                                       # from y to x
            pts = self.C[path][None]
            joints = split_paths(pts, np.array([len(path)]), np.array([self.D[y, x]]),
                                 r.fractions[k])[0]
            out[r.chains[k][1:]] = joints
        return out


@dataclass
class EmbeddingResult:
    vertices: np.ndarray       # graph vertex of each reduced joint
    residual: float            # total cost of the embedding
    success: bool
    expansions: int
    seconds: float
    evaluations: int
    message: str


def embed(disc, reduced, weights=PENALTY_WEIGHTS, hints=None, **search_kw):
    # search_kw: max_expansions, time_limit, bound
    """`reduced` comes from Skeleton.reduced(order); the search order is the
    order of its indices."""
    """Full discrete embedding. Returns (problem, result, positions)."""
    prob = EmbeddingProblem(disc, reduced, weights, hints)
    res = prob.search(**search_kw)
    pos = prob.joint_positions(res.vertices) if res.success else None
    return prob, res, pos
