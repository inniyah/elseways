# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Full process: mesh + template → rig (joints and weights).

    from autorig.pipeline import rig_mesh
    rig = rig_mesh(mesh, skeleton)
    rig.save("output/character")      # character.yaml + character_weights.npz

The game only needs the .npz (load_rig_npz); the .yaml is for reading.
"""
import os
import time
from dataclasses import dataclass, field

import numpy as np

from .attach import heat_weights
from .deform import top_influences
from .discretize import discretize
from .embed import embed
from .mesh import Normalization
from .refine import refine
from .sdf import SignedDistanceGrid
from .symmetry import MOSTLY_SYMMETRIC_MAX_MOVE, is_symmetric, symmetry_kind, symmetrize_joints
from .adaptive import AdaptiveDistanceField, SurfaceTooComplex


def load_field(path):
    """Loads a saved field, uniform or adaptive."""
    d = np.load(path)
    if "kind" in d.files and str(d["kind"]) == "adaptive":
        return AdaptiveDistanceField.load(path)
    return SignedDistanceGrid.load(path)


@dataclass
class Rig:
    names: list
    parents: np.ndarray
    joints: np.ndarray            # (s, 3) in the original model's coordinates
    bones: np.ndarray             # end joint of each bone
    weights: np.ndarray           # (n_original, n_bones), OBJ numbering
    success: bool
    residual: float
    template: str = ""
    warnings: list = field(default_factory=list)
    timings: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)

    def influences(self, k=4):
        """The k largest influences per vertex (bone indices, weights)."""
        return top_influences(self.weights, k)

    def save(self, prefix, k=4):
        if self.weights is None:
            raise ValueError(f"the rig failed ({'; '.join(self.warnings) or 'no solution'}): nothing to save")
        os.makedirs(os.path.dirname(os.path.abspath(prefix)), exist_ok=True)
        idx, w = self.influences(k)
        npz = prefix + "_weights.npz"
        from .frames import bind_frames, inverse_bind_matrices
        frames = bind_frames(self.joints, self.parents)
        np.savez_compressed(npz, names=np.array(self.names), parents=self.parents,
                            joints=self.joints, bones=self.bones, frames=frames,
                            inverse_bind=inverse_bind_matrices(self.joints, frames),
                            influence_bones=idx.astype(np.int32),
                            influence_weights=w.astype(np.float32))
        with open(prefix + ".yaml", "w", encoding="utf-8") as fh:
            fh.write(_rig_yaml(self, os.path.basename(npz), k))
        return prefix + ".yaml", npz


def _rig_yaml(rig, npz_name, k):
    lines = [f"template: {rig.template}",
             f"success: {str(rig.success).lower()}",
             f"residual: {rig.residual:.6f}",
             "coordinates: model   # same units and axes as the input OBJ",
             f"weights_file: {npz_name}",
             f"influences_per_vertex: {k}",
             "joints:"]
    for i, (n, p) in enumerate(zip(rig.names, rig.parents)):
        x, y, z = rig.joints[i]
        par = f", parent: {rig.names[p]}" if p >= 0 else ""
        lines.append(f"  - {{name: {n}{par}, position: [{x:.6f}, {y:.6f}, {z:.6f}]}}")
    lines.append("bones:   # each bone goes from the parent to the named joint")
    for b in rig.bones:
        lines.append(f"  - {rig.names[b]}")
    if rig.notes:
        lines.append("notes:")
        lines += [f"  - \"{n}\"" for n in rig.notes]
    if rig.warnings:
        lines.append("warnings:")
        lines += [f"  - \"{w}\"" for w in rig.warnings]
    lines.append("timings_seconds: {" + ", ".join(f"{k}: {v:.2f}" for k, v in rig.timings.items()) + "}")
    return "\n".join(lines) + "\n"


def load_rig_npz(path):
    """Loads a saved rig (NumPy only). Returns a dict of arrays."""
    d = np.load(path)
    return {k: d[k] for k in d.files}


def _make_field(v, triangles, resolution=128, field="auto", field_max_triangles=20000, log=lambda *a: None):
    """Signed distance field of normalized vertices v (see distance_field)."""
    from .mesh import simplify
    fv, ft = simplify(v, triangles, field_max_triangles)
    if len(ft) < len(triangles):
        log(f"distance field on a simplified mesh: {len(triangles)} → {len(ft)} triangles")
    if field in ("auto", "adaptive"):
        try:
            return AdaptiveDistanceField(fv, ft, max_surface=20000 if field == "auto" else 10 ** 9)
        except SurfaceTooComplex as exc:
            log(f"octree discarded ({exc}); using the uniform grid")
    return SignedDistanceGrid(fv, ft, resolution)


def distance_field(mesh, resolution=128, field="auto", field_max_triangles=20000, verbose=False):
    """Signed distance field of a welded mesh, in the normalized space that
    rig_mesh and reweight use. It is the slowest step of rigging (a few
    seconds): compute it once and pass it as sdf= to rig_mesh, rig_mesh_best
    and reweight for the same mesh."""
    v = Normalization.fit(mesh.vertices).forward(mesh.vertices)
    return _make_field(v, mesh.triangles, resolution, field, field_max_triangles, print if verbose else (lambda *a: None))


def reweight(mesh, joints, parents, names=None, sdf=None, template="", **field_options):
    """Recomputes the skinning weights for given joint positions (in the
    model's own coordinates), e.g. after moving joints by hand or editing a
    loaded rig. The same heat-diffusion weights as rig_mesh. Returns a Rig
    (residual: nan). sdf: the mesh's distance_field, to skip computing it;
    field_options: as in distance_field. A joint outside the mesh is allowed
    but produces a warning: its bones would get odd weights."""
    t0 = time.time()
    norm = Normalization.fit(mesh.vertices)
    v = norm.forward(mesh.vertices)
    parents = np.asarray(parents)
    joints = np.asarray(joints, float)
    names = list(names) if names is not None else [f"joint{i}" for i in range(len(joints))]
    if sdf is None:
        sdf = _make_field(v, mesh.triangles, **field_options)
    q = norm.forward(joints)
    warnings = []
    depth = np.asarray(sdf.value(q))
    for j in np.flatnonzero(depth > 0):
        warnings.append(f"joint '{names[j]}' is outside the mesh")
    t1 = time.time()
    W, bones, info = heat_weights(v, mesh.triangles, sdf, q, parents)
    if info.get("vertices_without_weight"):
        warnings.append(f"{info['vertices_without_weight']} vertices without heat: assigned to the nearest bone")
    timings = {"distance_field": t1 - t0, "weights": time.time() - t1}
    return Rig(names, parents.copy(), joints.copy(), bones, W[mesh.source_map], True, float("nan"),
               template, warnings, timings, ["weights recomputed for the given joints"])


def _rig_once(mesh, skeleton, resolution=128, hints=None, verbose=False, sdf=None,
             search_order="template", field="auto", field_max_triangles=20000,
             search_time_limit=300.0, inflate=0.0, sdf_out=None, residual_bound=1.0, symmetric="auto",
             extend_tails=True):
    """Rigs a welded mesh (autorig.mesh.Mesh) with a template skeleton (one
    attempt; rig_mesh adds the automatic retry for thin limbs).

    inflate: δ by which the field is "inflated" for the discretization.
    field: "auto" (default: octree unless the mesh has so many intersecting
    pieces that its subdivided surface is very large; then the grid),
    "adaptive" (octree, as in the paper) or "grid" (uniform grid of
    `resolution`³). search_order: "template" (as the reference) or "dfs"."""
    log = print if verbose else (lambda *a: None)
    timings = {}
    t0 = time.time()
    norm = Normalization.fit(mesh.vertices)
    v = norm.forward(mesh.vertices)
    if sdf is None:
        sdf = _make_field(v, mesh.triangles, resolution, field, field_max_triangles, log)
    timings["distance_field"] = time.time() - t0

    t0 = time.time()
    if sdf_out is not None:
        sdf_out.append(sdf)
    # The discretization only depends on the field (and the inflation): it is
    # stored with the field to reuse it between template variants.
    cache = getattr(sdf, "_disc_cache", None)
    if cache is None:
        cache = {}
        try:
            sdf._disc_cache = cache
        except AttributeError:
            pass
    if inflate in cache:
        disc = cache[inflate]
    elif inflate > 0:
        from .discretize import InflatedField
        disc = cache[inflate] = discretize(InflatedField(sdf, inflate))
        log(f"discretization with the field inflated by {inflate}")
    else:
        disc = cache[inflate] = discretize(sdf)
    timings["discretization"] = time.time() - t0
    log(f"graph: {len(disc.centers)} vertices, {len(disc.edges)} edges")

    t0 = time.time()
    prob, res, q = embed(disc, skeleton.reduced(search_order), hints=hints, time_limit=search_time_limit,
                         bound=residual_bound)
    timings["embedding"] = time.time() - t0
    warnings = []
    if disc.dropped:
        warnings.append(f"{disc.dropped} graph vertices in loose pieces dropped")
    if not res.success:
        log(f"variant discarded: {res.message}" if residual_bound < 1.0 and "improves the residual" in res.message else f"failed: {res.message}")
        return Rig(skeleton.names, skeleton.parents, None, np.flatnonzero(skeleton.parents >= 0),
                   None, False, np.inf, skeleton.name, [res.message], timings)
    log(f"embedding: residual {res.residual:.4f}")

    tip_notes = []
    if extend_tails:
        # Own design: tail ends reach the end of the tail (see tips.py).
        from .tips import extend_tips
        emb, tip_notes = extend_tips(prob, disc, skeleton, res.vertices)
        if tip_notes:
            q = prob.joint_positions(emb)
    t0 = time.time()
    q, hist, _ = refine(sdf, disc, skeleton, q)
    from .landmarks import snap_joints
    q, notes = snap_joints(sdf, skeleton, q, disc)
    notes = tip_notes + notes
    kind = "forced" if symmetric is True else (symmetry_kind(sdf, v) if symmetric == "auto" else None)
    if kind:
        # Own design: a symmetric model gets a symmetric rig (see symmetry.py).
        q2, moved = symmetrize_joints(q, skeleton, sdf)
        if kind == "mostly" and moved / 0.9 > MOSTLY_SYMMETRIC_MAX_MOVE:
            notes.append(f"mostly symmetric model, but averaging the mirror joints would move one "
                         f"{moved / 0.9 * 100:.1f} % of the model's size: rig left as found")
        else:
            q = q2
            what = "mostly symmetric model" if kind == "mostly" else "symmetric model"
            notes.append(f"{what}: mirror joints averaged (largest change {moved / 0.9 * 100:.1f} % of the model's size)")
    for n in notes:
        log("placement:", n)
    timings["refinement"] = time.time() - t0

    t0 = time.time()
    W, bones, info = heat_weights(v, mesh.triangles, sdf, q, skeleton.parents)
    timings["weights"] = time.time() - t0

    # Own checks (not in the specification).
    height = v[:, 1].max() - v[:, 1].min()
    for j in np.flatnonzero(skeleton.foot):
        if q[j, 1] - v[:, 1].min() > 0.15 * height:
            warnings.append(f"the foot '{skeleton.names[j]}' is far from the ground: "
                            "the limb is probably too thin or the template does not fit")
    if info.get("vertices_without_weight"):
        warnings.append(f"{info['vertices_without_weight']} vertices without heat: assigned to the nearest bone")
    from .tips import TAIL_GAP_WARNING, tail_gaps, tail_in_limbs
    for name, gap in tail_gaps(skeleton.names, skeleton.parents, bones, q, W, v).items():
        if gap > TAIL_GAP_WARNING:
            warnings.append(f"the end of the tail '{name}' is {gap:.0f} % of the model's size from the tip of "
                            "the tail: the template's tail may not fit this model")
    for name, (leg, d) in tail_in_limbs(skeleton.names, skeleton.parents, skeleton.foot, q).items():
        warnings.append(f"the tail ('{name}') runs along a leg ({d:.1f} % of the model's size from '{leg}'): "
                        "the template's tail may not fit this model")
    for w in warnings:
        log("warning:", w)

    return Rig(list(skeleton.names), skeleton.parents.copy(), norm.inverse(q), bones,
               W[mesh.source_map], True, float(res.residual), skeleton.name, warnings, timings, notes)



def _without_cards(mesh, cards):
    """(mesh without card pieces, kept welded vertices) or None. See
    mesh.card_vertices."""
    if cards is False or cards is None:
        return None
    from .mesh import Mesh, loose_vertices
    drop = loose_vertices(mesh) if cards == "auto" else np.asarray(cards, bool)
    if not drop.any():
        return None
    keep = np.flatnonzero(~drop)
    new = -np.ones(len(mesh.vertices), int)
    new[keep] = np.arange(len(keep))
    t = new[np.asarray(mesh.triangles)]
    t = t[(t >= 0).all(axis=1)]
    used = np.zeros(len(keep), bool)
    used[t.ravel()] = True
    return Mesh(np.asarray(mesh.vertices)[keep], t), keep, used


def _smooth_rig_seams(rig, mesh, frac):
    if not rig.success or rig.weights is None:
        return rig
    from .attach import _components
    from .seams import smooth_seams
    comp = _components(len(mesh.vertices), np.asarray(mesh.triangles))[mesh.source_map]
    pts = np.asarray(mesh.vertices)[mesh.source_map]
    if len(np.unique(comp)) < 2:
        return rig
    size = float(np.ptp(pts, axis=0).max())
    rig.weights, n = smooth_seams(pts, comp, rig.weights, frac * size)
    rig.notes = list(rig.notes) + [f"weights smoothed across the seams between pieces ({n} vertices)"]
    return rig


def _cards_or_not(without, with_cards):
    """The rig made without the cards, unless it failed or has worse anatomical
    warnings than the rig of the whole mesh (computed then by with_cards()).
    Seen on the "Alex" horse: its legs are a chain of separate closed pieces
    joined by small open strips; taking the strips for cards cut the legs
    and no embedding existed."""
    if without.success and _anatomy_severity(without) == 0:
        return without          # the whole mesh could not do better: no need to fit it
    whole = with_cards()
    if not whole.success:
        return without
    if not without.success or _anatomy_severity(without) > _anatomy_severity(whole):
        whole.notes = list(whole.notes) + ["fur or hair cards and small pieces kept: the fit without them was worse"
                                           + ("" if without.success else " (no solution)")]
        return whole
    return without


def _with_cards(rig, mesh, stripped):
    """Rig of the mesh without cards -> rig of the whole mesh: every card
    vertex takes the weights of the nearest vertex of the rest."""
    sub, keep, used = stripped
    if not rig.success:
        return rig
    v = np.asarray(mesh.vertices)
    W = np.zeros((len(v), rig.weights.shape[1]))
    W[keep] = rig.weights
    src = keep[used]                                   # kept vertices that belong to a triangle
    drop = np.setdiff1d(np.arange(len(v)), keep)
    nn = np.empty(len(drop), int)                      # nearest kept vertex (NumPy only, in blocks)
    for i in range(0, len(drop), 256):
        d = ((v[drop[i:i + 256], None] - v[src][None]) ** 2).sum(-1)
        nn[i:i + 256] = d.argmin(1)
    W[drop] = W[src[nn]]
    rig.weights = W[mesh.source_map]
    rig.notes = list(rig.notes) + [f"{len(drop)} vertices of fur or hair cards and small loose pieces (eyes, "
                                   "teeth...) left out of the fit; they take the weights of the nearest vertex"]
    return rig

def rig_mesh_best(mesh, skeletons, resolution=128, verbose=False, **kw):
    """Rigs with several templates and returns the best rig: the lowest
    residual among the variants without anatomical warnings (a foot far from
    the ground, a tail end far from the tip of the tail, a tail running along a
    leg); if all have them, the mildest (a short tail before a misplaced foot
    or a tail down a leg), then the lowest residual. A low residual can come from an
    anatomically wrong fit (e.g. a raised tail running up a stegosaurus' back
    plate), which those warnings catch.

    Meshes with more than SIMPLIFY_ABOVE triangles are fitted and weighted on
    a simplified copy (simplify="auto"; True always, False never).

    It is only a fair comparison between variants with the SAME joints (e.g.
    dog and dog_tailup, which only differ in the direction of the tail): with
    a different number of joints, the one with fewer joints has fewer
    penalties and almost always wins. The distance field is computed once."""
    names = {tuple(sk.names) for sk in skeletons}
    if len(names) > 1:
        raise ValueError("rig_mesh_best compares variants with the same joints")
    mesh, flipped = _outward(mesh)
    if flipped:
        best = rig_mesh_best(mesh, skeletons, resolution, verbose, **kw)
        best.notes = list(best.notes) + ["the mesh's triangles faced inwards: winding reversed"]
        return best
    simplify = kw.pop("simplify", "auto")
    if simplify and (simplify is True or len(mesh.triangles) > SIMPLIFY_ABOVE):
        small, cl = simplify_mesh(mesh)
        if verbose:
            print(f"heavy mesh: {len(mesh.triangles)} -> {len(small.triangles)} triangles")
        return _from_simplified(rig_mesh_best(small, skeletons, resolution, verbose, simplify=False, **kw), mesh, cl)
    seams = kw.pop("seams", False)
    if seams:
        best = rig_mesh_best(mesh, skeletons, resolution, verbose, **kw)
        return _smooth_rig_seams(best, mesh, 0.03 if seams is True else float(seams))
    stripped = _without_cards(mesh, kw.pop("cards", "auto"))
    if stripped is not None:
        if kw.get("sdf") is not None:
            raise ValueError("a precomputed field needs cards=False (it was made with the cards)")
        best = _with_cards(rig_mesh_best(stripped[0], skeletons, resolution, verbose, cards=False, **kw),
                           mesh, stripped)
        return _cards_or_not(best, lambda: rig_mesh_best(mesh, skeletons, resolution, verbose, cards=False, **kw))
    norm = Normalization.fit(mesh.vertices)
    v = norm.forward(mesh.vertices)
    sdf = kw.pop("sdf", None)
    if sdf is None:
        sdf = _make_field(v, mesh.triangles, resolution, kw.get("field", "auto"), kw.get("field_max_triangles", 20000))
    # Each variant is pruned with the best residual found so far: a branch that
    # cannot improve it is discarded (same result, less time). A rig with an
    # anatomical warning does not prune the others: it may be a wrong fit.
    rigs, best_res = [], kw.pop("residual_bound", 1.0)
    for sk in skeletons:
        r = rig_mesh(mesh, sk, resolution, sdf=sdf, verbose=verbose, residual_bound=best_res, **kw)
        rigs.append(r)
        if r.success and not _anatomy_warning(r):
            best_res = min(best_res, r.residual)
    ok = [r for r in rigs if r.success]
    if not ok:
        return rigs[0]
    best = min(ok, key=lambda r: (_anatomy_severity(r), r.residual))
    best.notes = list(best.notes) + ["template chosen by lowest residual (variants with anatomical warnings last, the milder ones first) among: " +
                                     ", ".join((f"{r.template} ({r.residual:.4f}, with warnings)" if _anatomy_warning(r)
                                                else f"{r.template} ({r.residual:.4f})") if r.success else
                                               f"{r.template} (discarded: does not improve)" if any("does not improve" in w or "improves the residual" in w for w in r.warnings)
                                               else f"{r.template} (failed)" for r in rigs)]
    return best


FOOT_WARNING = "is far from the ground"
TAIL_WARNING = "from the tip of the tail"
TAIL_LIMB_WARNING = "runs along a leg"


def _anatomy_warning(rig):
    """True if the rig has a warning about a misplaced foot or tail."""
    return _anatomy_severity(rig) > 0


def _anatomy_severity(rig):
    """2: a limb or tail in the wrong place (a foot far from the ground, a tail
    running along a leg); 1: only a tail that stops short of its tip; 0: none.
    Between variants that all have warnings, the milder one wins (a short tail
    is a far smaller error than a tail down a leg)."""
    if any(FOOT_WARNING in w or TAIL_LIMB_WARNING in w for w in rig.warnings):
        return 2
    return 1 if any(TAIL_WARNING in w for w in rig.warnings) else 0


def rig_mesh(mesh, skeleton, resolution=128, hints=None, verbose=False, sdf=None,
             search_order="template", field="auto", field_max_triangles=20000,
             search_time_limit=300.0, inflate="auto", residual_bound=1.0, symmetric="auto",
             extend_tails=True, cards="auto", seams=False):
    """Rigs a welded mesh (autorig.mesh.Mesh) with a template skeleton.

    inflate: δ by which the field is "inflated" for the discretization, or
    "auto" (default): no inflation and, if a foot ends up far from the ground
    or there is no solution (limbs thinner than 2τ), it retries with δ = 2τ
    and keeps the retry only if it solves the problem.
    field: "auto" (octree except for huge subdivided surfaces), "adaptive" or
    "grid". search_order: "template" (as the reference) or "dfs".
    symmetric: "auto" (default: if the mesh is mirror-symmetric, the rig is
    made symmetric), True (always) or False (never; the original method).
    extend_tails: the end of each tail reaches the end of the tail in the
    mesh (see tips.py); False keeps the original method's placement.
    cards: "auto" (default): open, sheet-like pieces (fur or hair cards) and
    small loose pieces next to a main body (eyes, teeth, tongue) are left out
    of the fit and take the weights of the nearest vertex (see
    mesh.card_vertices, mesh.small_piece_vertices); False uses the whole mesh,
    as the original method; or a boolean mask over mesh.vertices of the
    pieces to leave out.
    seams: True smooths the weights where separate pieces touch (see
    seams.py), for models built from segments or subdivision cages whose
    pieces would open gaps; a number sets the radius as a fraction of the
    model's size (default 0.03)."""
    if seams:
        rig = rig_mesh(mesh, skeleton, resolution, hints, verbose, sdf, search_order, field,
                       field_max_triangles, search_time_limit, inflate, residual_bound, symmetric,
                       extend_tails, cards)
        return _smooth_rig_seams(rig, mesh, 0.03 if seams is True else float(seams))
    stripped = None if sdf is not None else _without_cards(mesh, cards)
    if stripped is not None:
        rig = rig_mesh(stripped[0], skeleton, resolution, hints, verbose, None, search_order, field,
                       field_max_triangles, search_time_limit, inflate, residual_bound, symmetric,
                       extend_tails, cards=False)
        return _cards_or_not(_with_cards(rig, mesh, stripped),
                             lambda: rig_mesh(mesh, skeleton, resolution, hints, verbose, None, search_order, field,
                                              field_max_triangles, search_time_limit, inflate, residual_bound,
                                              symmetric, extend_tails, cards=False))
    from . import constants as C
    kw = dict(resolution=resolution, hints=hints, verbose=verbose, search_order=search_order, field=field,
              field_max_triangles=field_max_triangles, search_time_limit=search_time_limit,
              residual_bound=residual_bound, symmetric=symmetric, extend_tails=extend_tails)
    if inflate != "auto":
        return _rig_once(mesh, skeleton, sdf=sdf, inflate=float(inflate), **kw)
    holder = []
    # The first, uninflated try gets a short search: when thin limbs break the graph the search
    # can only time out (300 s), and the inflated field usually solves it in a few seconds. If
    # both fail, the uninflated search is run again with the full time limit.
    first_kw = dict(kw, search_time_limit=min(search_time_limit, FIRST_SEARCH_LIMIT))
    first = _rig_once(mesh, skeleton, sdf=sdf, inflate=0.0, sdf_out=holder, **first_kw)
    thin = (not first.success) or any(FOOT_WARNING in w for w in first.warnings)
    if not thin:
        return first
    delta = 2 * C.TAU
    field = holder[0] if holder else sdf
    second = _rig_once(mesh, skeleton, sdf=field, inflate=delta, **kw)
    fixed = second.success and not any(FOOT_WARNING in w for w in second.warnings)
    if fixed:
        second.notes = list(second.notes) + [f"thin limbs: discretization with the field inflated by {delta} "
                                             "(without inflation, a foot was far from the ground or there was no solution)"]
        return second
    if not first.success and search_time_limit > FIRST_SEARCH_LIMIT:
        first = _rig_once(mesh, skeleton, sdf=field, inflate=0.0, **kw)
    return first


def _outward(mesh):
    """(mesh, flipped): a mesh whose triangles face inwards (negative enclosed volume: some
    exporters flip the winding) gets its triangles reversed; the winding-number field would
    otherwise see no inside at all and the fit would find no body."""
    from .mesh import Mesh
    v = np.asarray(mesh.vertices, float)
    t = np.asarray(mesh.triangles)
    a = v[t]
    vol = np.einsum("ij,ij->i", a[:, 0], np.cross(a[:, 1], a[:, 2])).sum() / 6.0
    if vol >= 0:
        return mesh, False
    m = Mesh(v, t[:, ::-1].copy())
    if hasattr(mesh, "source_map"):
        m.source_map = mesh.source_map
    return m, True


FIRST_SEARCH_LIMIT = 20.0   # s, first (uninflated) embedding search in rig_mesh


TAIL_EXTENDED_FLAG = 15.0   # % of the model's size


def _tail_too_short(rig):
    """True if the tail end had to be moved far along the mesh: the template's
    tail is too short for this model (e.g. horse_alex's tail base on a horse
    with a long hanging tail)."""
    import re
    for n in rig.notes:
        m = re.search(r"extended ([0-9.]+) % of the model's size to the end of the tail", n)
        if m and float(m.group(1)) > TAIL_EXTENDED_FLAG:
            return True
    return False


def rig_mesh_any(mesh, groups, verbose=False, tolerance=0.15, **kw):
    """Best rig among templates with different joints (own design).

    groups: lists of template names; the templates of each list must have the
    same joints and are compared by rig_mesh_best as usual. Between lists:
    fewer and milder anatomical warnings first (a tail that had to be
    stretched more than TAIL_EXTENDED_FLAG % counts as a mild one), then, among
    the rigs whose residual is within `tolerance` of the lowest, the template
    with more joints (it fits as well and can do more: a hanging tail, a neck
    joint). Templates of other families (a dog's on a horse) fit clearly worse,
    which is how a tall dog is told from a horse."""
    from .skeleton import find_template, load_template
    mesh, flipped = _outward(mesh)
    heavy = len(mesh.triangles) > SIMPLIFY_ABOVE
    if heavy and kw.get("simplify", "auto"):
        # simplify once for all the families, then carry the result back
        small, cl = simplify_mesh(mesh)
        best = rig_mesh_any(small, groups, verbose, tolerance, **dict(kw, simplify=False))
        best = _from_simplified(best, mesh, cl)
        if flipped:
            best.notes = list(best.notes) + ["the mesh's triangles faced inwards: winding reversed"]
        return best
    # cards and small pieces are taken out once, and one distance field serves all the families
    stripped = None if "sdf" in kw else _without_cards(mesh, kw.get("cards", "auto"))

    def fit_all(work, fit_kw):
        if "sdf" not in fit_kw:
            v = Normalization.fit(work.vertices).forward(work.vertices)
            fit_kw["sdf"] = _make_field(v, work.triangles, kw.get("resolution", 128), kw.get("field", "auto"),
                                        kw.get("field_max_triangles", 20000))
        # A family can only win if its residual is within `tolerance` of the best clean one so far
        # (one without anatomical warnings): later families are searched with that bound, so a
        # family that clearly does not fit fails fast instead of being fitted in full.
        bound = fit_kw.pop("residual_bound", 1.0)
        rigs, family, last = [], {}, None
        for names in groups:
            r = rig_mesh_best(work, [load_template(find_template(n)) for n in names], verbose=verbose,
                              residual_bound=bound, **fit_kw)
            last = r
            if r.success:
                rigs.append(r)
                family[id(r)] = names
                if _anatomy_severity(r) == 0 and not _tail_too_short(r):
                    bound = min(bound, r.residual * (1 + tolerance))
            elif verbose:
                print(f"  {'/'.join(names)}: no solution")
        return rigs, family, last

    rigs, family, last = fit_all(stripped[0] if stripped is not None else mesh,
                                 dict(kw, cards=False) if stripped is not None else dict(kw))
    if not rigs and stripped is not None:
        # no family fits without the cards (pieces joined by open strips, as "Alex"): whole mesh
        rigs, family, last = fit_all(mesh, dict(kw, cards=False))
        stripped = None
    if not rigs:
        return last
    best = choose_among_families(rigs, tolerance)
    if stripped is not None:
        # as rig_mesh_best does: weights back onto the cards, and the whole mesh tried for the
        # winning family only if the fit without the cards was worse
        names = family[id(best)]
        best = _cards_or_not(_with_cards(best, mesh, stripped),
                             lambda: rig_mesh_best(mesh, [load_template(find_template(n)) for n in names],
                                                   verbose=verbose, **dict(kw, cards=False)))
    if flipped:
        best.notes = list(best.notes) + ["the mesh's triangles faced inwards: winding reversed"]
    return best


def choose_among_families(rigs, tolerance=0.15):
    """The ranking of rig_mesh_any, on finished rigs (given in the order of the families:
    the expected family first). Fewer and milder anatomical warnings first; then, among the
    rigs within `tolerance` of the lowest residual, the earliest family. A tail that had to be
    stretched far counts as a mild warning only if a template with a longer tail fitted
    without warnings (horse_alex's tail base against horse_alex_tail on a long-tailed horse)."""
    tails = {id(r): sum(1 for n in r.names if n.startswith("tail")) for r in rigs}
    clean_tails = [tails[id(r)] for r in rigs if _anatomy_severity(r) == 0]

    def sev(r):
        short = _tail_too_short(r) and any(t > tails[id(r)] for t in clean_tails)
        return max(_anatomy_severity(r), 1 if short else 0)
    s0 = min(sev(r) for r in rigs)
    ok = [r for r in rigs if sev(r) == s0]
    rmin = min(r.residual for r in ok)
    close = [r for r in ok if r.residual <= rmin * (1 + tolerance)]
    best = close[0]
    summary = ", ".join(f"{r.template} ({r.residual:.4f}{', with warnings' if sev(r) else ''})" for r in rigs)
    best.notes = list(best.notes) + [f"template chosen among families: {summary}"]
    return best


SIMPLIFY_ABOVE = 100_000    # triangles
SIMPLIFY_TO = 60_000


def simplify_mesh(mesh, target_triangles=SIMPLIFY_TO):
    """Vertex clustering with quadric representatives (own design after the
    published out-of-core idea: the cells of a grid sized to give about
    target_triangles are merged, and each merged vertex goes where the planes
    of the triangles around it meet best, not to their average; NumPy only).
    Averaging pulls curved surfaces inwards and rounds edges; the quadric point
    keeps them. Returns (simplified Mesh, cluster of each welded vertex)."""
    from .mesh import Mesh
    v = np.asarray(mesh.vertices, float)
    t = np.asarray(mesh.triangles)
    size = np.ptp(v, axis=0).max()
    cell = size / 400
    for _ in range(60):
        key = np.floor((v - v.min(0)) / cell).astype(np.int64)
        _, cl = np.unique(key, axis=0, return_inverse=True)
        cl = cl.ravel()
        tt = cl[t]
        tt = tt[(tt[:, 0] != tt[:, 1]) & (tt[:, 1] != tt[:, 2]) & (tt[:, 0] != tt[:, 2])]
        tt = np.unique(np.sort(tt, axis=1), axis=0) if len(tt) else tt
        if len(tt) <= target_triangles * 1.15:
            break
        cell *= 1.12
    n = cl.max() + 1
    cnt = np.bincount(cl, minlength=n)
    mean = np.stack([np.bincount(cl, weights=v[:, k], minlength=n) for k in range(3)], 1) / np.maximum(cnt, 1)[:, None]
    from .mesh import quadric_positions
    pos = quadric_positions(v, t, cl, mean, cell)
    # keep the winding of one original triangle per merged triangle
    tt = cl[t]
    tt = tt[(tt[:, 0] != tt[:, 1]) & (tt[:, 1] != tt[:, 2]) & (tt[:, 0] != tt[:, 2])]
    _, first = np.unique(np.sort(tt, axis=1), axis=0, return_index=True)
    return Mesh(pos, tt[np.sort(first)]), cl


def _from_simplified(rig, mesh, cl):
    """Rig of the simplified mesh -> rig of the full mesh: each vertex takes the
    weights of its cluster."""
    if not rig.success:
        return rig
    W = rig.weights[cl]
    # each vertex starts with the weights of its merged vertex, then two rounds of averaging with its
    # neighbours on the full mesh smooth the steps between clusters (along the surface, so two legs
    # that touch do not mix)
    t = np.asarray(mesh.triangles)
    nv = len(W)
    i = np.concatenate([t[:, 0], t[:, 1], t[:, 2], t[:, 1], t[:, 2], t[:, 0]])
    j = np.concatenate([t[:, 1], t[:, 2], t[:, 0], t[:, 0], t[:, 1], t[:, 2]])
    deg = np.bincount(i, minlength=nv).astype(float)
    for _ in range(2):
        acc = np.zeros_like(W)
        np.add.at(acc, i, W[j])
        W = 0.5 * W + 0.5 * acc / np.maximum(deg, 1)[:, None]
    rig.weights = W[mesh.source_map]
    rig.notes = list(rig.notes) + [f"heavy mesh ({len(mesh.triangles)} triangles): fitted and weighted on a "
                                   f"simplified copy; weights carried back to every vertex and smoothed"]
    return rig
