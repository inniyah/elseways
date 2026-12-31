# autorig — Guide

Automatic rigging, skinning, animation transfer and keyframe editing for 3D
characters, in plain Python and NumPy.

*Last reviewed on 21-11-2026, for package v29. The API reference (section 11)
was checked against the code's signatures, and every code example in this
guide was run on a clean copy of the package.*

For a hands-on guide to using the API in a game (loading, rigging,
modifying and saving rigs, posing, sampling and blending animations, GPU
skinning, exporting), see **`INTEGRATION.md`**.

This guide is for anyone joining the project or using it: it explains the
ideas behind it, how the automatic rigging works step by step, the file
formats, the Python API, the viewer and the keyframe editor, and what has
been validated and what has not. You do not need prior knowledge of rigging;
section 2 introduces every term the rest of the guide uses.

---

## Contents

1. [What autorig is](#1-what-autorig-is)
2. [Key concepts](#2-key-concepts)
3. [Quick start](#3-quick-start)
4. [How automatic rigging works](#4-how-automatic-rigging-works)
5. [Templates](#5-templates)
6. [Using a rig at runtime: posing and skinning](#6-using-a-rig-at-runtime-posing-and-skinning)
7. [Animation data and transfer (retargeting)](#7-animation-data-and-transfer-retargeting)
8. [Keyframe clips](#8-keyframe-clips)
9. [The viewer](#9-the-viewer)
10. [The keyframe editor](#10-the-keyframe-editor)
11. [API reference](#11-api-reference)
12. [Tools and tests](#12-tools-and-tests)
13. [Project layout](#13-project-layout)
14. [Validation, accuracy and performance](#14-validation-accuracy-and-performance)
15. [Limitations and known issues](#15-limitations-and-known-issues)
16. [Troubleshooting](#16-troubleshooting)

---

## 1. What autorig is

Given a 3D model (a closed-ish triangle mesh such as an OBJ) and a
**template skeleton** ("a humanoid", "a dog", "a horse"…), autorig:

1. **fits the skeleton inside the model** — it decides where the hips,
   knees, elbows, neck… of *this particular* model are;
2. **computes skinning weights** — how much each bone moves each vertex of
   the surface;
3. lets you **animate** the result: pose it joint by joint, play motion
   capture or game animations made for other skeletons, or write your own
   keyframe clips — also interactively, in a viewer with a keyframe editor
   and inverse kinematics.

It is a clean-room reimplementation of the method published by Ilya Baran
and Jovan Popović, *Automatic Rigging and Animation of 3D Characters*
(SIGGRAPH 2007), known through its reference program *Pinocchio*. It was
written from a functional specification, without looking at Pinocchio's
source code (section 16 explains the process), and then extended well beyond
the paper: own templates validated against hand-made rigs, dual-quaternion
skinning, animation transfer, keyframe clips, a GPU viewer and an editor.

Design principles:

- **Core in NumPy only.** No compiled extensions, no GPU requirement for
  rigging. PyYAML is optional (a small built-in reader handles templates and
  clips). PySide6 and PyOpenGL are only needed for the viewer.
- **Every step is inspectable.** Each stage has a preview tool and a test;
  every rig carries notes and warnings explaining what was done.
- **Measured, not assumed.** Templates and features are validated against
  hand-made rigs by other artists, with the numbers kept in
  `RESULTADOS_VALIDACION.md`.

---

## 2. Key concepts

**Mesh.** The surface of the model: vertices (3D points) and triangles.
autorig expects models with **+Y up, facing +Z**. Models must be roughly
closed (watertight) or made of closed pieces; small holes and overlapping
pieces are handled (section 4.2).

**Skeleton, joint, bone.** A skeleton is a tree of **joints** (points). Each
joint except the root has a parent; the segment from a parent to its child is
a **bone**. In autorig a bone is named after the joint it ends at: bone
`lknee` goes from `lthigh` (the hip) to `lknee`.

**Side convention.** Joint names starting with `l` are on the **−X** side,
and names starting with `r` are their mirror images on +X. With the character
facing +Z (and +Y up), −X is the character's anatomical *right*: `l` means
"left as seen by someone looking at the character's front", a convention
inherited from the original templates. Keep it in mind when matching with
other rigs: for example, Quaternius' `hand_l` corresponds to autorig's
`rhand`. Retargeting matches joints by position and side, never by name, so
it is not affected.

**Template.** A generic skeleton for a kind of creature, in a normalized space
(about [−1, 1]). Only its *proportions and directions* matter; autorig scales
and fits it to each model. Templates are YAML files (section 5).

**Rest pose.** The pose the model was modeled in (arms in "T" or "A", legs
straight…). Rotations are always expressed **relative to the rest pose**: a
rotation of 0° means "as modeled".

**Rig.** The result of rigging: joint positions inside this model, the
parent of each joint, the bones, and the skinning weights.

**Skinning weights / influences.** For each vertex, a weight per bone saying
how much that bone moves it (weights sum to 1). Games usually keep the **4
largest influences** per vertex.

**Forward kinematics (FK).** Turning per-joint rotations into world
transforms: each joint rotates about itself, and children inherit their
parents' transforms. autorig's convention (the BVH convention): a rotation of
joint *j* is a rotation **about the joint's rest position, relative to the
rest pose, composed from parent to child**. With no rotations, every
transform is the identity and the model is in its rest pose.

**Skinning methods.**
- **LBS** (linear blend skinning): each vertex moves with the weighted
  average of its bones' matrices. Fast and standard, but twisting a joint
  pinches the surface (the "candy-wrapper" effect).
- **DQS** (dual-quaternion skinning, Kavan et al. 2007/2008): blends
  rigid motions instead of matrices; keeps volume in twists, but can bulge
  slightly in strong bends.
- **Mix**: the average of both.

**Motion.** A sampled animation: per frame, a rotation for every joint plus
a root translation, on a given skeleton (`bvh.Motion`). BVH files and glTF
animations are read into this form.

**Retargeting (animation transfer).** Playing a motion made for one skeleton
(say, a 65-joint Unreal-style rig) on another (an autorig humanoid with 21
joints): find which joints correspond, and translate the rotations.

**Keyframe clip.** An animation described by a few **keys** per joint
(time, rotation) and an interpolation rule, instead of a value per frame.
Editable by hand (YAML) or in the viewer.

**Inverse kinematics (IK).** The opposite of FK: you say where the hand
should be, and the shoulder and elbow rotations are computed for you.

**Signed distance field (SDF, φ).** A function giving, for any point in
space, its distance to the surface — negative inside, positive outside. It
is the main tool autorig uses to "see" the inside of the model.

**Medial surface / medial axis.** The "skeleton of the shape": points inside
the body that are equally far from two or more sides of the surface (the
centerline of an arm, the mid-plane of a flat tail…). Bones should run along
it.

---

## 3. Quick start

### Run it without installing anything

autorig runs straight from its folder. Only NumPy is required for rigging.

```
cd autorig
python3 run.py              # checks dependencies, then opens the viewer with models/male.obj
python3 run.py tests        # quick tests (< 1 minute)
python3 run.py rig models/wolf.obj dog     # rig without the viewer; saves the rig next to the model
```

`run.py` accepts `--lang en|es` for the interface language. If something is missing,
`run.py` prints the exact command to install it
**into the project's `_deps/` folder** (no virtual environment, nothing
installed system-wide; delete `_deps/` to remove it). On Debian it also
proposes the system packages when they exist (section 17).

### Rig a model from Python

```python
from autorig import load_obj, weld, rig_mesh_best
from autorig.skeleton import load_template, find_template

v, t = load_obj("models/male.obj")
templates = [load_template(find_template(n)) for n in ("humanoid", "humanoid_t")]
rig = rig_mesh_best(weld(v, t), templates)        # picks the arm variant (A or T pose) that fits best

print(rig.success, rig.template, rig.residual)
for note in rig.warnings + rig.notes:
    print("-", note)
rig.save("models/male")       # -> models/male.yaml and models/male_weights.npz
```

### Command line

```
python3 -m autorig models/male.obj templates/humanoid.yaml output/male [--resolution 128]
python3 -m autorig.viewer models/quaternius/superhero_female.obj
```

---

## 4. How automatic rigging works

The whole process is `pipeline.rig_mesh(mesh, skeleton)`. This section walks
through it in plain terms. Typical times are for a ~1,500-triangle character
on one CPU core.

```
mesh ──► 1 normalize ──► 2 distance field ──► 3 medial graph
                                                    │
template ──► reduced skeleton ──► 4 discrete embedding (search)
                                                    │
                     5 chain splitting + continuous refinement
                                                    │
                     6 landmark snaps (neck, knees, elbows)
                                                    │
                     7 skinning weights (heat diffusion) ──► Rig
```

### 4.1 Load and normalize

The OBJ is read (`load_obj`), duplicate vertices are merged (`weld`) so the
surface is connected, and the model is scaled into a cube: its largest side
becomes 0.9 units, centred at 0.5 (`Normalization`). Every tolerance below
is expressed in these normalized units. `diagnose(mesh)` reports holes,
non-manifold edges and the number of separate pieces.

### 4.2 Signed distance field — "what is inside"

autorig needs to know, for any point, how deep inside the body it is.

- **Distance**: exact distance to the nearest triangle.
- **Sign** (inside or outside): computed with the **generalized winding
  number** (Jacobson et al. 2013), which tolerates holes and overlapping
  pieces — common in game models (eyes, hair, armour as separate meshes).
- **Buried surface**: where pieces overlap (a head inside a helmet), the
  parts of the surface that are inside another piece are ignored, so they do
  not create false "walls" inside the body.

Two representations:

- **Adaptive octree** (default): cells are subdivided until trilinear
  interpolation matches the exact distance within **τ = 0.003**, checked at
  19 points per cell, between depths 4 and 9. Accurate and compact.
- **Uniform 128³ grid**: used automatically for models whose cleaned-up
  surface has more than 20,000 triangles (many overlapping pieces), where it
  is faster.

Robustness extras (own design, see section 16):

- **High-poly models**: above 20,000 triangles, the field is computed on a
  simplified copy (vertex clustering); weights are still computed on the full
  mesh. Mean shape deviation on a 72,000-triangle dog: 0.0018 (below τ).
- **Thin limbs** (`inflate="auto"`): parts thinner than 2τ never enter the
  graph below, so a thin leg "ends" above the ground. If a foot ends up far
  from the floor (or no solution is found), autorig retries with the field
  "inflated" by 2τ — everything looks thicker, while the medial surface does
  not move — and keeps the retry only if it fixes the problem.
- **Fur and hair cards** (`cards="auto"`): open, sheet-like pieces have no
  inside, so in the field they are thin walls that bend the medial graph. A
  piece (connected component) is a card when at least 20 % of its edges are
  boundary edges (a closed body part has almost none: 0.3 % on the German
  shepherd's body, 9 % on its eyes; its fur strips, 43 %). Cards are left out
  of the field, the graph and the fit, and each card vertex takes the weights
  of the nearest vertex of the rest. Nothing is left out if the rest of the
  model would shrink below 80 % of its size in some direction (then the planes
  are a real part of it, e.g. wings). On the shepherd (17,116 vertices, 3,126
  of fur cards): with the cards, the tail went down a hind leg (residual
  0.099 with `dog`); without them, `dog_tailup` with no warnings (0.085) and a
  symmetric rig. None of the other test models has cards.
- **Small loose pieces** (same option): when one piece spans at least 90 % of
  the model's diagonal (a body), separate pieces below 15 % of it — eyes,
  teeth, tongue — are also left out of the fit and follow the nearest vertex.
  They hold no bones, but an open mouth full of teeth widens the head where
  the jaws part: on the shepherd it pulled the head joint 11 % of the model's
  height down. Models made of many similar pieces (the jointed mannequin) are
  left alone. Shepherd with both: `dog_tailup` 0.0726 (the rig made by hand
  without fur and mouth: 0.0725), head in place. Quaternius superheroes
  (eyes and teeth apart): joints move at most 0.4 %, same residual.
  `cards=False` keeps the original method; a boolean mask over
  `mesh.vertices` chooses the pieces.
- **Fallback**: when pieces are left out, the whole mesh is rigged too, and
  its rig is kept if the one without the pieces failed or has worse
  anatomical warnings (a note says so). The "Alex" horse (waylow) needs it:
  its legs are chains of separate closed pieces joined by small open strips,
  and without the strips there was no embedding. Models with cards or small
  pieces take twice as long.

### 4.3 Medial graph — "where bones can go"

1. **Medial points**: grid cell faces where the direction of the distance
   gradient changes sharply (≥ 90°) — that is where two sides of the surface
   meet in the middle. Only points at least 2τ deep are kept.
2. **Sphere packing**: from the deepest medial point to the shallowest, place
   spheres of radius equal to the depth, skipping points already inside a
   sphere; at most 1,000 spheres. Their centres are the **graph vertices**.
3. **Edges**: two vertices are connected if their spheres intersect, or if
   the straight segment between them is a Gabriel edge that stays well
   inside the body.
4. **All shortest paths** between vertices (Floyd–Warshall); only the
   largest connected component is kept.

The result is a graph of a few hundred vertices running through the inside
of the model: the possible places for joints.

### 4.4 Reduced skeleton

Joints with exactly one parent and one child (a knee, an elbow) are
"in the middle of a chain". The search below only places the others —
the root, branching joints (hips, chest) and end joints (head, hands,
feet) — the **reduced skeleton**. For a humanoid that is 7 joints instead of
21. Chains of intermediate joints are placed later (4.6).

### 4.5 Discrete embedding — "which graph vertex is the hips?"

Each reduced joint is assigned to a graph vertex. The best assignment
minimizes a sum of nine **penalties** (weighted; weights from the
specification's Annex A):

| | Penalizes | Intuition |
|---|---|---|
| b1 | chain length | a chain much shorter or longer than in the template |
| b2 | relative orientation | a bone pointing the wrong way relative to its parent or siblings |
| b3 | asymmetry | left and right limbs of very different length |
| b4 | shared vertices | two chains using the same part of the graph |
| b5 | feet | feet far from the ground |
| b6 | zero-length chains | two joints on the same vertex |
| b7 | bone orientation | the bones of the chain pointing away from the template's |
| b8 | end in mid-limb | an end joint (hand) placed in the middle of a limb |
| b9 | far in the skeleton, close in the graph | e.g. a hand placed touching the hip |

Some combinations are forbidden outright (infinite penalty). The search is
**best-first with lower bounds** (A*-like): joints are placed one at a time
(in template order); partial assignments whose cost plus an optimistic
estimate of the rest exceeds a bound are discarded. The bound starts at 1
(the specification's threshold); `rig_mesh_best` tightens it with the best
residual found so far for other template variants, so a variant that cannot
win is discarded in well under a second.

The final cost is the **residual**: lower is a better fit. Residuals are only
comparable between templates with the **same joints** (variants), which is
why `rig_mesh_best` refuses to compare different families.

### 4.6 Chain splitting and continuous refinement

The intermediate joints of each chain are placed along the graph path
between its two reduced joints, at the same length fractions as in the
template. Then all joints are moved continuously to minimize an energy with
four terms per bone:

- **fit** (weight 15,000): bone sample points should stay deep inside the
  body, near the medial surface;
- **length** (0.25): bones should keep the template's proportions;
- **orientation** (2): bones should point like the template's;
- **asymmetry** (1): mirrored bones should have similar lengths.

Gradient descent with an analytic gradient and a doubling line search, 10
rounds.

### 4.7 Landmark snaps (own design)

Templates can ask for extra placement on intermediate joints:

- `snap: narrowing` — move the joint to the clearly thinnest cross-section
  between its parent and child. Used for the **neck**, so the head pivots
  where the neck is, not inside the skull. Validated: 0.4–3.6% from the
  artists' head joint on four hand-made human rigs.
- `snap: bend` — if the limb is visibly bent (a two-segment polyline fits the
  limb's centerline much better than a straight line, the bend is at least
  15°, and there is only one bend), move the joint to the bend. Used for
  knees and elbows; it abstains when unsure, and the rig notes say why.

### 4.7b Symmetric models get symmetric rigs (own design)

The method only penalizes asymmetry softly, and its sphere graph is not
exactly symmetric even for a perfectly symmetric mesh (the field's cells and
the packing order are not), so the intermediate joints of the two legs could
end up at different heights — on Quaternius' female character the knees
were 4.4 % of the height apart and the spine leaned to one side.

If the mesh is mirror-symmetric (checked with the distance field: the
mirrored vertices must land on the surface — median |φ| ≤ τ, 95th percentile
≤ 2τ), every left/right pair of joints takes the average of its two
positions (one mirrored) and every central joint is moved onto the plane of
symmetry, before the weights are computed. A change that would put a joint
outside the body is not applied. Models that are not symmetric (an arm
raised, a weapon in one hand, a slightly asymmetric pose) are left as the
method placed them. `rig_mesh(..., symmetric=False)` gives the original
behaviour.

Validation against artists' rigs (% of height or size; mean / max):

| Model | Without | With symmetrization |
|---|---|---|
| Quaternius female, legs | 2.5 / 3.5 | **1.8 / 2.2** |
| Quaternius male, legs | 2.0 / 3.0 | 2.0 / **2.4** |
| Horses (3 rigs), legs | 4.01, 5.69, 3.89 | 4.06, 5.55, 3.89 |
| Dogs (leave-one-out), legs | 2.87, 2.28, 7.37 | 2.87, 2.28, 7.31 |

(Two of the dogs and one horse are not symmetric enough and are left
untouched.)

### 4.7c Tail ends reach the tip of the tail (own design)

Nothing in the method pulls the end of a tail to the tip of the mesh: the
penalties only ask the chain for the template's length, so a long tail could
end two thirds of the way (on `models/wolf.obj`, 8.8 % of the model's size
short). After the discrete search, the tail's end joint is moved along the
sphere graph to the farthest vertex *beyond* it — farther from the tail's
base, with a path through the current end at most a few sphere radii longer
than the shortest one — and the tail's intermediate joints are spread again
along the graph path with the template's proportions, following the tail's
curves. A leg is never beyond the tail's end (the shortest path from the hips
to it does not go through the tail); as extra safeguards the extension keeps
a direction close to the chain's and does not cross much wider spheres.
`rig_mesh(..., extend_tails=False)` keeps the original placement.

**Measure and warning.** The *tail gap* is the distance from the tail's end
joint to the farthest vertex dominated by its last bone (if the chain stops
short, the rest of the tail still belongs to that bone). Well-placed tails
measured 1.6–5.1 % of the model's size; above 7 % the rig gets a warning
("the end of the tail … is … from the tip of the tail").

**Choosing variants.** A low residual can come from an anatomically wrong
fit: on a stegosaurus, the raised-tail variant ran its tail up a back plate
(gap 40 %) with a lower residual than the correct one. `rig_mesh_best`
therefore ranks variants with anatomical warnings (a foot far from the
ground, a tail end far from the tip, a tail running along a leg) after those
without, and a variant with such a warning does not prune the search of the
others. When every variant has one, the mildest wins: a tail that stops short
of its tip before a misplaced foot or a tail down a leg.

**Tail down a leg.** On a German shepherd (Sketchfab, CC-BY 4.0) the
hanging-tail variant ran its tail chain down a hind leg. The tail gap did not
notice, because the end of "its" region was the end of the leg. A tail bone
(after the first one) that passes within 3 % of the model's size of the lower
part of a leg — from the knee or elbow down — now gets a warning ("the tail …
runs along a leg …"). A real tail hangs between the legs, at least half a
leg's width away; the dogs, horses and the hippo used in validation stay far
from that limit. The check also caught `models/auroch_bull.obj` with the
`dog` family (its tail hangs right behind the hind legs; neither dog variant
fits it, and `quad` is the right template for it).

| Model | Tail gap before | After |
|---|---|---|
| `models/wolf.obj` (dog) | 8.8 % | **3.7 %** |
| Stegosaurus (dog variants) | 39.6 % (raised-tail variant) | **2.6 %** (hanging-tail variant chosen) |
| Horse, crocodile, two theropods | 1.6–3.2 % | unchanged |
| Three dogs with artists' rigs (Jack Russell, wolf, ghese) | tail end 1.1–3.1 % from the artist's | unchanged |

### 4.8 Skinning weights — heat diffusion

For each bone *i*, the weights *wⁱ* over the surface solve

```
(−Δ + H) wⁱ = H pⁱ
```

where Δ is the surface Laplacian (cotangent formula), *H* at each vertex is
`1/d²` with *d* the distance to the nearest bone **visible from inside the
body** (a straight segment from the vertex to the bone that does not leave
the body), and *pⁱ* is 1 where bone *i* is that nearest bone, 0 otherwise.
Intuitively: each bone "heats" the surface near it, and heat spreads
smoothly; this gives smooth transitions at joints and keeps an arm from
pulling the torso it touches. All bones are solved at once with a
preconditioned conjugate gradient in NumPy.

### 4.9 Output

`rig_mesh` returns a `Rig`:

| Field | Meaning |
|---|---|
| `names`, `parents`, `joints` | joint names, parent indices (−1 at the root), positions in the model's own coordinates |
| `bones` | for each bone, the joint where it ends (it starts at that joint's parent) |
| `weights` | (n_vertices, n_bones), in the original OBJ vertex order |
| `success`, `residual`, `template` | outcome |
| `warnings`, `notes`, `timings` | explanations (feet far from the ground, snaps applied or not, variant chosen…), in English |

`Rig.save(prefix)` writes `prefix.yaml` (readable summary: template,
residual, joints, bones) and `prefix_weights.npz` with `names`, `parents`,
`joints`, `bones`, `frames` (a local axis system per joint, Y towards the
main child), `inverse_bind` (4×4 inverse bind matrices for engines),
`influence_bones` and `influence_weights` (the 4 largest per vertex,
renormalized).

---

## 5. Templates

### 5.1 Format

```yaml
name: humanoid
description: "Humanoid with neck and wrists, arms at 45 degrees (A-pose)."
# Template space: roughly [-1, 1], +Y up, facing +Z.
joints:
  - {name: shoulders, position: [0.000, 0.000, 0.000], fat: true}
  - {name: back, parent: shoulders, position: [0.000, -0.322, 0.021]}
  - {name: hips, parent: back, position: [0.000, -0.476, -0.013], fat: true}
  - {name: neck, parent: shoulders, position: [0.000, 0.063, 0.019], snap: narrowing}
  - {name: head, parent: neck, position: [0.000, 0.252, 0.023], fat: true}
  - {name: lknee, parent: lthigh, position: [-0.088, -0.809, 0.006], mirror: rknee, snap: bend}
  - {name: lfoot, parent: lankle, position: [-0.088, -1.248, 0.090], mirror: rfoot, foot: true}
  # ...
```

Per joint:

| Key | Meaning |
|---|---|
| `name` | unique name |
| `parent` | parent's name (must appear earlier); omit for the root |
| `position` | position in template space |
| `mirror` | creates the right-side copy (X negated) with this name; its parent is the mirror of the parent |
| `fat` | the joint sits in a thick part (chest, hips, head): it must go on a large sphere. Only on reduced joints |
| `foot` | the joint should touch the ground. Only on reduced joints |
| `snap` | `narrowing` or `bend` (section 4.7). Only on intermediate joints |

Load with `load_template(find_template("humanoid"))`; `find_template`
searches `templates/` and `templates_lgpl/`.

### 5.2 Available templates

Own templates (`templates/`, no data from the reference program):

| Template | For | Designed from | Notes |
|---|---|---|---|
| `humanoid`, `humanoid_t` | people, humanoids | three CC0 Quaternius rigs | neck and wrists; arms at 45° (A-pose) or horizontal (T-pose) |
| `dog`, `dog_tailup` | dogs, wolves, similar quadrupeds | four CC0 / CC-BY dog and wolf rigs | hocks and elbows; tail hanging or raised |
| `horse_alex_tail` | horses whose tail hangs | `horse_alex` plus two tail joints and a neck-base joint by design | `tail`, `tailmid`, `taillow`, `tailend` hanging to the hocks, three bending parts so it can wave (`horse_alex` keeps only the base of the tail); `neckbase` raises or lowers the neck without moving the back |
| `horse_alex_neck` | horses with a short or raised tail | `horse_alex` plus the neck-base joint | `neckbase` as in `horse_alex_tail`, tail as in `horse_alex` |
| `dog_paws`, `dog_paws_tailup` | the same, when the paws must bend | `dog` / `dog_tailup` plus a paw joint by design | a joint at the base of the toes (`lhfetlock`, `lffetlock`, as in `horse_fetlock`); not validated against rigs |
| `horse_alex` | horses | the CC-BY "Alex" horse rig (waylow) | elbows, fetlocks, long neck |
| `theropod` | bipedal dinosaurs, large birds | general anatomy | not validated against rigs |

Pinocchio-derived templates (`templates_lgpl/`, LGPL-2.1, see section 16):
`human`, `kinect`, `quad`, `quad_tail`, `horse`, `reptile`, `centaur`, and
the derived `human_neck`, `kinect_neck`, `horse_fetlock`.

### 5.3 Variants

Some differences cannot be averaged into one template: arms in A or T pose,
a tail hanging or raised. For those there are **variants with exactly the
same joints**, and `rig_mesh_best` rigs with each and keeps the lowest
residual. In validation the residual always picked the right variant
(e.g. Jack Russell, raised tail: `dog_tailup` 0.012 vs `dog` 0.025).

**Paws.** `dog_paws` / `dog_paws_tailup` add a joint at the base of the toes
to each leg, so the toes stay flat on the ground while the leg rolls over
them and curl in the air (without it the foot moves as one rigid block from
the hock or carpus down). Its position is a design, not an average of rigs:
toes 0.25 of the metatarsus long in the hind legs and 0.55 of the pastern in
the front legs, 25° / 15° below the horizontal, as measured on a side-view
reference animation of a running dog. Clips written for `dog` do not drive
the new joints (the toes keep their rest pose). Group `dog_paws` in
`classify.GROUPS` and in the viewer; the automatic family is still `dog`.

### 5.4 Writing a new template

- Keep +Y up, facing +Z, left side at −X; put symmetric limbs on the left and
  use `mirror`.
- Proportions matter most; the overall size should be similar to the other
  templates (the chain-length penalty compares lengths): the design tools
  rescale to match an existing template's bounding box.
- Mark the thick reduced joints `fat`, the ground contacts `foot`.
- Validate against hand-made rigs, and design and validate with **different**
  rigs (see `tools/dog_design.py` and `tools/dog_eval.py` for a
  leave-one-out workflow).

---

## 6. Using a rig at runtime: posing and skinning

Load a saved rig (NumPy only):

```python
import numpy as np
from autorig import load_obj
from autorig.pipeline import load_rig_npz
from autorig.deform import forward_kinematics, bone_transforms, skin_method
from autorig.rotations import axis_angle

r = load_rig_npz("models/male_weights.npz")
names = [str(n) for n in r["names"]]
v, _ = load_obj("models/male.obj")

# Pose: bend the left elbow 70 degrees about the X axis.
R = {names.index("lelbow"): axis_angle([1, 0, 0], np.radians(70))}
M = forward_kinematics(r["joints"], r["parents"], R)          # (joints, 4, 4)
T = bone_transforms(M, r["parents"], r["bones"])              # one matrix per bone
posed = skin_method(v, r["influence_bones"], r["influence_weights"], T, "dqs")
```

- `forward_kinematics(rest, parents, local_rot, root_translation)` accepts a
  dict `{joint: 3×3}` or an array `(joints, 3, 3)`.
- A bone moves with the joint where it **starts**: `bone_transforms` picks
  the parent's matrix for each bone.
- `skin_method(..., method)`: `"lbs"`, `"dqs"` or `"mix"`. DQS and Mix
  require rigid transforms (rotation + translation), which is what autorig's
  FK produces; they raise `ValueError` otherwise.
- For engines that expect per-joint local axes and inverse bind matrices,
  the npz contains `frames` and `inverse_bind`; `frames.node_transforms`
  converts autorig rotations into node rotations in those axes.

Measured effect (left wrist of `male` twisted 170°): wrist thickness 72.6%
of the original with LBS, 100% with DQS, 85.6% with Mix.

---

## 7. Animation data and transfer (retargeting)

### 7.1 Reading animations

```python
from autorig.bvh import load_bvh, save_bvh
from autorig.gltf import GLTF

mot = load_bvh("animations/quaternius/in_place/Walk_Loop.bvh")   # bvh.Motion
g = GLTF("character.glb")
V, T = g.meshes()                          # mesh in bind pose
names, parents, positions, nodes = g.skeleton()
W = g.weights()                            # (vertices, joints) skinning weights
walk = g.motion("Walk_Loop", fps=30)       # glTF animation as a bvh.Motion
```

`bvh.Motion` holds `names`, `parents`, `rest`, `rotations` (frames, joints,
3, 3), `root_translation` (frames, 3) and `frame_time`;
`world_rotations()` and `positions()` give world data.

Readers for `.blend` (Blender 2.5 to 2.9x, without Blender) and binary FBX
are in `tools/` (section 12).

### 7.2 Transferring a motion to a rig

```python
from autorig.retarget import retarget
m = retarget(mot, r["joints"], r["parents"], names, mode="pose")
# m.rotations[f], m.root_translation[f]  ->  forward_kinematics(...)
```

How joints are matched (`match_skeletons`), without relying on names:

1. **Branching joints** (hips, chest) are matched by position, each axis
   normalized by the skeleton's own extent and the side axis centred on the
   root — so a T-pose source matches an A-pose target.
2. **End joints** (hands, feet, head, tail) are matched among the source's
   ends hanging from the corresponding branch, on the same side, with the
   most similar direction. If the source limb branches (a hand with
   fingers), the **longest** branch is taken (the middle finger, not the
   thumb).
3. Chains in between are matched by length fraction.

How each target bone is turned (`twist="chain"`, the default since v41.1):

- The last bone of a limb (hand, foot, head) ignores what the source has and
  the target lacks: a hand without fingers rotates with the source's wrist,
  not with a finger joint (curled fingers bent the whole hand).
- Branches of the trunk (hips, chest) keep the source's rotation as it is
  (rest alignment: identity). Both skeletons face +Z with +Y up.
- Along each limb the rest alignment is carried from bone to bone: each adds
  only the swing that makes its rest direction match the source's, so the
  whole limb has one twist, and the forearm doesn't twist against the upper
  arm when the rest poses differ (T-pose against arms down).

`twist="bone"` is the earlier method (each bone aligned alone, Kabsch at the
branches), which left the hips tilted and the hands bent.

Modes:

- `pose`: the target adopts the source's pose (bones point the same way in
  the world). For similar skeletons with different rest poses — e.g. a
  T-pose animation on an A-pose character.
- `delta`: the target keeps its own rest posture and receives each bone's
  change from the source's rest. For different anatomies — e.g. a human walk
  on a T-rex.

Root translation is scaled by the ratio of heights.

### 7.3 Included animations (Quaternius, CC0)

`animations/quaternius/`: the 43 animations of Quaternius' Universal
Animation Library as BVH, `in_place/` (in place) and
`root_motion/` (root motion: 10 of them move forward), an
`index.json` (duration, forward distance), and `clips_humanoid/` (section
8.5). The viewer offers them automatically for any biped rig.

---

## 8. Keyframe clips

### 8.1 Format

```yaml
name: wave
skeleton: humanoid          # optional: rotations are relative to this template's rest pose
duration: 2.4
loop: false
interpolation: cubic        # or linear
root_units: height          # root positions in character heights (scale with the character)
joints:
  lshoulder:
    - {t: 0.0, axis: [0, 0, 1], angle: 0}
    - {t: 0.5, axis: [0, 0, 1], angle: -125}
  lelbow:
    - {t: 0.0, quat: [1, 0, 0, 0]}                              # (w, x, y, z)
    - {t: 0.8, axis: [0, 1, 0], angle: 35, space: local}       # axes of the joint itself
root:
  - {t: 0.0, position: [0, 0, 0]}
```

- Keys as a quaternion (`quat`, w first) or axis + angle in degrees.
- `space: rest` (default): axes of the model in rest pose; `space: local`:
  the joint's own axes (Y along its main bone) — convenient for twists.
- Joints without keys stay at rest.

### 8.2 Interpolation

- `linear`: slerp between consecutive keys, always the short way round
  (no 360° spins).
- `cubic`: a **spherical cubic Bézier** per segment (evaluated with chained
  slerps), whose tangents are the angular velocities estimated from the
  neighbouring keys **weighted by the real time between keys** (non-uniform
  Catmull-Rom). Smooth through keys at any spacing. (An earlier version used
  Shoemake's squad, which assumes evenly spaced keys and produced speed
  jumps with irregular keys.)
- Root: Catmull-Rom on positions. In a **looping clip that moves forward**
  (a run cycle), the displacement accumulates every cycle and the curve does
  not try to come back to the start.

### 8.3 Reference skeleton

Rotations are relative to a rest pose. A clip written for `humanoid` (arms at
45°) played as-is on a T-pose rig would raise the arms 45° too much. When a
clip names its `skeleton`, `clip_motion_for_rig` samples it on that template
and transfers it to the target rig in `pose` mode, which corrects any rest
pose difference (measured: 2.7–4.6% of height from a direct transfer, versus
15–25% without the correction).

```python
from autorig.keyframes import load_clip, clip_motion_for_rig
clip = load_clip("animations/quaternius/clips_humanoid/Walk_Loop.yaml")
m = clip_motion_for_rig(clip, r["joints"], r["parents"], names, fps=30)
R, root = clip.pose(names, t=0.5, height=1.8)       # or sample one instant directly (same rest pose only)
```

### 8.4 Converting animations into editable clips

```
python3 tools/to_clip.py animation.bvh humanoid output.yaml [--tol 0.5]
python3 tools/to_clip.py character.glb humanoid folder/        # every animation in the file
```

The animation is transferred to the template and reduced to the fewest keys
such that no joint deviates more than `tol` degrees (measured with the same
cubic curve used for playback; the root within 0.003 heights). Keys are
written as axis + angle in degrees, readable and editable.
In Python: `keyframes.motion_to_clip(motion, tol_deg=0.5, ...)` and
`save_clip(path, clip_dict)`.

### 8.5 Included clips

`animations/quaternius/clips_humanoid/`: the 53 Quaternius animations
(43 in place, 10 moving) as clips for `humanoid`: 18% of the original values
kept as keys, maximum joint position error 0.53% of height (median), 1.31%
in the worst clip.

---

## 9. The viewer

```
python3 -m autorig.viewer [model] [-p group_or_template]
python3 run.py viewer models/quaternius/superhero_female.obj
python3 -m autorig.viewer model.obj -p dog --lang es
```

Requires PySide6 (the reduced `PySide6-Essentials` is enough) and PyOpenGL,
OpenGL 3.3.

What it does:

- **Open** an OBJ (rigged in the background with the chosen template group,
  or loaded instantly if a saved rig `<name>_weights.npz` sits next to it),
  or a glTF/GLB with its own rig and animations. Drag and drop works.
- **Template groups**: **automatic (by shape)**, the default, or `human` (A/T
  pose automatic), `dog` (dog / wolf, tail automatic), `horse`, `theropod`, or
  any single template. The automatic choice counts the legs (closed sections
  of the mesh cut by a horizontal plane at 12 % of its height) and looks at
  the posture (height / length): 2 legs and upright → human; 2 legs and
  horizontal → theropod; 4 legs → horse if long-legged, reptile if very low,
  dog otherwise (`autorig.classify.guess_family`). It is right for every
  test model; the rig's notes say what it chose and why.
- **While a model is being rigged**, playback pauses and a notice is shown
  over the view; opening another model meanwhile shows a message. On the command
  line, `-p` takes a group id, a template name or the beginning of a group's
  label.
- **Animations**: synthetic walk, example clips whose joints exist in the rig,
  the Quaternius library for bipeds, and "Load animation…" for BVH, YAML
  clips or glTF files (transferred in `pose` or `delta` mode).
- **Smooth playback**: poses are interpolated between the animation's frames
  (`runtime.sample`: slerp for rotations), so slow playback (0.25×, 0.5×)
  and fast screens show continuous motion instead of holding each frame.
- **Skinning on the GPU**: LBS, DQS or Mix. The CPU only computes the bone
  matrices and dual quaternions; a 36,000-vertex model costs about 1.4 ms of
  CPU per frame (versus ~25 ms for CPU skinning).
- **Colours**: plain, dominant bone, or the weight of one bone; **click a
  bone** to see its weights.
- Joint names (N), wireframe, floor, screenshots, "Save rig".
- **Interface language**: English or Spanish, chosen with `--lang`, the
  `AUTORIG_LANG` variable, the Language selector in the panel (remembered for
  the next start) or, by default, the system's language. Rig notes and
  warnings come from the library and are always in English.

Controls: left drag rotates the camera, right drag (or Shift) pans, wheel
zooms, F frames the model, Space plays/pauses.

**Views.** An axis indicator in the bottom-left corner shows X (red), Y
(green) and Z (blue) as seen from the camera; clicking an end looks along
that axis, and clicking it again looks from the opposite side; the selected
bone stays selected. With the 3D
view focused: **1** front (+Z), **3** side (+X), **7** top (+Y), with Ctrl
the opposite side; **5** switches between perspective and orthographic;
**4 / 6** and **8 / 2** turn the camera by one step. The panel's "View" box
has the same views as buttons, the step (15°, 30°, 45° or 90°) and "Snap
orbit", which makes the mouse rotation jump by whole steps. A label at the
top of the view shows the current view, projection and angles. Axis views
are useful with the editor: rotations and IK drags happen in the screen
plane, so a front view in orthographic projection gives an exact frontal
plane.

The panel shows the rig's residual, warnings and notes (variant chosen,
snaps applied, thin-limb retry…). It scrolls vertically when the window is
not tall enough for it.

---

## 10. The keyframe editor

Built into the viewer, panel "Keyframe editor".

### 10.1 Workflow

1. **New clip** or **Edit clip…** (e.g. a file from
   `clips_humanoid/`).
2. **Click a bone** to select the joint where it starts: the forearm selects
   the elbow, the head selects the neck.
3. **Drag from that bone** (or Ctrl + drag anywhere) to rotate the joint
   about the view axes; with **Shift**, twist it about its own bone.
4. With **Auto-key**, releasing the mouse sets a key at
   the current time. Move the time bar and repeat.
5. **Ctrl+S** saves the YAML clip.

Shortcuts: **K** set a key for the selected joint (hold its current pose),
**Shift+K** key the **whole pose** (every joint at once, one undo step),
**Delete** remove the key, **[** / **]** previous/next key, **Ctrl+Z** / **Ctrl+Shift+Z** undo /
redo, **I** toggle IK. The timeline shows the selected joint's keys
(diamonds) and the other joints' keys (faint ticks); click it to jump.
Duration, loop and interpolation are set in the panel. The **Time** field
jumps to an exact time and shows the frame number; with **Snap to frames**
(24, 25, 30 or 60 fps, 30 by default) the time bar, clicks on the key marks
and new keys land on whole frames (jumping to an existing key with `[` / `]`
is always exact, even if the key is off-frame).

**Keys are per joint.** A joint with a single key holds that pose for the
whole clip, also before the key; a joint without keys stays at rest. So if
you pose only the legs at 0 s and only the arms at 1 s, the arms are raised
at 0 s too. The way to work: key the whole pose (Shift+K) at the first time
before changing anything at another time; with cubic interpolation, a new
key never moves existing keys but slightly reshapes the motion between the
same joint's neighbouring keys.

### 10.2 Inverse kinematics

With **Inverse kinematics** on, drag **any bone**: the joint where it starts
follows the cursor (in the screen plane, at its depth) and the chain of
joints above it is solved for.

- **Which chain.** By default (*automatic*), from the dragged joint up to
  the first branching joint (one with several children, such as the chest or
  the hips), not included:

  | Dragged joint | Adjusted |
  |---|---|
  | wrist / ankle | shoulder and elbow / hip and knee |
  | elbow / knee | shoulder / hip (the upper arm or thigh points at the cursor) |
  | hips (`humanoid`) | the lower spine (`back`) |
  | a joint hanging from a branching one (shoulder, neck, `back`) | none: dragging rotates it, as without IK |
  | the root (`shoulders` in `humanoid`) | the whole body moves: a key of the root's displacement |

  The **IK chain** selector forces a length of 1 to 4 bones, crossing branching
  joints (e.g. 3 bones from the ankle also bends the hips). The panel says
  which joints a drag will adjust.
- **One bone**: it points at the cursor (the joint moves on a sphere around
  its parent, so it may not land exactly under the cursor). **Two bones**:
  analytic solution (law of cosines), exact, keeps bone lengths, the chain's
  top does not move. **Three or more**: FABRIK (Aristidou and Lasenby, 2011),
  starting from the current pose. Out of reach, the chain stretches towards
  the point.
- **Bend plane**: if the limb is clearly bent, its plane is kept; if it is
  nearly straight, knees bend forward and elbows backward (decided from the
  rest pose: vertical chains are legs, lateral chains arms), following the
  body's orientation.
- **Keep the orientation of the hand / foot** (on by default): the dragged
  joint keeps its world orientation — a flat foot stays flat when lifted. Its
  rotation becomes one more key.
- All keys from one drag are a single undo step (the root's too).
- Example (`images/editor_ik_any_bone_crouch.png`): to crouch, drag the root
  down — the whole body sinks into the floor — and then drag each foot back
  to the floor: the knees bend by themselves and the feet stay flat.

### 10.3 Editing space

Clips are edited in the space of their reference skeleton: new clips in the
template the model was rigged with, so they work on every model rigged with
that template (or its A/T variant). Consequence: **0° in a key means the
template's rest pose**, which can differ slightly from a particular model's
own (the forearm of `male` at rest is ~30° from the template's). Mouse
rotations are applied as world-space rotations in the template space; since
`pose` transfer copies bone directions, the model's bone rotates exactly as
dragged (verified: 0.00° deviation, also for an A-pose clip edited on a
T-pose rig).

### 10.4 Programmatic use

The editor logic has no Qt dependency (`autorig.clip_editor`):

```python
from autorig.clip_editor import ClipEditor, load_clip_data
from autorig.rotations import axis_angle
ed = ClipEditor(r["joints"], r["parents"], names, skeleton="humanoid", name="my_clip")
dW = axis_angle([1, 0, 0], 0.8)                                  # world-space rotation
ed.set_key("lelbow", 0.5, ed.rotated(0.5, "lelbow", dW))

# IK: lift the ankle (positions are in the editing armature, here the template)
R, root = ed.local_rotations(1.0)
ankle = ed.positions(R, root)[ed.names.index("lankle")]
target = ankle + [0.0, 0.2 * ed.height, 0.1 * ed.height]
ed.set_keys(ed.solve_ik(1.0, "lankle", target, keep_orientation=True), 1.0)
ed.save("my_clip.yaml")
```

---

## 11. API reference

Main entry points (all in the `autorig` package; the docstrings in the code
give details).

### `autorig` (top level)

| Name | Description |
|---|---|
| `load_obj(path)` | `(vertices, triangles)` as read |
| `load_mesh(path)` / `weld(vertices, triangles)` | welded `Mesh` (with the map back to the original vertices) |
| `diagnose(mesh)` | holes, non-manifold edges, pieces, watertightness |
| `rig_mesh`, `rig_mesh_best`, `Rig`, `load_rig_npz` | see `pipeline` |

### `autorig.pipeline`

| Name | Description |
|---|---|
| `rig_mesh(mesh, skeleton, resolution=128, hints=None, verbose=False, sdf=None, search_order="template", field="auto", field_max_triangles=20000, search_time_limit=300.0, inflate="auto", residual_bound=1.0, symmetric="auto", extend_tails=True, cards="auto")` | rig one model with one template. `field`: `"auto"`, `"adaptive"`, `"grid"`; `sdf`: reuse a field; `inflate`: `"auto"`, a number or 0; `symmetric`: `"auto"` (symmetric rig for a symmetric mesh), `True` or `False`; `extend_tails`: tail ends reach the tip of the tail; `cards`: leave fur / hair cards out of the fit (`"auto"`, `False` or a vertex mask) |
| `rig_mesh_best(mesh, skeletons, resolution=128, verbose=False, **kw)` | rig with template variants (same joints), keep the lowest residual among those without anatomical warnings; shares the field and the medial graph, prunes with the best residual |
| `distance_field(mesh, resolution=128, field="auto", field_max_triangles=20000, verbose=False)` | the mesh's distance field (the slow step); pass it as `sdf=` to `rig_mesh`, `rig_mesh_best` and `reweight` |
| `reweight(mesh, joints, parents, names=None, sdf=None, template="", **field_options)` | recompute the weights for edited joint positions (model coordinates); warns about joints outside the mesh |
| `Rig` | result (section 4.9); `.influences(k=4)`, `.save(prefix, k=4)` |
| `load_rig_npz(path)` | dict of arrays of a saved rig |
| `load_field(path)` | load a saved distance field |

### `autorig.skeleton`

| Name | Description |
|---|---|
| `load_template(path, scale=0.7)` | read a template YAML into a `Skeleton` |
| `find_template(name)` | path of a template by name, in `templates/` or `templates_lgpl/` |
| `Skeleton` | `names`, `parents`, `positions`, `fat`, `foot`, `partner`, `snap`; `.reduced()`, `.with_snap(**modes)` |

### `autorig.deform`

| Name | Description |
|---|---|
| `forward_kinematics(rest, parents, local_rot, root_translation=None)` | (joints, 4, 4) world transforms |
| `bone_transforms(joint_transforms, parents, bones)` | per-bone transforms |
| `skin(vertices, weights, transforms)` | LBS with dense weights |
| `skin_sparse(vertices, indices, weights, transforms)` | LBS with k influences per vertex |
| `skin_dq(vertices, indices, weights, transforms, normals=None)` | DQS (rigid transforms only) |
| `skin_method(vertices, indices, weights, transforms, method="lbs")` | `"lbs"`, `"dqs"` or `"mix"` |
| `top_influences(weights, k=4)` | the k largest influences, renormalized |
| `dual_quaternions(transforms)`, `is_rigid(transforms, tol=1e-4)` | helpers |

### `autorig.rotations`

`axis_angle(axis, angle)`, `matrix_to_quat(R)` (Shepperd's method, stable at
180°), `quat_to_matrix(q)`, `euler_to_matrix(angles_deg, order)`,
`matrix_to_euler(R, order)`, `align(a, b)`. Quaternions are `(w, x, y, z)`.

### `autorig.bvh`, `autorig.gltf`, `autorig.retarget`

| Name | Description |
|---|---|
| `load_bvh(path)`, `save_bvh(path, motion, order="ZXY")` | BVH ↔ `Motion` |
| `Motion` | sampled animation; `.world_rotations()`, `.positions()` |
| `GLTF(path)` | `.meshes()`, `.skeleton()`, `.weights()`, `.animation_names()`, `.motion(name, fps=30)` |
| `match_skeletons(src_rest, src_parents, tgt_rest, tgt_parents)` | joint correspondence (`Mapping`) |
| `retarget(motion, tgt_rest, tgt_parents, tgt_names=None, mapping=None, mode="pose", twist="chain")` | transferred `Motion` |

### `autorig.keyframes`

| Name | Description |
|---|---|
| `load_clip(path)` / `Clip.from_dict(data)` | read a clip (from a file or a dict) |
| `Clip.pose(names, t, height=1.0)` | rotations and root at time t |
| `Clip.sample(names, parents, rest, fps=30, frames=None)` | `Motion` |
| `clip_motion_for_rig(clip, rig_joints, rig_parents, rig_names, fps=30, frames=None)` | `Motion` for a rig, correcting rest pose via the clip's `skeleton` |
| `motion_to_clip(motion, tol_deg=0.5, root_tol=0.003, loop=None, skeleton=None, name=None, keys="axis_angle", interpolation="cubic")` | sampled animation → reduced clip dict |
| `save_clip(path, clip)` | write a clip dict as YAML (no PyYAML needed) |
| `slerp`, `bezier_segment`, `qmul`, `qlog`, `qexp` | quaternion tools |

### `autorig.clip_editor`

`ClipEditor(rig_joints, rig_parents, rig_names, data=None, skeleton=None, name="clip")`:
`.local_rotations(t)`, `.rig_matrices(t, override=None)`,
`.rotated(t, name, dW)`, `.set_key(name, t, R)`, `.set_keys(rotations, t)` (a dict
{name: R}, one undo step),
`.delete_key(name, t)`, `.key_times(name=None)`, `.ik_chain(effector, length=None)`,
`.solve_ik(t, effector, target, base=None, keep_orientation=False, length=None)`,
`.root_position(t)`, `.set_root_key(t, position)`, `.undo()`,
`.redo()`, `.set_duration/.set_loop/.set_interpolation`, `.save(path)`.
`load_clip_data(path)` reads a clip as a dict.

### `autorig.classify`

| Name | Description |
|---|---|
| `guess_family(vertices, triangles)` | `(family, reason)`: `"human"`, `"dog"`, `"horse"`, `"theropod"` or `"reptile"`, from the number of legs and the posture |
| `GROUPS` | the templates of each family, for `rig_mesh_best` |
| `slice_loops(vertices, triangles, y, min_perimeter=0.0)` | closed sections of the mesh cut by the plane at height `y` |

### `autorig.runtime`

| Name | Description |
|---|---|
| `sample(motion, t, loop=True, accumulate_root=True)` | pose `(R, root)` of a `Motion` at any time, interpolated between frames (slerp); loops, clamps or accumulates root motion |
| `blend(pose_a, pose_b, w)` | per-joint slerp between two poses, for transitions and blending |
| `Character(rig, vertices)` / `Character.load(prefix)` | a rigged mesh ready to pose: `.rest_pose()`, `.retarget(motion, mode="pose")`, `.joint_matrices(R, root=None)`, `.joint_positions(R, root=None)`, `.bone_matrices(R, root=None)`, `.skin(R, root=None, method="lbs")`, `.gpu_data(R, root=None)`, `.index(name)` |

### `autorig.i18n`

| Name | Description |
|---|---|
| `tr(message, /, **values)` | translation of an interface text, formatted with named placeholders |
| `set_language(code=None)` | selects the language (None: `AUTORIG_LANG`, then the system's) |
| `get_language()`, `available_languages()` | current language; codes with a catalog in `autorig/locales/` |

### Other modules (internals)

`mesh` (OBJ, welding, normalization, simplification), `geometry` (closest
points, solid angles, winding number), `sdf` (uniform grid field), `adaptive`
(octree field), `discretize` (medial graph), `embed` (discrete search),
`refine` (continuous refinement), `attach` (heat weights), `landmarks` and
`bend` (snaps), `frames` (joint axes, inverse bind matrices), `animate`
(CLI: rig + BVH → animation files), `testmeshes` and `testmotions`
(synthetic data for tests), `miniyaml` (YAML subset reader), `i18n` (interface translation), `runtime` (game-side helpers), `symmetry` (symmetric rigs for symmetric models), `classify` (template family from the shape), `tips` (tail ends and the tail-gap measure), `viewer`.

---

### Interface translation (`autorig.i18n`)

The viewer and the launcher write their texts in English and pass them
through `tr()`; `autorig/locales/es.json` maps each English text to Spanish.
Texts with variables use named placeholders, formatted after translation:

```python
from autorig.i18n import tr, set_language
set_language("es")                      # or None: AUTORIG_LANG, then the system's language
tr("Saved {name}", name="clip.yaml")    # -> "Guardado clip.yaml"
```

To add a language, copy `locales/es.json` to `locales/<code>.json` and
translate the values (keep the `{placeholders}`); it then appears in the
viewer's Language selector and in `--lang`. Missing entries fall back to
English. The library (rig notes, warnings, errors) is not translated.

## 12. Tools and tests

`tools/` (run from the project folder):

| Tool | Purpose |
|---|---|
| `preview_sdf.py`, `preview_graph.py`, `preview_embedding.py`, `preview_rig.py`, `preview_animation.py` | images of each stage, GIFs of animations |
| `to_clip.py` | animation → editable keyframe clip |
| `gltf_extract.py`, `blend_extract.py`, `fbx_extract.py`, `read_blend_armature.py` | read meshes, skeletons and weights from glTF/GLB, `.blend` (no Blender needed) and binary FBX |
| `compare_reference.py` | compare with the reference program's outputs (acceptance criteria) |
| `validate_artist_rigs.py`, `compare_weights.py` | compare joints and weights with hand-made rigs |
| `dog_design.py`, `dog_eval.py`, `human_design.py` | design templates from rigs; leave-one-out validation |
| `dorsal_measure.py`, `survey_models.py` | analysis scripts |

`tests/` (each runs with `python3 tests/test_x.py`):

| Test | Covers | Time |
|---|---|---|
| `test_skinning.py` | LBS / DQS / Mix, quaternion conversion | < 1 s |
| `test_animation.py` | Euler/quaternions, BVH, FK, retargeting | < 1 s |
| `test_keyframes.py` | clips, interpolation, loops, reduction | < 1 s |
| `test_clip_editor.py` | editor, IK | < 1 s |
| `test_landmarks.py` | snaps | < 1 s |
| `test_symmetry.py` | symmetry detection and symmetrization | < 1 s |
| `test_tails.py` | tail-gap measure; zero-length chain paths | < 1 s |
| `test_classify.py` | automatic template family on every shipped model | < 1 s |
| `test_i18n.py` | interface translation: every text formats and is translated in every language | < 1 s |
| `test_runtime.py` | sampling, blending, `Character` | < 1 s |
| `test_reweight.py` | `distance_field` and `reweight` on a real model | ~1 min |
| `test_wolf_tail.py` | the wolf's tail reaches its tip | ~15 s |
| `test_rig.py` | full rig of a synthetic biped | ~1 min |
| `test_embed.py`, `test_discretize.py`, `test_sdf.py` | pipeline stages | 1–5 min each |

`python3 run.py tests` runs the quick ones (the ten that take under a second).

---

## 13. Project layout

```
autorig/
├── run.py                    launcher: dependency check, viewer, tests, rig
├── autorig/                  the package (see section 11)
├── templates/                own templates (redistributable)
├── templates_lgpl/           Pinocchio-derived templates, LGPL-2.1, with licence text
├── animations/quaternius/    43 CC0 animations: BVH, index, editable clips
├── models/                   test OBJ models; models/quaternius/ with saved rigs
├── examples/                 small hand-written clips
├── tools/, tests/
├── images/                   figures from validation, viewer and editor
├── \E                   MIT licence of the code
├── README.md                 Spanish overview
├── GUIDE.md                  this guide
└── INTEGRATION.md            using the API in a game
```

---

## 14. Validation, accuracy and performance

Distances are percentages of the model's size (or height where stated).

**Against the reference program** (black box, the specification's
acceptance criteria: mean ≤ 2%, max ≤ 6%, dominant bone ≥ 88%): 10 of 14
model/template pairs pass. The failures are poorly defined joints (tiny or
missing tails, very wide bodies).

**Joints against hand-made rigs:**

| Family | Template | Result |
|---|---|---|
| Humans (4 rigs, 3 authors) | `humanoid` / `kinect_neck` / `human_neck` | limbs 1.9–3.5% mean; head pivot 0.4–4.5% |
| Dogs and wolves (4 rigs, leave-one-out) | `dog` | legs 2.3–7.4% mean (the worst follows a pelvis placed differently by its artist); a long-legged greyhound needs its own template |
| Horses (3 rigs) | `horse_alex` | better neck and hip than Pinocchio's template; hock and knee 1–3 points worse |

Remaining differences in quadrupeds are mostly *where each artist puts "the
pelvis"* (longitudinal, varying in sign), not a systematic error of the
method; moving the spine towards the back was tested and made things worse.

**Weights against hand-made weights** (7 models, 6 authors): dominant bone
74.7–93.9%, 4 of 7 at or above 88%; in the transition zones between bones,
heat diffusion always beats a naive nearest-bone skinning (overlap 0.59–0.77
vs 0.37–0.57).

**Animation**: all 43 Quaternius animations transferred to a non-Quaternius
model without broken poses.

**Performance** (one CPU core): a typical model rigs in 10–15 s with two
template variants (distance field ~5 s, medial graph 2–4 s, search,
refinement and weights < 1 s each); models with many overlapping pieces take
about a minute. The distance field became 3.1–3.3× faster and the search
2.4–7.3× faster with optimizations that give bit-identical results.

---

## 15. Limitations and known issues

- **Templates define what can be rigged.** A model must roughly match a
  template's structure; wings, tentacles or many-legged creatures need new
  templates. `theropod` has not been validated against rigs.
- **Proportions vary between art styles.** The elbow position of humans
  depends on the style's upper-arm/forearm ratio (0.66 to 1.22 in the rigs
  tested); greyhounds need their own dog template.
- **Tails** reach their tip when the tail is in the sphere graph; a tail
  too thin to enter the graph still ends where the graph does, but the rig
  now warns about it (section 4.7c). A tail chain that runs into another
  protrusion (a horn, a back plate) is not moved; the warning reports it.
- **No fingers or facial bones**: hands move as a block with the wrist.
- **Exported OBJs of included models have no UVs/textures.**
- **The editor** moves the whole body by dragging the root with IK, but has
  no full-body IK: lowering the root sinks the feet, which are then dragged
  back one by one. Joint limits are not enforced (a knee can bend backwards
  if dragged there).
- **Performance** is NumPy-bound; compiled kernels (Numba, C) would be the
  next step and would break the "NumPy only" rule.
- Very low residuals do not guarantee correct anatomy; check the viewer and
  the rig notes.

---

## 16. Troubleshooting

**`run.py` says NumPy is missing.** Use the printed command; on Debian:
`sudo apt install python3-numpy`, or `sudo apt install python3-pip` and then
the printed `pip install --target _deps …` (allowed despite PEP 668).

**The viewer does not start: "could not load the Qt platform plugin xcb".**
With PySide6 from pip on X11, Qt needs `sudo apt install libxcb-cursor0`
(`run.py` warns about it). Debian 13 also packages PySide6:
`sudo apt install python3-pyside6.qtopenglwidgets python3-pyside6.qtopengl python3-opengl`.

**The viewer needs OpenGL 3.3.** Some virtual machines or remote desktops
do not provide it.

**The viewer freezes.** Ctrl+C in the terminal always closes it. To see
where it is stuck, run `kill -USR1 <pid>` from another terminal: the viewer
prints the stack of every thread and keeps running. File dialogs use Qt's
own dialog (not the desktop's native one, which can freeze on some Linux
desktops while the 3D view repaints), and playback pauses while they are
open.

**Rigging fails or takes very long.** Read `rig.warnings`: "no admissible
embedding" means the template does not fit this model (try another template
or variant); `search_time_limit` bounds the search. Check `diagnose(mesh)`
for many open pieces.

**A foot or hand ends far from where it should.** Look at the notes: thin
limbs trigger an automatic retry with an inflated field; if the problem
remains, the limb may be thinner than the field resolution.

**An animation looks wrong on my model.** Try `mode="delta"` for different
anatomies, `mode="pose"` for similar skeletons with different rest poses;
check the joint matching with `match_skeletons` (its `joints` field maps
target to source joints).

## Pieces, heavy meshes, families, symmetry (v35)

- **Seams between pieces** (`seams=True` in `rig_mesh` / `rig_mesh_best`; a
  number sets the radius as a fraction of the model's size, default 0.03).
  Heat weights spread over each piece on its own, so pieces that touch (a body
  made of segments, a subdivision cage such as waylow's "Alex") can follow
  different bones at the same place and open gaps. Near a seam the weights are
  averaged over the neighbours of every piece (`autorig/seams.py`). Off by
  default: a jointed mannequin wants its pieces to stay rigid.
- **Heavy meshes**: above `SIMPLIFY_ABOVE` (100 000) triangles, `rig_mesh_best`
  fits and weights a copy simplified by vertex clustering to about 60 000, and
  every vertex takes the weights of its merged vertex (`simplify="auto"`; True
  always, False never). The full Guardian dog (245 000 triangles) rigs in 70 s.
  The clustering is coarse: a mesh simplified carefully beforehand can fit
  better (Guardian: residual 0.0173 against 0.009).
- **Choosing among families** (`rig_mesh_any(mesh, [names, names, ...])`): each
  list of templates with the same joints goes through `rig_mesh_best`; between
  lists, fewer and milder anatomical warnings first (a tail stretched more than
  15 % of the model's size counts as a mild one), then, among the rigs within
  15 % of the lowest residual, the template with more joints. In automatic mode
  `run.py` and the viewer use it for quadrupeds with `classify.AUTO_CANDIDATES`
  (dog, horse, horse with hanging tail, horse with neck joint): a tall dog and a
  horse cannot be told apart by their outline, but the other family's template
  fits clearly worse. Four rigs instead of one, so automatic mode is slower.
- **Mostly symmetric models**: besides the exact test (median of the mirror
  distance below τ, 95th percentile below 2τ), a model whose median and 75th
  percentile are below τ (1.1τ) counts as mostly symmetric: a mane, leg
  feathering or the overlaps of a cage leave a minority of asymmetric points.
  Its mirror joints are averaged only if that moves none of them more than 5 %
  of the model's size (a raised arm is also a small asymmetric part).

## v36

- `dog_paws` and `dog_paws_tailup`: the tail has three parts (`tail`, `tailmid`,
  `taillow`, `tailend`), so it can curve and wave as the horses' does.
- Symmetric models: when the average of a mirror pair falls outside the body
  (one toe joint at the tip of a paw, its mirror up at the fetlock), one of the
  two placements is copied to the other side, the one deeper inside, instead of
  leaving both as found (the long-legged STL dog had one hind toe joint 0.24
  above the ground and the other at 0.03).

## v37

- Viewer: clips that come with a model (`<name>_*.yaml` next to the `.obj` and in its
  subfolders) are listed with the built-in animations, as "<subfolder>: <clip>".

## v38: heavy meshes

`simplify_mesh` keeps the grid clustering but puts each merged vertex where
the planes of the triangles around it meet best (a quadric per cluster, held
near the cluster's mean and within one cell), instead of at the average,
which pulled curved surfaces in and rounded edges. Back on the full mesh,
each vertex takes its cluster's weights and two rounds of averaging with its
neighbours smooth the steps (along the surface, so touching legs do not mix).

Full Guardian dog (244 667 triangles), against a rig of the unsimplified
mesh (369 s): joints 0.92 % of the model's size on average (max 2.86 %) with
the quadric simplification to 60 000 triangles, 1.10 % (3.35 %) with the
averaging one, in 77 s. Surface error at 60 000 triangles is at the noise of
the measurement; at 15 000, the 99th percentile is 1.8 ‰ of the size instead
of 3.0 ‰.

## v39: quadric clusters in the distance field too

`mesh.simplify`, which reduces any mesh above 20 000 triangles before its
distance field is computed, uses the same quadric positions as
`simplify_mesh` (`mesh.quadric_positions`; `mesh.QUADRIC_CLUSTERS = False`
restores averaging). None of the test or validation models has more than
20 000 triangles, so their results do not change.

Against a high-fidelity reference (a 100 000-150 000-triangle copy whose
field is computed from all of it), joints, mean / max % of the model's size:

| Model (triangles) | v36 averaging | v39 quadrics | time v39 |
|---|---|---|---|
| Guardian dog (244 667) | 1.85 / 7.53 | 1.25 / 4.12 | 83 s |
| pug (436 810), without the tail | 1.36 / 3.83 | 0.99 / 5.04 | 145 s |
| long-legged STL dog (1 055 612) | 2.74 / 5.73 | 1.25 / 3.29 | 197 s |

The pug's curled tail makes the choice between dog_paws and dog_paws_tailup
unstable (the reference took dog_paws, v39 dog_paws_tailup); the hips follow
the tail variant, which is the 5 % maximum.

## v40

- Meshes whose triangles face inwards (negative enclosed volume; some exporters
  flip the winding) are turned outwards by `rig_mesh_best` before fitting, with a
  note: the winding-number field saw no inside at all and the fit crashed with an
  empty graph ("Horse Low Poly" by zainzafar). An empty graph now fails cleanly.

## v41: faster automatic mode

- `rig_mesh`: the first, uninflated embedding search is limited to
  `FIRST_SEARCH_LIMIT` (20 s). With thin limbs that search can only time out
  (300 s); the inflated field then usually solves it in seconds. If both fail,
  the uninflated search runs again with the full limit.
- `rig_mesh_any`: the inward-triangle fix, the simplification of heavy meshes,
  the removal of cards and small pieces and the distance field are done once
  for all the families. Once a family fits without warnings, the next ones are
  searched with a residual bound (`tolerance` above it), so a family that
  clearly does not fit fails fast. Without the cards, if no family fits, the
  whole mesh is tried ("Alex").
- `_cards_or_not`: the whole mesh is fitted only if the fit without the cards
  failed or has anatomical warnings.
- `choose_among_families`: among the rigs within `tolerance`, the earliest
  family wins (the expected one, `AUTO_CANDIDATES` order) instead of the one
  with more joints; a stretched tail counts as a mild warning only if a
  template with a longer tail fitted without warnings. Before, the German
  shepherd's bushy tail made it lose to a horse template.

| Model | before | v41 | template |
|---|---|---|---|
| hzain (horse, inward triangles) | 440 s | 51 s | horse_alex_tail |
| hbrown (horse, small pieces) | 476 s | 177 s | horse_alex_tail |
| hprint | 66 s | 19 s | horse_alex_tail |
| hgame | — | 16 s | horse_alex_tail |
| hlow | — | 147 s | horse_alex_neck |
| Alex (pieces joined by strips) | — | 178 s | horse_alex_tail |
| Guardian (taken for a horse by its shape) | — | 186 s | dog |
| German shepherd (cards) | — | 88 s | dog_tailup |
| wolf | — | 17 s | dog |
