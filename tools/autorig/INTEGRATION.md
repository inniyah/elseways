# Integrating autorig in a game

A practical guide to autorig's Python API for game developers: loading a
model, computing its rig, inspecting and modifying it, saving and loading
it, posing it, playing and blending animations, interpolating between
frames, and getting the data to the GPU or to an engine.

For the ideas behind the method and a description of every module, see
`GUIDE.md`. All the examples here run as they are, in order, from the
package's root folder (they were checked on a clean copy of the package);
they only need NumPy.

---

## Contents

1. [The big picture](#1-the-big-picture)
2. [Conventions](#2-conventions)
3. [Loading a model](#3-loading-a-model)
4. [Computing the rig](#4-computing-the-rig)
5. [Inspecting and modifying the rig](#5-inspecting-and-modifying-the-rig)
6. [Saving and loading](#6-saving-and-loading)
7. [Posing the character](#7-posing-the-character)
8. [Animations: loading and transferring](#8-animations-loading-and-transferring)
9. [Interpolating between frames](#9-interpolating-between-frames)
10. [Blending and transitions](#10-blending-and-transitions)
11. [Root motion](#11-root-motion)
12. [A game loop](#12-a-game-loop)
13. [Skinning on the GPU](#13-skinning-on-the-gpu)
14. [Exporting to an engine](#14-exporting-to-an-engine)
15. [Performance and threading](#15-performance-and-threading)
16. [Troubleshooting](#16-troubleshooting)

---

## 1. The big picture

Rigging and playing are two different moments:

```
OFFLINE / AT LOAD TIME (seconds)                 EVERY FRAME (fractions of a millisecond)
-----------------------------------------         ------------------------------------------
load OBJ → rig_mesh → Rig.save                    sample(animation, t) → pose (R, root)
           (or load the saved rig)                pose → bone matrices → skinning (GPU or CPU)
animation files → retarget to the rig
```

- **Rigging** a model takes seconds (5–15 s for a typical game character,
  about a minute for models made of many overlapping pieces). Do it once:
  in your asset pipeline, in an editor, or when a player imports a model —
  and save the result. Loading a saved rig is instant.
- **Transferring** an animation to a character (retargeting) takes a few
  milliseconds per animation. Do it when the character or the animation is
  loaded, not every frame.
- **Every frame**, the game asks for a pose at some time, turns it into bone
  matrices, and deforms the mesh (on the GPU, or on the CPU for small
  models).

| Step | Function | Typical cost |
|---|---|---|
| Distance field of the mesh | `pipeline.distance_field` | ~5 s (1,400 triangles) to ~1 min (15,000) |
| Rig (with the field already computed) | `rig_mesh` / `rig_mesh_best` | ~5 s |
| Recompute weights after editing joints | `pipeline.reweight` | 0.1–2 s with the field |
| Load a saved rig | `load_rig_npz` | instant |
| Transfer an animation | `Character.retarget` | a few ms |
| Pose at time t | `runtime.sample` | 0.2 ms |
| Bone matrices + dual quaternions for the GPU | `Character.gpu_data` | 0.2 ms |
| CPU skinning, 711 / 8,800 vertices | `Character.skin` | LBS 0.3 / 2.8 ms, DQS 0.7 / 3.1 ms |

(Measured on one CPU core; the per-frame costs barely depend on the model,
except CPU skinning.)

---

## 2. Conventions

| Topic | Convention |
|---|---|
| Axes | **+Y up, the character faces +Z**. Models in other orientations must be rotated before rigging. |
| Units | Whatever the OBJ uses: joints, root motion and all positions are in the model's own units. Templates are unitless. |
| Sides | Joints named `l…` are on the **−X** side (the character's right; its left as seen from the front), `r…` on +X. |
| Joints and bones | A skeleton is a tree of joints (`names`, `parents`, root's parent = −1). A **bone goes from a joint's parent to the joint** and is named after the joint where it ends (bone `lknee` = thigh). `bones[i]` is the end joint of bone `i`. |
| What a bone moves | A bone moves with the joint where it **starts**: rotating `lknee` moves the shin and foot, not the thigh. |
| Rotations | **Local rotations relative to the rest pose**, about the joint's own position, composed from parent to child (the BVH convention). The identity everywhere = the rest pose, exactly as modeled. Rotation axes are the model's axes at rest. |
| Pose | A pair `(R, root)`: `R` (joints, 3, 3) rotations and `root` (3,) the root's displacement from its rest position. |
| Matrices | 3×3 and 4×4 matrices act on column vectors (`p' = M @ p`). Quaternions are `(w, x, y, z)`. |
| Vertex order | Weights and influences follow the **original OBJ vertex order**, including duplicated vertices (UV seams). |

---

## 3. Loading a model

```python
import numpy as np
from autorig import load_obj, weld, diagnose

vertices, triangles = load_obj("models/male.obj")   # positions and faces, in the file's order
mesh = weld(vertices, triangles)                     # merges duplicated vertices (UV seams)
report = diagnose(mesh)
print(len(vertices), "vertices;", report)
```

- `load_obj` reads positions and faces (polygons are triangulated) and
  ignores UVs, normals and materials. Your engine keeps its own copy of the
  model with UVs; autorig only needs the geometry, and its weights come back
  in the **same vertex order as the file**.
- `weld` merges vertices at the same position so that the surface is
  connected; `mesh.source_map` maps every original vertex to its welded one.
- `diagnose` reports holes, non-manifold edges and the number of separate
  pieces. Overlapping pieces (eyes, hair, armour) are fine; large open holes
  may confuse the inside/outside test.

Other formats: `autorig.gltf.GLTF(path).meshes()` returns the vertices and
triangles of a glTF/GLB in bind pose; any other format can be converted to
two NumPy arrays (positions `(n, 3)`, triangles `(m, 3)`) and passed to
`weld`.

---

## 4. Computing the rig

```python
from autorig import rig_mesh_best
from autorig.pipeline import distance_field
from autorig.skeleton import load_template, find_template

sdf = distance_field(mesh)            # the slow part: compute it once per mesh and reuse it
templates = [load_template(find_template(name)) for name in ("humanoid", "humanoid_t")]
rig = rig_mesh_best(mesh, templates, sdf=sdf)

if not rig.success:
    raise RuntimeError(f"could not rig the model: {rig.warnings}")
print(rig.template, f"residual {rig.residual:.4f}")
for message in rig.warnings:
    print("warning:", message)
```

- **Choosing templates.** If you do not know what the model is (for
  example, models imported by players), let autorig guess the family from
  its shape: `family, reason = autorig.classify.guess_family(vertices,
  triangles)`, then rig with `autorig.classify.GROUPS[family]`.
  Otherwise, pass the variants of one family to `rig_mesh_best`, which keeps
  the best fit: `humanoid` / `humanoid_t` (arms
  in A or T pose), `dog` / `dog_tailup`, `dog_paws` / `dog_paws_tailup`
  (dogs with a toe joint in each leg). Variants must have the same joints, so
  `horse_alex` and `horse_alex_tail` (hanging tail, group `horse_tail`) are
  separate templates: rig with both and keep the one without warnings.
  For a single template use `rig_mesh(mesh, skeleton, sdf=sdf)`. Available
  templates: `templates/` (own) and `templates_lgpl/` (derived from
  Pinocchio, LGPL-2.1); see `GUIDE.md`, section 5.
- **The result** is a `Rig` with `names`, `parents`, `joints` (in the
  model's coordinates), `bones`, `weights` (all bones, original vertex
  order), `success`, `residual` (lower is a better fit; only comparable
  between variants), `warnings` and `notes`.
- **Check the warnings** before using a rig: "the foot … is far from the
  ground", "the end of the tail … from the tip of the tail", "the tail …
  runs along a leg" or "no
  admissible embedding exists" mean the template does not fit this model
  well. `rig_mesh_best` already prefers variants without such warnings. `rig.notes` explains placement decisions (neck, knees,
  elbows, chosen variant).
- **Symmetric models get symmetric rigs**: if the mesh is mirror-symmetric
  (left/right), the two sides of the rig are made exactly symmetric
  (`rig.notes` says so). `symmetric=False` keeps the original method.
- **Useful options** of `rig_mesh`: `search_time_limit` (seconds, default
  300) bounds the search; `field="grid"` forces the uniform field for
  models made of many intersecting pieces; `verbose=True` prints each step.
  Fur and hair cards (open, sheet-like pieces) and small loose pieces next
  to a main body (eyes, teeth) are left out of the fit and follow the nearest
  vertex (`cards="auto"`); `cards=False` uses the whole mesh. `rig.notes`
  says how many vertices were left out. If the fit without them fails or has
  worse anatomical warnings, the whole-mesh rig is used.

---

## 5. Inspecting and modifying the rig

```python
for name, parent in zip(rig.names, rig.parents):
    print(f"{name:10s} parent: {rig.names[parent] if parent >= 0 else '-'}")

elbow = rig.names.index("lelbow")
print("left elbow at", rig.joints[elbow])
print("bones:", [rig.names[j] for j in rig.bones])            # each bone, by the joint where it ends
```

### Moving joints and recomputing the weights

Joints can be moved (by a tool, an artist, or code) and the weights
recomputed for the new positions with the same method as the rigging:

```python
from autorig.pipeline import reweight

joints = rig.joints.copy()
height = np.ptp(vertices[:, 1])
joints[elbow] += [0.0, -0.01 * height, 0.0]                  # lower the left elbow a little

edited = reweight(mesh, joints, rig.parents, rig.names, sdf=sdf, template=rig.template)
print(edited.warnings or "no warnings", "| weights:", edited.weights.shape)
```

`reweight` warns if a joint ends up outside the mesh (its bones would get
odd weights). Passing the same `sdf` makes it take a fraction of a second
instead of recomputing the field.

### Editing weights directly

`rig.weights` is a plain array (vertices × bones). Edit it, renormalize the
rows, and the rest of the pipeline uses your values:

```python
w = edited.weights.copy()
head_bone = list(edited.bones).index(edited.names.index("head"))
w[:, head_bone] *= 1.2                                       # e.g. let the head bone take a bit more
w /= w.sum(axis=1, keepdims=True)
edited.weights = w
```

Changing the skeleton itself (adding or removing joints) is done by
choosing or writing a template (`GUIDE.md`, section 5.4) and rigging again.

---

## 6. Saving and loading

```python
edited.save("output/male")       # output/male.yaml (readable) and output/male_weights.npz (for the game)

from autorig.pipeline import load_rig_npz
data = load_rig_npz("output/male_weights.npz")
print(sorted(data))
```

The `.npz` is all the game needs, and loading it only needs NumPy:

| Key | Shape | Content |
|---|---|---|
| `names` | (joints,) | joint names |
| `parents` | (joints,) | parent index of each joint (−1 at the root) |
| `joints` | (joints, 3) | rest positions, model coordinates |
| `bones` | (bones,) | end joint of each bone |
| `influence_bones` | (vertices, 4) | the 4 bones with the largest weights for each vertex (original vertex order) |
| `influence_weights` | (vertices, 4) | their weights, summing to 1 |
| `frames` | (joints, 3, 3) | a local axis system per joint (Y along its main bone), for engines |
| `inverse_bind` | (joints, 4, 4) | inverse bind matrices in those axes, for engines |

The `.yaml` repeats the joints, bones, template, residual, warnings and
notes in readable form; the viewer uses it to know the template. Use
`save(prefix, k=8)` to keep more than 4 influences per vertex.

**Caching.** A simple and robust policy: when a model is loaded, use
`<model>_weights.npz` if it exists and is newer than the OBJ; otherwise rig
and save (section 15 has a helper). The viewer is simpler: it loads the
saved rig whenever it exists, without comparing dates, so delete the
`.npz` after editing a model's geometry.

---

## 7. Posing the character

`autorig.runtime.Character` puts together a saved rig and the model's
vertices:

```python
from autorig.runtime import Character
from autorig.rotations import axis_angle

hero = Character(data, vertices)                 # or Character.load("models/quaternius/superhero_female")
R, root = hero.rest_pose()                       # identities: the model as it was modeled

R[hero.index("lshoulder")] = axis_angle([0, 0, 1], np.radians(-40))   # rotate the upper arm about Z
R[hero.index("lelbow")] = axis_angle([1, 0, 0], np.radians(70))       # bend the elbow about X
root = np.array([0.0, 0.0, 0.2])                                      # move the whole body forward

posed = hero.skin(R, root, method="dqs")         # deformed vertices (n, 3), original vertex order
wrist = hero.joint_positions(R, root)[hero.index("lwrist")]
print("wrist at", wrist)
```

- `axis_angle(axis, angle)` builds a rotation (radians); `autorig.rotations`
  also has `euler_to_matrix`, `quat_to_matrix` and `matrix_to_quat`.
- Rotation axes are the **model's axes in the rest pose**: `R[elbow]`
  bends the forearm about X as it would with the arm at rest, and then the
  shoulder's rotation carries the whole arm, elbow axis included, along with
  it (rotations compose from parent to child). In keyframe clips,
  `space: local` expresses a key in the joint's own axes instead.
- `skin(..., method)`: `"lbs"` (linear blend, the standard), `"dqs"` (dual
  quaternions: no volume loss in twists) or `"mix"` (average).

### Attaching objects to a joint

A sword, a hat or a particle emitter follows a joint through the joint's
world matrix. Place the object where it belongs on the character **at
rest**, and multiply:

```python
sword_rest = np.eye(4)
sword_rest[:3, 3] = hero.joints[hero.index("lhand")]          # the sword at the hand, in the rest pose

M = hero.joint_matrices(R, root)                              # (joints, 4, 4) world transforms
sword_world = M[hero.index("lwrist")] @ sword_rest            # the hand bone moves with the wrist joint
print("sword at", sword_world[:3, 3])
```

Remember that a bone moves with the joint where it starts: the hand moves
with `lwrist`, the forearm with `lelbow`.

---

## 8. Animations: loading and transferring

Animations come from three sources, all converted to `bvh.Motion` (a
rotation per joint per frame, plus a root displacement):

```python
from autorig.bvh import load_bvh
from autorig.keyframes import load_clip, clip_motion_for_rig

walk_src = load_bvh("animations/quaternius/in_place/Walk_Loop.bvh")      # motion capture / exported animation
walk = hero.retarget(walk_src)                                           # transferred to this character's skeleton
jog = hero.retarget(load_bvh("animations/quaternius/in_place/Jog_Fwd_Loop.bvh"))

idle_clip = load_clip("animations/quaternius/clips_humanoid/Idle_Loop.yaml")   # keyframe clip
idle = clip_motion_for_rig(idle_clip, hero.joints, hero.parents, hero.names, fps=60)

print(walk.frames, "frames at", round(1 / walk.frame_time), "fps;", idle.frames, "frames of idle")
```

- **Retargeting** matches joints by structure and position (not by name),
  so a 65-joint Unreal-style skeleton plays on a 21-joint autorig rig.
  `mode="pose"` (default) copies the source's pose: right for similar
  anatomies with different rest poses. `mode="delta"` keeps the target's
  posture and adds the source's changes: for different anatomies (a human
  walk on a dinosaur).
- **glTF/GLB** animations: `autorig.gltf.GLTF(path).motion(name, fps=30)`;
  `animation_names()` lists them.
- **Keyframe clips** (`.yaml`, editable in the viewer) are sampled with
  `clip_motion_for_rig`, which also corrects for a rest pose different from
  the clip's template. Sample them at a generous rate (60 fps) once, and
  then use `sample` (section 9) like any other motion.
- Transfer each animation **once per character** and keep the result.

---

## 9. Interpolating between frames

The game rarely asks for a pose exactly on a frame. `runtime.sample` returns
the pose at any time, interpolating between the two nearest frames —
rotations with slerp (always the short way round), the root linearly:

```python
from autorig.runtime import sample

R, root = sample(walk, 0.517)                       # 0.517 s into the walk, looping
R, root = sample(walk, 12.3)                        # any time: the loop repeats
R, root = sample(walk_src, 0.517, loop=False)       # one-shot animations: clamped to the ends
vertices_now = hero.skin(*sample(walk, 0.517))
```

- `loop=True` (default): time wraps around, and the last frame blends into
  the first, so a cycle plays seamlessly. Use `loop=False` for one-shot
  animations (a jump, an attack): before the start and after the end, the
  pose holds.
- Keyframe clips can also be evaluated directly at any time with
  `clip.pose(names, t, height)` (cubic or linear interpolation between
  keys), when the clip's rest pose matches the character's; otherwise
  sample them once with `clip_motion_for_rig` as in section 8.
- Playback speed is just how fast your game advances `t`.

---

## 10. Blending and transitions

`runtime.blend(pose_a, pose_b, w)` mixes two poses joint by joint (slerp):
`w = 0` gives the first, `w = 1` the second.

**Cross-fade** from one animation to another over a short time, so that
switching does not pop:

```python
from autorig.runtime import blend

def crossfade(old, new, t, t_switch, duration=0.25):
    """Pose while changing from `old` to `new`, started at t_switch."""
    w = min(1.0, max(0.0, (t - t_switch) / duration))
    return blend(sample(old, t), sample(new, t), w)

R, root = crossfade(walk, jog, t=3.1, t_switch=3.0)
```

**Speed-based blending** (walk → jog as the character speeds up): cycles of
different lengths must stay in phase, so sample both at the same **phase**
(fraction of their cycle) rather than at the same time:

```python
def locomotion(phase, speed, walk_speed=1.0, jog_speed=4.0):
    """phase in [0, 1) advances with the distance travelled."""
    w = np.clip((speed - walk_speed) / (jog_speed - walk_speed), 0.0, 1.0)
    pose_walk = sample(walk, phase * walk.frames * walk.frame_time)
    pose_jog = sample(jog, phase * jog.frames * jog.frame_time)
    return blend(pose_walk, pose_jog, w)

R, root = locomotion(phase=0.4, speed=2.5)
```

Blending works on any poses: two animations, an animation and a hand-made
pose (aiming, looking at something), or the result of a previous blend.

---

## 11. Root motion

Some animations move the whole character (`animations/quaternius/root_motion/`:
walks and runs that advance). There are two ways to use them:

- **In place, game-driven** (the usual choice): use the `in_place/`
  versions and move the character with your own physics or controller.
  The feet may slide slightly if your speed does not match the
  animation's.
- **Animation-driven**: use the `root_motion/` versions. In a loop,
  `sample` accumulates the advance of every cycle (instead of jumping back
  to the start), so the root keeps moving forward:

```python
run_rm = hero.retarget(load_bvh("animations/quaternius/root_motion/Jog_Fwd_Loop.bvh"))
for t in (0.0, 1.0, 2.0, 3.0):
    print(f"t = {t:.0f} s: root at z = {sample(run_rm, t)[1][2]:.2f}")
```

To let your game own the position while still using the animation's
speed, read the root's displacement between two frames
(`sample(run_rm, t + dt)[1] - sample(run_rm, t)[1]`), apply it to your
character's transform (with collisions), and pose the mesh with the root
displacement set to zero. `accumulate_root=False` returns the raw,
cycle-relative root instead.

Note that Quaternius' root-motion animations move fast (their jog is about
6 m/s and their sprint about 10 m/s for a 1.8 m character); scale the
advance if your game needs slower movement.

---

## 12. A game loop

A minimal, engine-agnostic example: an animator that plays a state,
cross-fades to a new one when the state changes, and produces the bone
matrices for the renderer.

```python
import time

class Animator:
    def __init__(self, character, animations, fade=0.25):
        self.character, self.animations, self.fade = character, animations, fade
        self.state, self.previous, self.t, self.t_switch = None, None, 0.0, -1.0

    def play(self, state):
        if state != self.state:
            self.previous, self.state, self.t_switch = self.state, state, self.t

    def update(self, dt):
        """Advances time; returns the bone matrices for this frame."""
        self.t += dt
        pose = sample(self.animations[self.state], self.t)
        if self.previous is not None and self.t - self.t_switch < self.fade:
            old = sample(self.animations[self.previous], self.t)
            pose = blend(old, pose, (self.t - self.t_switch) / self.fade)
        return self.character.gpu_data(*pose)[0]          # (bones, 4, 4)

animator = Animator(hero, {"idle": idle, "walk": walk, "jog": jog})
animator.play("idle")
start = time.perf_counter()
for frame in range(120):                                  # two seconds at 60 fps
    if frame == 40:
        animator.play("walk")
    if frame == 90:
        animator.play("jog")
    bone_matrices = animator.update(1 / 60)
    # renderer.draw(mesh, bone_matrices)                  # upload and draw (section 13)
print(f"{(time.perf_counter() - start) / 120 * 1000:.2f} ms per frame of animation work")
```

The time inside `update` is spent in `sample`, `blend` and the bone
matrices — a fraction of a millisecond, independent of the mesh size when
skinning is done on the GPU.

---

## 13. Skinning on the GPU

Upload once: the rest vertices, and per vertex the 4 bone indices and
weights. Every frame: the bone matrices.

```python
T, dual_quats = hero.gpu_data(R, root)                       # (bones, 4, 4) and (bones, 2, 4)
bone_ids = hero.indices.astype(np.int32)                     # (vertices, 4): vertex attribute
bone_weights = hero.weights.astype(np.float32)               # (vertices, 4): vertex attribute
uniform_mat4s = np.ascontiguousarray(T.transpose(0, 2, 1), dtype=np.float32)   # column-major for OpenGL
print(uniform_mat4s.shape, bone_ids.shape, bone_weights.shape)
```

A minimal linear-blend vertex shader (GLSL 3.3):

```glsl
#version 330 core
uniform mat4 mvp;
uniform mat4 bones[64];                     // the bone matrices of this frame
layout(location = 0) in vec3 position;      // rest position
layout(location = 1) in vec3 normal;
layout(location = 2) in ivec4 bone_ids;     // hero.indices
layout(location = 3) in vec4 bone_weights;  // hero.weights
out vec3 v_normal;
void main() {
    mat4 skin = bone_weights.x * bones[bone_ids.x] + bone_weights.y * bones[bone_ids.y]
              + bone_weights.z * bones[bone_ids.z] + bone_weights.w * bones[bone_ids.w];
    gl_Position = mvp * skin * vec4(position, 1.0);
    v_normal = mat3(skin) * normal;
}
```

- Integer attributes need `glVertexAttribIPointer` (not `glVertexAttribPointer`).
- NumPy matrices are row-major; OpenGL expects column-major: upload the
  transposed array as above, or pass `transpose=GL_TRUE`.
- For more than ~100 bones, or for dual-quaternion skinning, use a texture
  instead of a uniform array. `autorig/viewer.py` contains a complete,
  working implementation of LBS, DQS and their mix on the GPU (shader
  `SKIN_VS` and class `_SkinnedMesh`), including the antipodality
  correction that DQS needs (`gpu_data` returns the dual quaternions as
  `(w, x, y, z)` real and dual parts).

---

## 14. Exporting to an engine

Engines (glTF, Unity, Godot, Unreal) describe a skeleton as **nodes** with
their own local axes, and skinning with **inverse bind matrices**. The saved
rig already contains both (`frames` and `inverse_bind` in the `.npz`), and
`frames.node_transforms` converts autorig poses into local node rotations
and translations in those axes:

```python
from autorig.frames import node_transforms

node_rot, node_trans = node_transforms(data["joints"], data["parents"], data["frames"], R, root)
print(node_rot.shape, node_trans.shape)                       # (joints, 3, 3), (joints, 3)
```

For a whole animation, the command line tool writes a BVH (to check in
Blender or import in an engine) and an `.npz` with node quaternions per
frame:

```bash
python -m autorig.animate output/male_weights.npz animations/quaternius/in_place/Walk_Loop.bvh output/male_walk
```

To write a complete GLB (mesh, skeleton, weights and animations) use
`autorig.gltf_export.export_glb`; it maps influences on bones to glTF joints,
uses the saved inverse bind matrices and samples every animation with
`node_transforms`:

```python
from autorig.gltf_export import export_glb

export_glb("hero.glb", vertices, triangles, rig,                    # rig = load_rig_npz(...)
           [("walk", walk, True, None)],                            # (name, bvh.Motion on the rig, loop, extras)
           name="hero", transform=(0.01, (0, 0, 0)))                # model units -> metres
```

For a game, rather than calling it by hand, describe each character with a
`character.yaml` and let the asset build produce the GLBs
(`python -m autorig.assetbuild`, or `cmake/AutorigAssets.cmake` in a CMake
build): see the README at the top of the repository.

---

## 15. Performance and threading

- **Rig in the background.** Rigging is plain Python/NumPy: run it in a
  worker thread or process so that the game or editor keeps responding (the
  viewer uses a `QThread`). NumPy releases the interpreter lock in its heavy
  operations, so threads help; a separate process isolates it completely.
- **Cache rigs on disk** and reuse the distance field when rigging the same
  mesh with several templates or after editing joints:

```python
import os
from concurrent.futures import ThreadPoolExecutor

def load_or_rig(obj_path, template_names):
    """Saved rig if it is up to date; otherwise rig and save it."""
    prefix = os.path.splitext(obj_path)[0]
    npz = prefix + "_weights.npz"
    if os.path.exists(npz) and os.path.getmtime(npz) >= os.path.getmtime(obj_path):
        return load_rig_npz(npz)
    v, t = load_obj(obj_path)
    m = weld(v, t)
    r = rig_mesh_best(m, [load_template(find_template(n)) for n in template_names])
    if not r.success:
        raise RuntimeError(r.warnings)
    r.save(prefix)
    return load_rig_npz(npz)

with ThreadPoolExecutor(max_workers=1) as pool:
    future = pool.submit(load_or_rig, "models/quaternius/superhero_female.obj", ("humanoid", "humanoid_t"))
    # ... the game keeps running; later:
    female = Character(future.result(), load_obj("models/quaternius/superhero_female.obj")[0])
print(len(female.names), "joints")
```

- **Per frame**, the costs are those of section 1. Transfer animations at
  load time, sample at play time.
- **Very detailed models** (more than 20,000 triangles) get their distance
  field from a simplified copy automatically; weights are still computed on
  the full mesh.

---

## 16. Troubleshooting

**`rig.success` is False / "no admissible embedding exists".** The template
does not fit the model: try the other variant, another template, or check
that the model faces +Z with +Y up.

**"the foot … is far from the ground".** Usually a limb too thin for the
distance field; autorig already retries with an inflated field. Check the
model in the viewer.

**The character is posed sideways or upside down.** The model was not in
+Y up / +Z forward when rigged. Rotate the vertices before rigging (and keep
the same rotation for rendering).

**An animation looks broken on my character.** Try `mode="delta"` for
different anatomies; check the joint matching with
`retarget.match_skeletons`.

**A cycle jumps when it loops.** The first and last frames of the source
animation differ; with `loop=True` the last frame blends into the first, so
the jump comes from the data. For one-shot animations use `loop=False`.

**Weights look wrong after moving joints.** Check `reweight`'s warnings: a
joint outside the mesh gives its bones odd weights.

**Skinning artifacts at twisting joints** (wrists, forearms). Use
`method="dqs"` (or the DQS shader), which keeps the volume in twists.

## v35 options

- `rig_mesh(..., seams=True)` / `rig_mesh_best(..., seams=True)`: smooth the
  weights across touching pieces.
- `rig_mesh_best(..., simplify="auto")`: meshes above 100 000 triangles are
  fitted on a simplified copy; weights come back for every original vertex.
- `rig_mesh_any(mesh, [["dog", "dog_tailup"], ["horse_alex_tail"], ...])`:
  best rig among templates with different joints; `choose_among_families(rigs)`
  ranks finished rigs the same way.
- `symmetric="auto"` now also accepts mostly symmetric models (see GUIDE.md).

