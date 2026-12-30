# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Continuous refinement of the embedding (paper §3.5; specification,
section "Chain splitting and continuous refinement").

Energy g = Σ_bones g_i, with g_i = 15000 S_i + 0.25 L_i + 2 O_i + A_i:
  S_i fit inside the body, L_i length, O_i orientation, A_i asymmetry.
Minimized by gradient descent with a step-doubling line search. The
gradient is analytic; the nearest medial point is treated as locally
constant (the specification allows it).
"""
import numpy as np

from . import constants as C

# Annex A (pending legal review).
W_FIT, W_LENGTH, W_ORIENT, W_ASYM = 15000.0, 0.25, 2.0, 1.0
ROUNDS = 10
SAMPLES = 10
FIT_DEPTH = 0.05
FIT_EPS = 0.001
ASYM_MIN = 1.05
NEAREST_RADIUS = 0.07       # beyond this, the fit term does not depend on the medial point


class NearestMedial:
    """Nearest medial point through an index grid.

    Each node of the field's grid stores the index of a nearby medial point
    (propagated from neighbour to neighbour, like the closest triangle of the
    distance field). A query looks at the candidates of the 8 corners of its
    cell and keeps the nearest. It only propagates up to NEAREST_RADIUS,
    because the fit term is bounded by 0.001 + 0.05 and does not need larger
    distances."""

    def __init__(self, points, res, radius=NEAREST_RADIUS):
        self.p = np.asarray(points, dtype=np.float64)
        self.res = res
        self.h = 1.0 / res
        R = res + 1
        self.R = R
        n = R ** 3
        dist = np.full(n, np.inf)
        idx = np.full(n, -1, dtype=np.int64)
        node = np.clip(np.rint(self.p / self.h).astype(np.int64), 0, res)
        flat = (node[:, 0] * R + node[:, 1]) * R + node[:, 2]
        d = np.linalg.norm(node * self.h - self.p, axis=1)
        order = np.argsort(d)
        flat_o, first = np.unique(flat[order], return_index=True)
        dist[flat_o] = d[order][first]
        idx[flat_o] = order[first]
        frontier = flat_o
        while frontier.size:
            ix, rem = np.divmod(frontier, R * R)
            iy, iz = np.divmod(rem, R)
            nodes, cands = [], []
            for coord, stride in ((ix, R * R), (iy, R), (iz, 1)):
                for delta in (-1, 1):
                    ok = (coord + delta >= 0) & (coord + delta < R)
                    nodes.append(frontier[ok] + delta * stride)
                    cands.append(idx[frontier[ok]])
            nodes, cands = np.concatenate(nodes), np.concatenate(cands)
            ax, rm = np.divmod(nodes, R * R)
            ay, az = np.divmod(rm, R)
            pos = np.stack([ax, ay, az], axis=1) * self.h
            dd = np.linalg.norm(pos - self.p[cands], axis=1)
            better = (dd < dist[nodes] - 1e-12) & (dd < radius)
            nodes, cands, dd = nodes[better], cands[better], dd[better]
            o = np.argsort(dd, kind="stable")
            nodes, first = np.unique(nodes[o], return_index=True)
            dist[nodes] = dd[o][first]
            idx[nodes] = cands[o][first]
            frontier = nodes
        self.idx = idx.reshape(R, R, R)

    def __call__(self, z):
        """Nearest medial point to each z (or z itself when far from all)."""
        g = np.clip(z / self.h, 0, self.res - 1e-9)
        i = np.floor(g).astype(np.int64)
        cands = np.stack([self.idx[i[:, 0] + dx, i[:, 1] + dy, i[:, 2] + dz]
                          for dx in (0, 1) for dy in (0, 1) for dz in (0, 1)], axis=1)
        valid = cands >= 0
        pts = self.p[np.maximum(cands, 0)]
        d = np.where(valid, np.linalg.norm(pts - z[:, None, :], axis=2), np.inf)
        best = d.argmin(axis=1)
        m = pts[np.arange(len(z)), best]
        far = ~valid.any(axis=1)
        m[far] = z[far] + 1.0          # far away: the term is limited by the bound
        return m


class Refiner:
    def __init__(self, sdf, medial_points, skeleton, tau=C.TAU):
        self.sdf = sdf
        self.sk = skeleton
        self.tau = tau
        self.nearest = NearestMedial(medial_points, 128)
        par = skeleton.parents
        self.bi = np.flatnonzero(par >= 0)                  # bone = end joint
        self.bp = par[self.bi]
        self.t = skeleton.positions[self.bi] - skeleton.positions[self.bp]
        self.o = (self.t ** 2).sum(axis=1)
        self.that = self.t / np.sqrt(self.o)[:, None]
        # Asymmetry: on the bone whose end joint appears later in the
        # template (the second of each pair), as in the reference.
        bone_of = {j: k for k, j in enumerate(self.bi)}
        pairs = [(bone_of[j], bone_of[skeleton.partner[j]]) for j in self.bi
                 if 0 <= skeleton.partner[j] < j and skeleton.partner[j] in bone_of]
        self.asym = np.array(pairs, dtype=np.int64).reshape(-1, 2)
        self.f = np.arange(SAMPLES) / SAMPLES
        self.evaluations = 0

    # ----------------------------------------------------------------- energy
    def _terms(self, q, grad=False):
        bi, bp, t, o = self.bi, self.bp, self.t, self.o
        nb = len(bi)
        e = q[bi] - q[bp]                                    # (nb, 3)
        et = (e * t).sum(axis=1)
        etc = np.maximum(-10.0, et)
        lam = etc ** 2 / o

        # S: fit inside the body.
        f = self.f
        z = ((1 - f)[None, :, None] * q[bi][:, None, :] + f[None, :, None] * q[bp][:, None, :])
        z = z.reshape(-1, 3)
        m = self.nearest(z)
        phi = self.sdf.value(z)
        delta = -phi
        dm = np.linalg.norm(z - m, axis=1)
        cap = FIT_EPS + np.maximum(0.0, FIT_DEPTH - delta)
        use_m = dm < cap
        root = np.where(use_m, dm, cap)
        P = root ** 2
        count = P > self.tau ** 2
        S = (P * count).reshape(nb, SAMPLES).sum(axis=1) / SAMPLES

        # L: longitud.
        Lraw = (1e-4 + o) / (1e-4 + lam)
        L = np.maximum(0.5, Lraw)

        # O: orientation.
        en = np.linalg.norm(e, axis=1)
        ok = lam > 1e-16
        cos = np.where(ok, (e * self.that).sum(axis=1) / np.maximum(en, 1e-300), 1.0)
        cos = np.clip(cos, -1.0, 1.0)
        bend = cos < 1 - 1e-8
        a = np.where(bend, 0.5 * np.arccos(cos), 0.0)
        k = np.where(cos < 0, 10.0, 1.0)
        O = np.where(ok, k * (0.3 + a) ** 3, 0.0)

        # A: asymmetry.
        A = np.zeros(nb)
        if len(self.asym):
            u, v = self.asym[:, 0], self.asym[:, 1]
            sig = (e[v] ** 2).sum(axis=1)
            r1 = lam[u] / (0.001 + sig)
            r2 = sig / (0.001 + lam[u])
            A[u] = np.maximum(ASYM_MIN, np.maximum(r1, r2))

        gi = W_FIT * S + W_LENGTH * L + W_ORIENT * O + W_ASYM * A
        self.evaluations += 1
        if not grad:
            return gi

        G = np.zeros_like(q)
        # dS/dz
        nrm_grad = self.sdf.gradient(z)
        clip_active = (FIT_DEPTH - delta) > 0
        dPdz = np.where(use_m[:, None], 2 * (z - m),
                        2 * cap[:, None] * np.where(clip_active[:, None], nrm_grad, 0.0))
        dPdz *= count[:, None]
        dPdz = dPdz.reshape(nb, SAMPLES, 3) / SAMPLES * W_FIT
        gi_q = (dPdz * (1 - f)[None, :, None]).sum(axis=1)
        gp_q = (dPdz * f[None, :, None]).sum(axis=1)

        # dλ/de
        dlam = np.where(et > -10.0, 2 * etc / o, 0.0)[:, None] * t
        dL = np.where(Lraw > 0.5, -(1e-4 + o) / (1e-4 + lam) ** 2, 0.0)[:, None] * dlam * W_LENGTH

        # dO/de
        with np.errstate(divide="ignore", invalid="ignore"):
            dadcos = np.where(bend, -0.5 / np.sqrt(np.maximum(1 - cos ** 2, 1e-16)), 0.0)
            dcos = (self.that - cos[:, None] * e / np.maximum(en, 1e-300)[:, None]) / np.maximum(en, 1e-300)[:, None]
        dO = np.where(ok, 3 * k * (0.3 + a) ** 2 * dadcos, 0.0)[:, None] * dcos * W_ORIENT

        de = dL + dO
        if len(self.asym):
            u, v = self.asym[:, 0], self.asym[:, 1]
            sig = (e[v] ** 2).sum(axis=1)
            r1 = lam[u] / (0.001 + sig)
            r2 = sig / (0.001 + lam[u])
            act1 = (r1 >= r2) & (r1 > ASYM_MIN)
            act2 = (r2 > r1) & (r2 > ASYM_MIN)
            dA_dlam = np.where(act1, 1 / (0.001 + sig), np.where(act2, -sig / (0.001 + lam[u]) ** 2, 0.0))
            dA_dsig = np.where(act1, -lam[u] / (0.001 + sig) ** 2, np.where(act2, 1 / (0.001 + lam[u]), 0.0))
            de_u = dA_dlam[:, None] * dlam[u] * W_ASYM
            de_v = dA_dsig[:, None] * 2 * e[v] * W_ASYM
            np.add.at(de, u, de_u)
            np.add.at(de, v, de_v)

        np.add.at(G, self.bi, gi_q + de)
        np.add.at(G, self.bp, gp_q - de)
        return gi, G

    def energy(self, q):
        return self._terms(q).sum()

    def gradient(self, q):
        gi, G = self._terms(q, grad=True)
        return gi.sum(), G

    # ------------------------------------------------------------ optimizador
    def line_search(self, q, d, g0):
        """Paso doble: avanza h·d, duplicando h, mientras g baje."""
        h = 0.0005 / np.sqrt(0.001 + (d ** 2).sum())
        while True:
            cand = q + h * d
            gc = self.energy(cand)
            if not gc < g0:
                return q, g0
            q, g0 = cand, gc
            h *= 2

    def run(self, q0, rounds=ROUNDS):
        q = np.array(q0, dtype=np.float64)
        g = self.energy(q)
        history = [g]
        for _ in range(rounds):
            for _ in range(2):
                _, G = self.gradient(q)
                q, g = self.line_search(q, -G, g)
            for b in range(len(self.bi)):
                _, G = self.gradient(q)
                mask = np.zeros(len(q), dtype=bool)
                mask[[self.bi[b], self.bp[b]]] = True
                d = np.where(mask[:, None], -G, 0.0)
                q, g = self.line_search(q, d, g)
            history.append(g)
        return q, np.array(history)


def refine(sdf, disc, skeleton, joints, rounds=ROUNDS):
    """Refines the joint positions (normalized units)."""
    ref = Refiner(sdf, disc.medial, skeleton)
    q, hist = ref.run(joints, rounds)
    return q, hist, ref
