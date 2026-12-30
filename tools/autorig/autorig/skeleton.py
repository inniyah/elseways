# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Template skeletons and reduced skeleton (paper §3.2; specification,
sections "Inputs" and "Reduced skeleton, chains and candidate vertices").

The core does not read files: `Skeleton.from_dicts` takes a list of
dictionaries. `load_template` is an adapter that reads YAML (with PyYAML if
available, otherwise with the built-in minimal reader).
"""
from dataclasses import dataclass, field

import numpy as np

TEMPLATE_READ_FACTOR = 0.5   # Anexo A
TEMPLATE_SCALE = 0.7         # Anexo A


@dataclass
class Skeleton:
    names: list
    parents: np.ndarray          # (s,) parent index, -1 at the root
    positions: np.ndarray        # (s, 3) in normalized units (already scaled)
    fat: np.ndarray              # (s,) bool
    foot: np.ndarray             # (s,) bool
    partner: np.ndarray          # (s,) index of the mirror joint, -1 if none
    name: str = ""
    snap: list = None            # (s,) special placement after refinement ("narrowing", "bend" or None)

    # ----------------------------------------------------------- construction
    @classmethod
    def from_dicts(cls, joints, name="", scale=TEMPLATE_SCALE):
        """Creates the skeleton. Each joint: name, position, and optionally
        parent, fat, foot, mirror, snap. `mirror` creates the joint on the
        other side by negating X; its parent is the mirror of the parent if
        there is one."""
        names, parents, pos, fat, foot, mirror_of, snap = [], [], [], [], [], [], []
        index = {}
        for j in joints:
            if j["name"] in index:
                raise ValueError(f"repeated joint: {j['name']}")
            parent = j.get("parent")
            if parent is not None and parent not in index:
                raise ValueError(f"{j['name']}: the parent {parent} must appear before")
            index[j["name"]] = len(names)
            names.append(j["name"])
            parents.append(index[parent] if parent is not None else -1)
            pos.append([float(x) for x in j["position"]])
            fat.append(bool(j.get("fat", False)))
            foot.append(bool(j.get("foot", False)))
            snap.append(j.get("snap"))
            mirror_of.append(-1)
        if sum(p < 0 for p in parents) != 1:
            raise ValueError("the skeleton must have exactly one root")

        # Mirror joints, in the same order: the parent always comes first.
        partner = [-1] * len(names)
        mirror_name = {j["name"]: j["mirror"] for j in joints if j.get("mirror")}
        for j in joints:
            m = j.get("mirror")
            if not m:
                continue
            src = index[j["name"]]
            p = parents[src]
            pname = names[p] if p >= 0 else None
            mp = index[mirror_name[pname]] if pname in mirror_name else p
            index[m] = len(names)
            names.append(m)
            parents.append(mp)
            pos.append([-pos[src][0], pos[src][1], pos[src][2]])
            fat.append(fat[src])
            foot.append(foot[src])
            snap.append(snap[src])
            partner.append(src)
            partner[src] = index[m]
        positions = np.array(pos) * TEMPLATE_READ_FACTOR * scale
        sk = cls(names, np.array(parents), positions, np.array(fat), np.array(foot),
                 np.array(partner), name, snap)
        deg = sk.degree()
        bad = [names[i] for i, s_ in enumerate(snap) if s_ and deg[i] != 2]
        if bad:
            raise ValueError(f"'snap' is only valid on intermediate joints (degree 2): {bad}")
        unknown = {s_ for s_ in snap if s_ and s_ not in ("narrowing", "bend")}
        if unknown:
            raise ValueError(f"unknown 'snap' value: {unknown}")
        return sk

    # --------------------------------------------------------------- topology
    @property
    def size(self):
        return len(self.names)

    def children(self):
        ch = [[] for _ in self.names]
        for i, p in enumerate(self.parents):
            if p >= 0:
                ch[p].append(i)
        return ch

    def degree(self):
        return np.array([len(c) + (p >= 0) for c, p in zip(self.children(), self.parents)])

    def with_snap(self, **modes):
        """Copy with snap attributes added, e.g. with_snap(lhknee="bend").
        They are applied to the mirror joint as well."""
        import copy
        sk = copy.deepcopy(self)
        sk.snap = list(sk.snap or [None] * sk.size)
        deg = sk.degree()
        for name, mode in modes.items():
            for j in (self.names.index(name), self.partner[self.names.index(name)]):
                if j >= 0:
                    if deg[j] != 2:
                        raise ValueError(f"'snap' is only valid on intermediate joints: {self.names[j]}")
                    sk.snap[j] = mode
        return sk

    def reduced(self, order="template"):
        """order: "template" (the template's order, as the reference) or
        "dfs" (depth first, larger branches first: the specification's
        recommendation, it usually speeds up the search)."""
        return ReducedSkeleton.build(self, order)


@dataclass
class ReducedSkeleton:
    """Reduced skeleton: each chain of degree-2 joints is merged into one
    edge. The indices of this object are reduced-joint indices, in an order
    that respects "parents first" (the search order)."""
    full: Skeleton
    joints: np.ndarray            # (r,) index in the full skeleton
    parents: np.ndarray           # (r,) reduced parent (-1 at the root)
    chains: list                  # chain k: full indices from the reduced parent to k
    lengths: np.ndarray           # (r,) template length L_k of the chain
    fractions: list               # length fraction of each bone of the chain
    positions: np.ndarray         # (r, 3) template positions T_k
    fat: np.ndarray
    foot: np.ndarray
    partner: np.ndarray           # reduced mirror joint (-1 if none)
    degree: np.ndarray            # degree in the reduced tree
    names: list = field(default_factory=list)

    @classmethod
    def build(cls, sk, order_mode="template"):
        deg = sk.degree()
        kept = [i for i in range(sk.size) if deg[i] != 2 or sk.parents[i] < 0]
        bad = [sk.names[i] for i in range(sk.size)
               if (sk.fat[i] or sk.foot[i]) and i not in kept]
        if bad:
            raise ValueError(f"fat/foot attributes on degree-2 joints: {bad}")
        kept_set = set(kept)

        def reduced_parent(i):
            p = sk.parents[i]
            while p >= 0 and p not in kept_set:
                p = sk.parents[p]
            return p

        rparent_full = {i: reduced_parent(i) for i in kept}
        # Search order: depth first, entering the larger branches first
        # (more reduced joints below).
        kids = {i: [] for i in kept}
        for i in kept:
            if rparent_full[i] >= 0:
                kids[rparent_full[i]].append(i)
        size = {}

        def subtree(i):
            size[i] = 1 + sum(subtree(c) for c in kids[i])
            return size[i]

        root = next(i for i in kept if sk.parents[i] < 0)
        subtree(root)
        order = []

        def visit(i):
            order.append(i)
            for c in sorted(kids[i], key=lambda c: (-size[c], c)):
                visit(c)

        visit(root)
        if order_mode == "template":
            order = sorted(kept)          # parents before children, by construction
        elif order_mode != "dfs":
            raise ValueError(f"orden desconocido: {order_mode}")
        where = {j: k for k, j in enumerate(order)}
        parents = np.array([where[rparent_full[j]] if rparent_full[j] >= 0 else -1 for j in order])

        chains, lengths, fractions = [], [], []
        for j in order:
            if rparent_full[j] < 0:
                chains.append([j])
                lengths.append(0.0)
                fractions.append(np.zeros(0))
                continue
            chain = [j]
            while chain[-1] != rparent_full[j]:
                chain.append(sk.parents[chain[-1]])
            chain.reverse()
            bones = np.linalg.norm(np.diff(sk.positions[chain], axis=0), axis=1)
            L = bones.sum()
            chains.append(chain)
            lengths.append(L)
            fractions.append(bones / L if L > 0 else np.full(len(bones), 1.0 / len(bones)))

        partner = np.array([where.get(sk.partner[j], -1) if sk.partner[j] >= 0 else -1 for j in order])
        rdeg = np.array([len(kids[j]) + (rparent_full[j] >= 0) for j in order])
        return cls(sk, np.array(order), parents, chains, np.array(lengths), fractions,
                   sk.positions[order], sk.fat[order], sk.foot[order], partner, rdeg,
                   [sk.names[j] for j in order])

    @property
    def size(self):
        return len(self.joints)

    def ancestors(self, k):
        out = [k]
        while self.parents[out[-1]] >= 0:
            out.append(int(self.parents[out[-1]]))
        return out

    def lca(self, a, b):
        anc = set(self.ancestors(a))
        for x in self.ancestors(b):
            if x in anc:
                return x
        return -1


def load_template(path, scale=TEMPLATE_SCALE):
    """Adapter: reads a YAML template (with PyYAML if available)."""
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    try:
        import yaml
        data = yaml.safe_load(text)
    except ImportError:                       # without PyYAML: built-in minimal reader
        from .miniyaml import loads
        data = loads(text)
    return Skeleton.from_dicts(data["joints"], data.get("name", ""), scale)


TEMPLATE_DIRS = ("templates", "templates_lgpl")


def find_template(name):
    """Path of a template by name ("human_neck") or path. Searches in
    templates/ (own templates) and templates_lgpl/ (Pinocchio skeletons,
    LGPL-2.1, and their derivatives), next to the package."""
    import os
    if os.path.sep in name or name.endswith((".yaml", ".yml", ".json")):
        return name
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for d in TEMPLATE_DIRS:
        p = os.path.join(root, d, name + ".yaml")
        if os.path.exists(p):
            return p
    raise FileNotFoundError(f"template {name!r} not found in {', '.join(TEMPLATE_DIRS)}")
