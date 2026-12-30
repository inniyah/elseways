# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""autorig rig viewer (PySide6 + OpenGL 3.3).

    python -m autorig.viewer                         # empty window: open or drop a file
    python -m autorig.viewer model.obj               # rigs with the chosen template and animates it
    python -m autorig.viewer model.obj -p dog        # a group or a specific template
    python -m autorig.viewer character.glb           # glTF / GLB with its rig and animations
    python -m autorig.viewer --lang es               # interface language (default: the system's)

Optional dependencies:  pip install PySide6 PyOpenGL

Based on the team's rig viewer (PySide6 + OpenGL). LBS, DQS (dual
quaternions) or mixed skinning on the GPU (the CPU only computes the bones'
matrices and dual quaternions), smooth normals, template groups with
automatic choice of variant (rig_mesh_best), rig notes and warnings, BVH
animations / YAML clips / glTF transferred to the rig (pose or delta mode),
opening glTF / GLB with their animations, rig saved next to the OBJ, bone
selection with the mouse, joint names, screenshots and a keyframe editor
with inverse kinematics.

Mouse: left drag rotates, right drag (or Shift) pans, the wheel zooms;
clicking a bone selects it. Keys: F frames, Space plays or pauses, N shows
the names.

Views: the axis indicator (bottom left) shows X (red), Y (green) and Z
(blue); clicking an end looks along that axis, clicking it again from the
other side. With the 3D view focused: 1 front, 3 side, 7 top (Ctrl: the
opposite side), 5 orthographic / perspective, 4 / 6 and 8 / 2 turn by one
step (15°, 30°, 45° or 90°, chosen in the panel, which can also make the
mouse orbit jump by whole steps).

Keyframe editor: "New clip" or "Edit clip…"; clicking a bone chooses the
joint where it starts; dragging from that bone (or Ctrl + drag) rotates it,
Shift to twist it about the bone; with "Auto-key" a key is set on release.
With inverse kinematics (I), dragging the hand or foot moves the end and the
two joints above adjust themselves. K sets a key, Delete removes it, [ and ]
jump between keys, Ctrl+Z / Ctrl+Shift+Z undo and redo, Ctrl+S saves.

The interface is translated with autorig.i18n (English and Spanish).
"""
from __future__ import annotations

import argparse
import ctypes
import glob
import logging
import os
import sys
import time
import traceback
from pathlib import Path

import numpy as np

from .i18n import available_languages, get_language, set_language, tr

try:
    from OpenGL import GL
    from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QThread, QTimer, Signal
    from PySide6.QtGui import QAction, QColor, QFont, QKeySequence, QPainter, QSurfaceFormat
    from PySide6.QtOpenGLWidgets import QOpenGLWidget
    from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
                                   QFormLayout, QFrame, QGroupBox, QHBoxLayout, QLabel, QMainWindow,
                                   QMessageBox, QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget)
except ImportError as exc:                                            # pragma: no cover
    raise SystemExit(tr('The viewer needs PySide6 and PyOpenGL:\n    pip install PySide6 PyOpenGL\n') + f"({exc})")

from . import load_obj, weld
from .bvh import load_bvh
from .deform import dual_quaternions, forward_kinematics, is_rigid, top_influences
from .frames import bind_frames
from .pipeline import rig_mesh, rig_mesh_best
from .retarget import retarget
from .skeleton import TEMPLATE_DIRS, find_template, load_template

log = logging.getLogger(__name__)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Template groups: variants with the same joints, chosen by residual.
GROUPS = {
    "human": ["humanoid", "humanoid_t"],
    "dog": ["dog", "dog_tailup"],
    "dog_paws": ["dog_paws", "dog_paws_tailup"],
    "horse": ["horse_alex"],
    "horse_tail": ["horse_alex_tail"],
    "horse_neck": ["horse_alex_neck"],
    "theropod": ["theropod"],
}
GROUP_LABELS = {          # translated with tr() when shown
    "auto": "automatic (by shape)",
    "human": "human (A / T pose automatic)",
    "dog": "dog / wolf (tail automatic)",
    "dog_paws": "dog / wolf with paws (tail automatic)",
    "horse": "horse",
    "horse_tail": "horse (hanging tail)",
    "horse_neck": "horse (neck joint, short tail)",
    "theropod": "theropod (bipedal dinosaur)",
}
def resolve_template_choice(choice):
    """Group id or template name from what the user typed: a group id, a
    (translated) group label or its beginning, or a template name."""
    if not choice:
        return None
    c = choice.strip().lower()
    if c in GROUPS or c == "auto":
        return c
    for gid, label in GROUP_LABELS.items():
        if tr(label).lower().startswith(c) or label.startswith(c):
            return gid
    return choice


def _template_exists(name):
    try:
        find_template(name)
        return True
    except FileNotFoundError:
        return False


def available_templates():
    out = []
    for d in TEMPLATE_DIRS:
        out += sorted(Path(p).stem for p in glob.glob(os.path.join(ROOT, d, "*.yaml")))
    return out


# ---------------------------------------------------------------------------
# Matrices (column vectors, OpenGL conventions)
# ---------------------------------------------------------------------------
def perspective(fovy_deg, aspect, near, far):
    f = 1.0 / np.tan(np.radians(fovy_deg) / 2)
    m = np.zeros((4, 4), np.float32)
    m[0, 0], m[1, 1] = f / aspect, f
    m[2, 2], m[2, 3] = (far + near) / (near - far), 2 * far * near / (near - far)
    m[3, 2] = -1.0
    return m


def orthographic(half_h, aspect, near, far):
    m = np.zeros((4, 4), np.float32)
    m[0, 0], m[1, 1] = 1.0 / (half_h * aspect), 1.0 / half_h
    m[2, 2], m[2, 3] = -2.0 / (far - near), -(far + near) / (far - near)
    m[3, 3] = 1.0
    return m


# Axis views: name -> (direction from the target to the camera).
AXIS_VIEWS = {
    "+X": np.array([1.0, 0.0, 0.0]), "-X": np.array([-1.0, 0.0, 0.0]),
    "+Y": np.array([0.0, 1.0, 0.0]), "-Y": np.array([0.0, -1.0, 0.0]),
    "+Z": np.array([0.0, 0.0, 1.0]), "-Z": np.array([0.0, 0.0, -1.0]),
}
AXIS_VIEW_LABELS = {      # translated with tr() when shown; the character faces +Z
    "+Z": "Front", "-Z": "Back", "+Y": "Top", "-Y": "Bottom", "+X": "Side +X", "-X": "Side -X",
}
FOV = 35.0


def look_at(eye, target, up=(0.0, 1.0, 0.0)):
    eye, target, up = (np.asarray(v, float) for v in (eye, target, up))
    f = target - eye
    f /= np.linalg.norm(f)
    s = np.cross(f, up)
    s /= np.linalg.norm(s) + 1e-12
    u = np.cross(s, f)
    m = np.eye(4, dtype=np.float32)
    m[0, :3], m[1, :3], m[2, :3] = s, u, -f
    m[:3, 3] = -m[:3, :3] @ eye
    return m


PALETTE = np.array([[0xe8, 0x56, 0x2a], [0x2d, 0x8f, 0xb0], [0x7c, 0xc4, 0x7a], [0xf2, 0xc1, 0x2e],
                    [0x8e, 0x5b, 0xb5], [0x2c, 0x3e, 0x78], [0xd9, 0x4f, 0x8a], [0x4b, 0xb3, 0xa0],
                    [0xb5, 0x76, 0x2c], [0x6a, 0x8a, 0x2a], [0xc0, 0x39, 0x2b], [0x3f, 0x7f, 0xd0]]) / 255.0
RAMP = np.array([[0x2c, 0x3e, 0x78], [0x2d, 0x8f, 0xb0], [0x7c, 0xc4, 0x7a],
                 [0xf2, 0xc1, 0x2e], [0xe8, 0x56, 0x2a]]) / 255.0


def ramp(w):
    x = np.clip(w, 0, 1) * (len(RAMP) - 1)
    i = np.minimum(x.astype(int), len(RAMP) - 2)
    f = (x - i)[:, None]
    return RAMP[i] * (1 - f) + RAMP[i + 1] * f


def smooth_normals(v, f):
    n = np.zeros_like(v)
    tri = v[f]
    fn = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])        # area-weighted
    for k in range(3):
        np.add.at(n, f[:, k], fn)
    return n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)


# ---------------------------------------------------------------------------
# Scene: mesh, skeleton, influences and animations
# ---------------------------------------------------------------------------
class Scene:
    """What the viewer shows.

    joints / parents / names: the skeleton (rest positions).
    Each "influence" is a transform that moves vertices: in an autorig rig, a
    bone (it moves with the joint where it starts); in a glTF, a joint.
    inf_joint[k]: joint whose transform influence k uses; inf_segment[k]:
    segment drawn when it is selected. Animations are bvh.Motion on this
    skeleton (or computed when chosen: entries (name, function returning the
    Motion))."""

    def __init__(self, label, vertices, faces, joints, parents, names, inf_joint, inf_names,
                 inf_segment, idx, w, dense=None):
        self.label = label
        self.vertices = np.asarray(vertices, np.float64)
        self.faces = np.asarray(faces, np.int64)
        self.joints = np.asarray(joints, np.float64)
        self.parents = np.asarray(parents, np.int64)
        self.names = list(names)
        self.inf_joint = np.asarray(inf_joint, np.int64)
        self.inf_names = list(inf_names)
        self.inf_segment = np.asarray(inf_segment, np.float64)        # (k, 2, 3)
        self.idx, self.w = np.asarray(idx, np.int64), np.asarray(w, np.float64)
        self._dense = dense
        self.motions = []           # (name, Motion or function -> Motion)
        self.info = ""              # panel text
        self.rig = None             # autorig.pipeline.Rig if it comes from rigging
        self.prefix = None          # base path for saving the rig
        self.kind = "autorig"
        self.template = ""          # template the model was rigged with (for new clips)

    @property
    def dense(self):
        if self._dense is None:
            D = np.zeros((len(self.vertices), len(self.inf_names)))
            np.add.at(D, (np.repeat(np.arange(len(self.vertices)), self.idx.shape[1]), self.idx.ravel()),
                      self.w.ravel())
            self._dense = D
        return self._dense

    # -- construction --------------------------------------------------------
    @classmethod
    def from_autorig(cls, label, v, t, joints, parents, names, bones, idx=None, w=None, dense=None):
        bones = np.asarray(bones)
        parents = np.asarray(parents)
        if idx is None:
            idx, w = top_influences(dense, 4)
        seg = np.stack([joints[parents[bones]], joints[bones]], axis=1)
        s = cls(label, v, t, joints, parents, names, parents[bones],
                [names[b] for b in bones], seg, idx, w, dense)
        s.kind = "autorig"
        return s

    @classmethod
    def from_rig(cls, label, v, t, rig):
        s = cls.from_autorig(label, v, t, rig.joints, rig.parents, rig.names, rig.bones, dense=rig.weights)
        s.rig = rig
        s.template = rig.template
        lines = [tr('template {template}, residual {residual:.4f}', template=rig.template, residual=rig.residual)]
        lines += [tr('warning: {text}', text=x) for x in rig.warnings] + [tr('note: {text}', text=x) for x in rig.notes]
        s.info = "\n".join(lines)
        return s

    @classmethod
    def from_gltf(cls, path):
        from .gltf import GLTF
        g = GLTF(path)
        V, T = g.meshes()
        names, parents, _, joints_nodes = g.skeleton()
        rest = np.array([g.world(j)[:3, 3] for j in joints_nodes])       # rest according to the nodes
        W = g.weights()
        children = {j: [k for k, p in enumerate(parents) if p == j] for j in range(len(names))}
        seg = np.array([[rest[j], rest[children[j][0]] if children[j] else rest[j]] for j in range(len(names))])
        idx, w = top_influences(W, 4)
        s = cls(Path(path).name, V, T, rest, parents, names, np.arange(len(names)), names, seg, idx, w, W)
        s.kind = "gltf"
        for a in g.animation_names():
            s.motions.append((a, lambda a=a: g.motion(a, fps=30)))
        s.info = tr('glTF: {joints} joints, {animations} animations', joints=len(names), animations=len(g.animation_names()))
        return s

    # -- poses -----------------------------------------------------------------
    def joint_matrices(self, motion, t):
        """Joint transforms at time t, interpolated between the motion's two
        nearest frames (runtime.sample: slerp for rotations), so that slow
        playback is smooth; the motion loops."""
        if motion is None:
            return np.tile(np.eye(4), (len(self.joints), 1, 1))
        from .runtime import sample
        R, root = sample(motion, t, loop=True)
        return forward_kinematics(motion.rest if self.kind == "gltf" else self.joints, self.parents, R, root)


def _builtin_motions(scene):
    """Test animations for an autorig rig: synthetic walk, the Quaternius
    library for bipeds, and the clips in examples/ whose joints exist in the rig."""
    from .keyframes import load_clip
    from .testmotions import biped_walk, quadruped_walk
    out = []
    n = set(scene.names)
    if {"lthigh", "rthigh"} <= n and ({"lhfoot", "rhfoot"} <= n or {"lfoot", "rfoot"} <= n):
        quad = "lhfoot" in n or "lffoot" in n
        src = quadruped_walk() if quad else biped_walk()
        out.append((tr('synthetic walk'), lambda src=src: retarget(src, scene.joints, scene.parents, scene.names,
                                                                    mode="delta" if quad else "pose")))
    # Quaternius animation library (CC0) for bipeds: in place and, if they
    # move forward, also with root motion. Transferred when chosen.
    qdir = os.path.join(ROOT, "animations", "quaternius")
    if {"lthigh", "rthigh", "lshoulder", "rshoulder", "lfoot", "rfoot"} <= n and os.path.exists(os.path.join(qdir, "index.json")):
        import json
        with open(os.path.join(qdir, "index.json"), encoding="utf-8") as fh:
            index = json.load(fh)["animations"]
        for a in index:
            for sub, label in (("in_place", ""), ("root_motion", tr(' (moves forward)'))):
                if label and a["advance_m"] <= 0.05:
                    continue
                path = os.path.join(qdir, sub, a["name"] + ".bvh")
                out.append((f"Quaternius: {a['name']}{label}",
                            lambda path=path: retarget(load_bvh(path), scene.joints, scene.parents, scene.names, mode="pose")))
    frames = bind_frames(scene.joints, scene.parents)
    # Clips that come with the model: <folder of the OBJ>/<name>_*.yaml and the same in its
    # subfolders (e.g. clips_perfil/, clips_3d/), listed as "<subfolder>: <clip>".
    prefix = getattr(scene, "prefix", None)
    if prefix:
        here, stem = os.path.dirname(prefix), os.path.basename(prefix)
        own = sorted(glob.glob(os.path.join(here, stem + "_*.yaml")) + glob.glob(os.path.join(here, "*", stem + "_*.yaml")))
        for path in own:
            if path.endswith("_weights.yaml"):
                continue
            try:
                clip = load_clip(path, frames, scene.names)
            except Exception:
                continue
            if clip.tracks and set(clip.tracks) <= n:
                from .keyframes import clip_motion_for_rig
                sub = os.path.basename(os.path.dirname(path)) if os.path.dirname(path) != here else ""
                label = f"{sub}: {Path(path).stem[len(stem) + 1:]}" if sub else Path(path).stem[len(stem) + 1:]
                out.append((label, lambda clip=clip: clip_motion_for_rig(clip, scene.joints, scene.parents, scene.names)))
    for path in sorted(glob.glob(os.path.join(ROOT, "examples", "*.yaml"))):
        try:
            clip = load_clip(path, frames, scene.names)
        except Exception:
            continue
        if clip.tracks and set(clip.tracks) <= n:
            from .keyframes import clip_motion_for_rig
            out.append((f"clip {Path(path).stem}",
                        lambda clip=clip: clip_motion_for_rig(clip, scene.joints, scene.parents, scene.names)))
    return out


class RigWorker(QObject):
    """Rigs an OBJ in a separate thread so that the window keeps responding."""
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, path, choice):
        super().__init__()
        self.path, self.choice = path, choice

    def run(self):
        try:
            v, t = load_obj(self.path)
            m = weld(v, t)
            auto_note = None
            choice = self.choice
            if choice == "auto":
                from .classify import GROUPS as FAMILY_TEMPLATES, guess_family
                choice, shape = guess_family(v, t)
                names = FAMILY_TEMPLATES[choice]
                auto_note = f"template family chosen automatically: {choice} ({shape})"
            else:
                names = GROUPS.get(choice, [choice])
            from .classify import AUTO_CANDIDATES
            if self.choice == "auto" and choice in AUTO_CANDIDATES:
                from .pipeline import rig_mesh_any
                r = rig_mesh_any(m, [FAMILY_TEMPLATES[c] for c in AUTO_CANDIDATES[choice]])
            else:
                sks = [load_template(find_template(n)) for n in names]
                r = rig_mesh_best(m, sks) if len(sks) > 1 else rig_mesh(m, sks[0])
            if not r.success:
                raise RuntimeError("; ".join(r.warnings) or tr('no solution'))
            if auto_note:
                r.notes = [auto_note] + list(r.notes)
            s = Scene.from_rig(f"{Path(self.path).name} ({r.template})", v, t, r)
            s.prefix = str(Path(self.path).with_suffix(""))
            s.motions = _builtin_motions(s)
            self.done.emit(s)
        except Exception as exc:                            # shown to the user
            log.debug(traceback.format_exc())
            self.failed.emit(f"{type(exc).__name__}: {exc}")


def load_saved_rig(obj_path):
    """If there is a saved rig next to the OBJ (<name>_weights.npz), loads it."""
    npz = str(Path(obj_path).with_suffix("")) + "_weights.npz"
    if not os.path.exists(npz):
        return None
    d = np.load(npz)
    v, t = load_obj(obj_path)
    if len(d["influence_bones"]) != len(v):
        return None
    names = [str(x) for x in d["names"]]
    s = Scene.from_autorig(tr('{name} (saved rig)', name=Path(obj_path).name), v, t, d["joints"], d["parents"], names,
                           d["bones"], d["influence_bones"], d["influence_weights"])
    s.prefix = str(Path(obj_path).with_suffix(""))
    s.info = tr('rig loaded from {file}', file=Path(npz).name)
    yml = str(Path(obj_path).with_suffix("")) + ".yaml"
    if os.path.exists(yml):
        with open(yml, encoding="utf-8") as fh:
            first = fh.readline()
        if first.startswith("template:"):
            s.template = first.split(":", 1)[1].strip()
    s.motions = _builtin_motions(s)
    return s


# ---------------------------------------------------------------------------
# OpenGL
# ---------------------------------------------------------------------------
SKIN_VS = """#version 330 core
layout(location=0) in vec3 pos; layout(location=1) in vec3 nrm; layout(location=2) in vec3 col;
layout(location=3) in vec4 bidx; layout(location=4) in vec4 bw;
uniform mat4 mvp;
uniform sampler2D bones;     // matrix k: texels (0..3, k) = its columns
uniform sampler2D dquats;    // dual quaternion k: texel (0, k) real part, (1, k) dual; (x, y, z, w)
uniform int mode;            // 0 LBS, 1 DQS, 2 mix
out vec3 vn; out vec3 vc;
mat4 bone(float k){ int i = int(k + 0.5);
  return mat4(texelFetch(bones, ivec2(0, i), 0), texelFetch(bones, ivec2(1, i), 0),
              texelFetch(bones, ivec2(2, i), 0), texelFetch(bones, ivec2(3, i), 0)); }
vec4 dq0(float k){ return texelFetch(dquats, ivec2(0, int(k + 0.5)), 0); }
vec4 dqe(float k){ return texelFetch(dquats, ivec2(1, int(k + 0.5)), 0); }
vec3 qrot(vec4 q, vec3 v){ return v + 2.0 * cross(q.xyz, cross(q.xyz, v) + q.w * v); }
void main(){
  mat4 S = bw.x * bone(bidx.x) + bw.y * bone(bidx.y) + bw.z * bone(bidx.z) + bw.w * bone(bidx.w);
  vec3 pl = (S * vec4(pos, 1.0)).xyz, nl = mat3(S) * nrm;
  vec3 p = pl, n = nl;
  if (mode > 0) {
    // Antipodality: all to the hemisphere of the largest influence (the first one).
    vec4 r = dq0(bidx.x);
    vec4 b0 = vec4(0.0), be = vec4(0.0);
    for (int j = 0; j < 4; ++j) {
      float k = bidx[j], w = bw[j];
      vec4 a0 = dq0(k), ae = dqe(k);
      float s = dot(a0, r) < 0.0 ? -1.0 : 1.0;
      b0 += s * w * a0; be += s * w * ae;
    }
    float len = length(b0); b0 /= len; be /= len;
    vec3 t = 2.0 * (b0.w * be.xyz - be.w * b0.xyz + cross(b0.xyz, be.xyz));
    vec3 pd = qrot(b0, pos) + t, nd = qrot(b0, nrm);
    if (mode == 1) { p = pd; n = nd; } else { p = 0.5 * (pl + pd); n = 0.5 * (nl + nd); }
  }
  gl_Position = mvp * vec4(p, 1.0);
  vn = n; vc = col;
}"""
SKIN_FS = """#version 330 core
in vec3 vn; in vec3 vc; out vec4 frag; uniform vec3 light;
void main(){
  vec3 n = normalize(vn);
  float d = 0.30 + 0.55 * abs(dot(n, normalize(light))) + 0.15 * (0.5 + 0.5 * n.y);
  frag = vec4(vc * d, 1.0);
}"""
LINE_VS = """#version 330 core
layout(location=0) in vec3 pos; layout(location=2) in vec3 col;
uniform mat4 mvp; uniform float psize; out vec3 vc;
void main(){ gl_Position = mvp * vec4(pos, 1.0); gl_PointSize = psize; vc = col; }"""
LINE_FS = """#version 330 core
in vec3 vc; out vec4 frag; void main(){ frag = vec4(vc, 1.0); }"""


def _program(vs, fs):
    def compile_(src, kind):
        sh = GL.glCreateShader(kind)
        GL.glShaderSource(sh, src)
        GL.glCompileShader(sh)
        if not GL.glGetShaderiv(sh, GL.GL_COMPILE_STATUS):
            raise RuntimeError(GL.glGetShaderInfoLog(sh).decode())
        return sh
    p = GL.glCreateProgram()
    GL.glAttachShader(p, compile_(vs, GL.GL_VERTEX_SHADER))
    GL.glAttachShader(p, compile_(fs, GL.GL_FRAGMENT_SHADER))
    GL.glLinkProgram(p)
    if not GL.glGetProgramiv(p, GL.GL_LINK_STATUS):
        raise RuntimeError(GL.glGetProgramInfoLog(p).decode())
    return p


class _Lines:
    """VAO with interleaved position and colour (grid, bones, joints)."""

    def __init__(self):
        self.vao = GL.glGenVertexArrays(1)
        self.vbo = GL.glGenBuffers(1)
        self.count = 0

    def upload(self, pos, col):
        pos = np.asarray(pos, np.float32).reshape(-1, 3)
        data = np.zeros((len(pos), 9), np.float32)
        data[:, 0:3] = pos
        data[:, 6:9] = col
        GL.glBindVertexArray(self.vao)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self.vbo)
        GL.glBufferData(GL.GL_ARRAY_BUFFER, data.nbytes, data, GL.GL_DYNAMIC_DRAW)
        for loc in (0, 2):
            GL.glEnableVertexAttribArray(loc)
            GL.glVertexAttribPointer(loc, 3, GL.GL_FLOAT, False, 36, ctypes.c_void_p(12 * loc))
        GL.glBindVertexArray(0)
        self.count = len(pos)

    def draw(self, mode):
        if self.count:
            GL.glBindVertexArray(self.vao)
            GL.glDrawArrays(mode, 0, self.count)
            GL.glBindVertexArray(0)


class _SkinnedMesh:
    """Mesh skinned on the GPU: geometry and influences in a static VBO,
    colours in another (they change when choosing what to show), indices in an
    EBO and the influences' matrices in an RGBA32F texture (4 x k)."""

    def __init__(self):
        self.vao = GL.glGenVertexArrays(1)
        self.vbo, self.cbo, self.ebo = GL.glGenBuffers(3)
        self.tex, self.dqtex = GL.glGenTextures(2)
        self.count = 0

    def upload(self, v, n, f, idx, w):
        data = np.zeros((len(v), 14), np.float32)
        data[:, 0:3], data[:, 3:6], data[:, 6:10], data[:, 10:14] = v, n, idx, w
        GL.glBindVertexArray(self.vao)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self.vbo)
        GL.glBufferData(GL.GL_ARRAY_BUFFER, data.nbytes, data, GL.GL_STATIC_DRAW)
        for loc, size, off in ((0, 3, 0), (1, 3, 3), (3, 4, 6), (4, 4, 10)):
            GL.glEnableVertexAttribArray(loc)
            GL.glVertexAttribPointer(loc, size, GL.GL_FLOAT, False, 56, ctypes.c_void_p(4 * off))
        e = np.ascontiguousarray(f, np.uint32)
        GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, self.ebo)
        GL.glBufferData(GL.GL_ELEMENT_ARRAY_BUFFER, e.nbytes, e, GL.GL_STATIC_DRAW)
        GL.glBindVertexArray(0)
        self.count = e.size
        self.colors(np.full((len(v), 3), 0.75, np.float32))

    def colors(self, c):
        c = np.ascontiguousarray(c, np.float32)
        GL.glBindVertexArray(self.vao)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self.cbo)
        GL.glBufferData(GL.GL_ARRAY_BUFFER, c.nbytes, c, GL.GL_STATIC_DRAW)
        GL.glEnableVertexAttribArray(2)
        GL.glVertexAttribPointer(2, 3, GL.GL_FLOAT, False, 12, ctypes.c_void_p(0))
        GL.glBindVertexArray(0)

    def matrices(self, M):
        cols = np.ascontiguousarray(np.transpose(M, (0, 2, 1)), np.float32)    # row k = columns of M_k
        GL.glBindTexture(GL.GL_TEXTURE_2D, self.tex)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_NEAREST)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_NEAREST)
        GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA32F, 4, len(M), 0, GL.GL_RGBA, GL.GL_FLOAT, cols)

    def dual_quats(self, dq):
        """dq (k, 2, 4) in (w, x, y, z) → RGBA32F texture 2 x k in (x, y, z, w)."""
        data = np.ascontiguousarray(dq[..., [1, 2, 3, 0]], np.float32)
        GL.glBindTexture(GL.GL_TEXTURE_2D, self.dqtex)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_NEAREST)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_NEAREST)
        GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA32F, 2, len(dq), 0, GL.GL_RGBA, GL.GL_FLOAT, data)

    def draw(self):
        if self.count:
            GL.glActiveTexture(GL.GL_TEXTURE1)
            GL.glBindTexture(GL.GL_TEXTURE_2D, self.dqtex)
            GL.glActiveTexture(GL.GL_TEXTURE0)
            GL.glBindTexture(GL.GL_TEXTURE_2D, self.tex)
            GL.glBindVertexArray(self.vao)
            GL.glDrawElements(GL.GL_TRIANGLES, self.count, GL.GL_UNSIGNED_INT, None)
            GL.glBindVertexArray(0)


class KeyBar(QWidget):
    """Key marks on the timeline: those of the selected joint, highlighted;
    the others, faint. Click: go to that time."""
    clicked = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(16)
        self.duration, self.selected, self.others, self.t = 1.0, [], [], 0.0

    def set_keys(self, duration, selected, others, t):
        self.duration, self.selected, self.others, self.t = max(duration, 1e-6), selected, others, t
        self.update()

    def _x(self, t):
        return 8 + (self.width() - 16) * t / self.duration

    def paintEvent(self, e):
        p = QPainter(self)
        dark = self.palette().window().color().lightness() < 128
        p.setPen(QColor(110, 110, 110) if dark else QColor(170, 170, 170))
        for t in self.others:
            p.drawLine(int(self._x(t)), 10, int(self._x(t)), 15)
        p.setPen(QColor(255, 190, 40))
        p.setBrush(QColor(255, 190, 40))
        for t in self.selected:
            x = self._x(t)
            p.drawPolygon([QPointF(x, 1), QPointF(x + 4, 7), QPointF(x, 13), QPointF(x - 4, 7)])
        p.setPen(QColor(60, 160, 255))
        p.drawLine(int(self._x(self.t)), 0, int(self._x(self.t)), 16)
        p.end()

    def mousePressEvent(self, e):
        self.clicked.emit(float(np.clip((e.position().x() - 8) / max(self.width() - 16, 1), 0, 1) * self.duration))


class RigView(QOpenGLWidget):
    picked = Signal(int)                 # influence selected with the mouse (-1: none)
    ortho_changed = Signal(bool)         # projection switched with the 5 key

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(320, 240)
        self.setFocusPolicy(Qt.StrongFocus)
        self.scene = None
        self.M = None                    # joint matrices of the current frame
        self.show_skeleton, self.show_names, self.wireframe, self.show_grid = True, False, False, True
        self.selected = -1
        self.skinning = 0                # 0 LBS, 1 DQS, 2 mix
        self.skin_fallback = None        # warns if DQS is not possible (transforms with scale)
        self.yaw, self.pitch, self.dist = 0.6, 0.25, 3.0
        self.target, self.radius = np.zeros(3), 1.0
        self.ortho = False               # orthographic projection
        self.busy_text = ""              # notice drawn over the view while rigging
        self.view_step = 15.0            # degrees per step (keys 4/6/8/2, snapped orbit)
        self.snap_orbit = False          # mouse orbit snaps to multiples of view_step
        self._orbit_raw = None           # unsnapped (yaw, pitch) while dragging
        self._gizmo_hits = []            # (x, y, view name) of the axis indicator's ends
        self._drag = self._press = None
        self._pending_mesh = self._pending_colors = None
        self.dark = self.palette().window().color().lightness() < 128

    # -- data ----------------------------------------------------------------
    def set_scene(self, scene):
        self.scene, self.selected = scene, -1
        self._pending_mesh = scene
        self.frame_model()

    def set_colors(self, c):
        self._pending_colors = c
        self.update()

    def set_pose(self, M):
        self.M = M
        self.update()

    def posed_joints(self):
        J, M = self.scene.joints, self.M
        return (M[:, :3, :3] @ J[:, :, None])[:, :, 0] + M[:, :3, 3]

    def frame_model(self):
        if self.scene is None:
            return
        lo, hi = self.scene.vertices.min(0), self.scene.vertices.max(0)
        self.target = (lo + hi) / 2
        self.radius = float(np.linalg.norm(hi - lo)) / 2 or 1.0
        aspect = max(self.width(), 1) / max(self.height(), 1)
        self.dist = self.radius * 1.1 / (np.tan(np.radians(FOV / 2)) * min(1.0, aspect))
        self.yaw, self.pitch = 0.6, 0.2
        self.update()

    # -- GL ------------------------------------------------------------------
    def initializeGL(self):
        self.skin_prog = _program(SKIN_VS, SKIN_FS)
        self.line_prog = _program(LINE_VS, LINE_FS)
        self.mesh = _SkinnedMesh()
        self.grid, self.bones_buf, self.sel_buf, self.joints_buf = (_Lines() for _ in range(4))
        GL.glEnable(GL.GL_PROGRAM_POINT_SIZE)

    def _mvp(self):
        w, h = max(self.width(), 1), max(self.height(), 1)
        eye = self.target + self.dist * np.array([np.cos(self.pitch) * np.sin(self.yaw), np.sin(self.pitch),
                                                  np.cos(self.pitch) * np.cos(self.yaw)])
        if self.ortho:
            proj = orthographic(self.ortho_half_height(), w / h, self.dist - self.radius * 50, self.dist + self.radius * 50)
        else:
            proj = perspective(FOV, w / h, self.radius / 100, self.radius * 100)
        # The camera's own up vector: well defined also looking straight down or up.
        _, up = self.camera_axes()
        return (proj @ look_at(eye, self.target, up)).astype(np.float32), eye

    def ortho_half_height(self):
        """Half height of the orthographic view: what the perspective view
        shows at the distance of the target, so switching keeps the framing."""
        return self.dist * np.tan(np.radians(FOV) / 2)

    # -- views ---------------------------------------------------------------
    def set_view(self, name):
        """Looks along an axis ("+Z" front, "+X", "+Y" top…); if the view is
        already that one, switches to the opposite side."""
        d = AXIS_VIEWS[name]
        if self.current_view() == name:
            name = name.translate(str.maketrans("+-", "-+"))
            d = AXIS_VIEWS[name]
        self.pitch = float(np.arcsin(np.clip(d[1], -1, 1)))
        if abs(d[1]) < 0.999:
            self.yaw = float(np.arctan2(d[0], d[2]))
        else:
            self.yaw = 0.0               # from above / below: the front (+Z) faces down / up on screen
        self.update()

    def current_view(self):
        """Name of the axis view the camera is in ("+Z", …), or None."""
        eye_dir = np.array([np.cos(self.pitch) * np.sin(self.yaw), np.sin(self.pitch), np.cos(self.pitch) * np.cos(self.yaw)])
        for name, d in AXIS_VIEWS.items():
            if eye_dir @ d > 0.99999:
                return name
        return None

    def step_view(self, dyaw=0, dpitch=0):
        """Turns the camera by whole steps, landing on multiples of the step."""
        st = np.radians(self.view_step)
        if dyaw:
            self.yaw = (np.round(self.yaw / st) + dyaw) * st
        if dpitch:
            self.pitch = float(np.clip((np.round(self.pitch / st) + dpitch) * st, -np.pi / 2, np.pi / 2))
        self.update()

    def set_ortho(self, on):
        self.ortho = bool(on)
        self.update()

    def project(self, P):
        mvp, _ = self._mvp()
        ph = np.c_[P, np.ones(len(P))] @ mvp.T
        ndc = ph[:, :2] / ph[:, 3:4]
        return np.c_[(ndc[:, 0] + 1) / 2 * self.width(), (1 - ndc[:, 1]) / 2 * self.height()], ph[:, 3] > 0

    def paintGL(self):
        GL.glEnable(GL.GL_DEPTH_TEST)
        bg = (0.11, 0.14, 0.17) if self.dark else (0.87, 0.89, 0.91)
        GL.glClearColor(*bg, 1.0)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        s = self.scene
        if s is None or self.M is None:
            return
        if self._pending_mesh is not None:
            sc = self._pending_mesh
            self.mesh.upload(sc.vertices, smooth_normals(sc.vertices, sc.faces), sc.faces, sc.idx, sc.w)
            self._pending_mesh = None
        if self._pending_colors is not None:
            self.mesh.colors(self._pending_colors)
            self._pending_colors = None
        mvp, eye = self._mvp()
        T = self.M[s.inf_joint]
        self.mesh.matrices(T)
        mode = self.skinning
        if mode:
            if is_rigid(T):
                self.mesh.dual_quats(dual_quaternions(T))
            else:                                            # e.g. a glTF that scales joints
                mode = 0
                if self.skin_fallback:
                    self.skin_fallback(tr('This rig scales its joints: DQS is not possible, showing LBS'))

        GL.glUseProgram(self.skin_prog)
        GL.glUniformMatrix4fv(GL.glGetUniformLocation(self.skin_prog, "mvp"), 1, GL.GL_TRUE, mvp)
        GL.glUniform1i(GL.glGetUniformLocation(self.skin_prog, "bones"), 0)
        GL.glUniform1i(GL.glGetUniformLocation(self.skin_prog, "dquats"), 1)
        GL.glUniform1i(GL.glGetUniformLocation(self.skin_prog, "mode"), mode)
        GL.glUniform3f(GL.glGetUniformLocation(self.skin_prog, "light"), *(eye - self.target + [0, self.radius, 0]))
        GL.glPolygonMode(GL.GL_FRONT_AND_BACK, GL.GL_LINE if self.wireframe else GL.GL_FILL)
        self.mesh.draw()
        GL.glPolygonMode(GL.GL_FRONT_AND_BACK, GL.GL_FILL)

        GL.glUseProgram(self.line_prog)
        GL.glUniformMatrix4fv(GL.glGetUniformLocation(self.line_prog, "mvp"), 1, GL.GL_TRUE, mvp)
        GL.glUniform1f(GL.glGetUniformLocation(self.line_prog, "psize"), 1.0)
        if self.show_grid:
            lo = s.vertices.min(0)
            c, r, y = self.target, 2 * self.radius, lo[1]
            segs = []
            for t in np.linspace(-r, r, 21):
                segs += [[c[0] + t, y, c[2] - r], [c[0] + t, y, c[2] + r], [c[0] - r, y, c[2] + t], [c[0] + r, y, c[2] + t]]
            gc = (0.24, 0.29, 0.33) if self.dark else (0.74, 0.78, 0.81)
            self.grid.upload(segs, gc)
            self.grid.draw(GL.GL_LINES)
        J = self.posed_joints()
        GL.glDisable(GL.GL_DEPTH_TEST)               # skeleton on top of the mesh
        if self.show_skeleton:
            bones = [(J[s.parents[j]], J[j]) for j in range(len(J)) if s.parents[j] >= 0]
            if bones:
                self.bones_buf.upload(np.array(bones), (0.95, 0.72, 0.17))
                self.bones_buf.draw(GL.GL_LINES)
            GL.glUniform1f(GL.glGetUniformLocation(self.line_prog, "psize"), 6.0)
            self.joints_buf.upload(J, (0.85, 0.25, 0.15))
            self.joints_buf.draw(GL.GL_POINTS)
        if self.selected >= 0:
            Mk = self.M[s.inf_joint[self.selected]]
            seg = (Mk[:3, :3] @ s.inf_segment[self.selected].T).T + Mk[:3, 3]
            GL.glUniform1f(GL.glGetUniformLocation(self.line_prog, "psize"), 11.0)
            self.sel_buf.upload(seg, (0.2, 0.9, 1.0))
            self.sel_buf.draw(GL.GL_POINTS)
            self.sel_buf.draw(GL.GL_LINES)
        GL.glEnable(GL.GL_DEPTH_TEST)
        self._draw_overlay()
        if self.show_names:
            xy, ok = self.project(J)
            p = QPainter(self)
            p.setPen(QColor(240, 240, 240) if self.dark else QColor(30, 30, 30))
            p.setFont(QFont("Sans", 8))
            for (x, y), vis, n in zip(xy, ok, s.names):
                if vis:
                    p.drawText(QPointF(x + 5, y - 4), n)
            p.end()

    def _draw_overlay(self):
        """Axis indicator (bottom left; click an end to look along that axis),
        a label with the current view and, while rigging, a notice."""
        right, up = self.camera_axes()
        fwd = np.cross(up, right)                       # towards the camera
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        R, cx, cy = 38.0, 58.0, self.height() - 58.0
        cols = {"X": QColor(225, 70, 60), "Y": QColor(90, 180, 70), "Z": QColor(70, 120, 230)}
        ends = []
        for k, axis in enumerate("XYZ"):
            v = np.eye(3)[k]
            for sign in (1, -1):
                sx, sy = cx + sign * R * (v @ right), cy - sign * R * (v @ up)
                ends.append((sign * (v @ fwd), sx, sy, axis, sign))
        self._gizmo_hits = []
        p.setFont(QFont("Sans", 8, QFont.Bold))
        for depth, sx, sy, axis, sign in sorted(ends):  # far ends first
            c = QColor(cols[axis])
            if sign > 0:
                p.setPen(c)
                p.drawLine(QPointF(cx, cy), QPointF(sx, sy))
                p.setBrush(c)
                p.drawEllipse(QPointF(sx, sy), 9, 9)
                p.setPen(QColor(255, 255, 255))
                p.drawText(QRectF(sx - 9, sy - 9, 18, 18), Qt.AlignCenter, axis)
            else:
                c.setAlpha(110)
                p.setPen(c)
                p.setBrush(c)
                p.drawEllipse(QPointF(sx, sy), 6, 6)
            self._gizmo_hits.append((sx, sy, ("+" if sign > 0 else "-") + axis))
        view = self.current_view()
        label = tr(AXIS_VIEW_LABELS[view]) + f" ({view})" if view else ""
        parts = [x for x in (label, tr("orthographic") if self.ortho else tr("perspective"),
                             f"yaw {np.degrees(self.yaw) % 360:.0f}°", f"pitch {np.degrees(self.pitch):.0f}°") if x]
        p.setPen(QColor(220, 220, 220) if self.dark else QColor(60, 60, 60))
        p.setFont(QFont("Sans", 9))
        p.drawText(QPointF(10, 18), " · ".join(parts))
        if getattr(self, "busy_text", ""):
            box = QRectF(self.width() / 2 - 220, self.height() / 2 - 40, 440, 80)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(30, 30, 30, 190))
            p.drawRoundedRect(box, 12, 12)
            p.setPen(QColor(255, 255, 255))
            p.setFont(QFont("Sans", 13, QFont.Bold))
            p.drawText(box, Qt.AlignCenter, self.busy_text)
        p.end()

    def gizmo_hit(self, x, y, tol=11.0):
        """View name if (x, y) is on one of the axis indicator's ends."""
        best = None
        for sx, sy, name in self._gizmo_hits:
            d = np.hypot(x - sx, y - sy)
            if d < tol and (best is None or d < best[0]):
                best = (d, name)
        return best[1] if best else None

    def keyPressEvent(self, e):
        """View keys (only while the 3D view has the focus, so that typing
        numbers in the panel does not move the camera): 1 front, 3 side, 7 top
        (with Ctrl, the opposite side), 5 orthographic / perspective, 4 / 6 and
        8 / 2 turn by one step. Keypad and top-row digits both work."""
        k, ctrl = e.key(), bool(e.modifiers() & Qt.ControlModifier)
        views = {Qt.Key_1: ("+Z", "-Z"), Qt.Key_3: ("+X", "-X"), Qt.Key_7: ("+Y", "-Y")}
        if k in views:
            name = views[k][1 if ctrl else 0]
            if self.current_view() == name:
                self.update()
            else:
                self.set_view(name)
        elif k == Qt.Key_5:
            self.set_ortho(not self.ortho)
            self.ortho_changed.emit(self.ortho)
        elif k in (Qt.Key_4, Qt.Key_6):
            self.step_view(dyaw=-1 if k == Qt.Key_4 else 1)
        elif k in (Qt.Key_8, Qt.Key_2):
            self.step_view(dpitch=1 if k == Qt.Key_8 else -1)
        else:
            super().keyPressEvent(e)

    def release_gl(self):
        """Releases the OpenGL resources with the context current (on closing)."""
        if not hasattr(self, "mesh"):
            return
        self.makeCurrent()
        try:
            for b in (self.grid, self.bones_buf, self.sel_buf, self.joints_buf):
                GL.glDeleteBuffers(1, [b.vbo]); GL.glDeleteVertexArrays(1, [b.vao])
            m = self.mesh
            GL.glDeleteBuffers(3, [m.vbo, m.cbo, m.ebo]); GL.glDeleteVertexArrays(1, [m.vao])
            GL.glDeleteTextures(2, [m.tex, m.dqtex])
            GL.glDeleteProgram(self.skin_prog); GL.glDeleteProgram(self.line_prog)
        finally:
            self.doneCurrent()
        del self.mesh

    # -- mouse -----------------------------------------------------------------
    def camera_axes(self):
        right = np.array([np.cos(self.yaw), 0, -np.sin(self.yaw)])
        up = np.array([-np.sin(self.pitch) * np.sin(self.yaw), np.cos(self.pitch), -np.sin(self.pitch) * np.cos(self.yaw)])
        return right, up

    def pixel_delta(self, dx, dy, point):
        """World displacement, in the screen plane through point,
        corresponding to (dx, dy) pixels."""
        _, eye = self._mvp()
        fwd = self.target - eye
        fwd /= np.linalg.norm(fwd)
        if self.ortho:
            k = 2 * self.ortho_half_height() / max(self.height(), 1)
        else:
            depth = max(float((np.asarray(point) - eye) @ fwd), self.radius / 100)
            k = 2 * np.tan(np.radians(FOV) / 2) * depth / max(self.height(), 1)
        right, up = self.camera_axes()
        return right * dx * k - up * dy * k

    def near_selected(self, x, y, tol=18.0):
        if self.selected < 0 or self.scene is None or self.M is None:
            return False
        s = self.scene
        Mk = self.M[s.inf_joint[self.selected]]
        seg = (Mk[:3, :3] @ s.inf_segment[self.selected].T).T + Mk[:3, 3]
        (a, b), ok = self.project(seg)
        if not ok.all():
            return False
        ab = b - a
        t = np.clip(((np.array([x, y]) - a) @ ab) / max(ab @ ab, 1e-9), 0, 1)
        return float(np.linalg.norm(a + t * ab - [x, y])) < tol

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            view = self.gizmo_hit(e.position().x(), e.position().y())
            if view:
                self.set_view(view)
                self._drag = self._press = None
                self._rotating = False
                self._gizmo_click = True         # the release must not pick (and deselect) a bone
                return
        self._drag = (e.position(), e.buttons(), e.modifiers())
        self._press = e.position()
        self._rotating = False
        self._orbit_raw = (self.yaw, self.pitch)
        ed = getattr(self, "editor_host", None)
        if (ed is not None and e.button() == Qt.LeftButton and ed.editing()
                and (e.modifiers() & Qt.ControlModifier or self.near_selected(e.position().x(), e.position().y()))):
            self._rotating = ed.begin_rotation()

    def mouseMoveEvent(self, e):
        if not self._drag:
            return
        if getattr(self, "_rotating", False):
            d = e.position() - self._press
            self.editor_host.drag_rotation(d.x(), d.y(), bool(e.modifiers() & Qt.ShiftModifier))
            return
        start, buttons, mods = self._drag
        d = e.position() - start
        self._drag = (e.position(), buttons, mods)
        if buttons & Qt.RightButton or buttons & Qt.MiddleButton or mods & Qt.ShiftModifier:
            k = self.dist / max(self.height(), 1) * 1.2
            right = np.array([np.cos(self.yaw), 0, -np.sin(self.yaw)])
            up = np.array([-np.sin(self.pitch) * np.sin(self.yaw), np.cos(self.pitch),
                           -np.sin(self.pitch) * np.cos(self.yaw)])
            self.target = self.target - right * d.x() * k + up * d.y() * k
        else:
            ry, rp = self._orbit_raw if self._orbit_raw is not None else (self.yaw, self.pitch)
            ry, rp = ry - d.x() * 0.01, float(np.clip(rp + d.y() * 0.01, -np.pi / 2, np.pi / 2))
            self._orbit_raw = (ry, rp)
            if self.snap_orbit:
                st = np.radians(self.view_step)
                self.yaw, self.pitch = float(np.round(ry / st) * st), float(np.clip(np.round(rp / st) * st, -np.pi / 2, np.pi / 2))
            else:
                self.yaw, self.pitch = ry, rp
        self.update()

    def mouseReleaseEvent(self, e):
        if getattr(self, "_gizmo_click", False):
            self._gizmo_click = False
            return
        if getattr(self, "_rotating", False):
            self._rotating = False
            moved = self._press is not None and (e.position() - self._press).manhattanLength() > 2
            self.editor_host.end_rotation(moved)
            self._drag = self._press = None
            return
        moved = self._press is not None and (e.position() - self._press).manhattanLength() > 4
        if not moved and e.button() == Qt.LeftButton and self.scene is not None and self.M is not None:
            self.picked.emit(self.pick(e.position().x(), e.position().y()))
        self._drag = self._press = None

    def pick(self, x, y, tol=14.0):
        """Influence whose (on-screen) segment passes closest to the click."""
        s = self.scene
        best, best_d = -1, tol
        for k in range(len(s.inf_names)):
            Mk = self.M[s.inf_joint[k]]
            seg = (Mk[:3, :3] @ s.inf_segment[k].T).T + Mk[:3, 3]
            (a, b), ok = self.project(seg)
            if not ok.all():
                continue
            ab = b - a
            t = np.clip(((np.array([x, y]) - a) @ ab) / max(ab @ ab, 1e-9), 0, 1)
            d = np.linalg.norm(a + t * ab - [x, y])
            if d < best_d:
                best, best_d = k, d
        return best

    def wheelEvent(self, e):
        self.dist *= 0.9 ** (e.angleDelta().y() / 120)
        self.dist = float(np.clip(self.dist, self.radius * 0.2, self.radius * 50))
        self.update()


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------
class ViewerWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(tr('autorig: rig viewer'))
        self.setAcceptDrops(True)
        self.scene = None
        self.motion = None
        self._motion_cache = {}
        self.t = 0.0
        self.playing = True
        self._last = time.monotonic()
        self._thread = None

        self.view = RigView()
        self.view.picked.connect(self._picked)
        self.view.skin_fallback = lambda msg: self.statusBar().showMessage(msg, 5000)
        panel = QWidget()
        panel.setFixedWidth(310)
        col = QVBoxLayout(panel)

        open_btn = QPushButton(tr('Open model…'))
        open_btn.clicked.connect(self.open_dialog)
        col.addWidget(open_btn)
        f = QFormLayout()
        self.tpl = QComboBox()
        for gid in ["auto"] + list(GROUPS):
            self.tpl.addItem(tr(GROUP_LABELS[gid]), gid)
        for name in available_templates():
            self.tpl.addItem(name, name)
        self.tpl.setToolTip(tr('Template for rigging an .obj. Groups try their variants and keep the one with the lowest residual.')
                            )
        f.addRow(tr('Template (.obj)'), self.tpl)
        self.motion_box = QComboBox()
        self.motion_box.currentIndexChanged.connect(self.choose_motion)
        f.addRow(tr('Animation'), self.motion_box)
        self.mode_box = QComboBox()
        self.mode_box.addItems(["pose", "delta"])
        self.mode_box.setToolTip(tr("pose: the rig adopts the source's pose (similar skeletons).\ndelta: it keeps its posture and receives the change (different anatomies).")
                                 )
        f.addRow(tr('Transfer'), self.mode_box)
        self.skin_box = QComboBox()
        self.skin_box.addItems(["LBS", "DQS", tr('Mix')])
        self.skin_box.setToolTip(tr('LBS: linear blend skinning.\nDQS: dual quaternions; keeps volume in twists (no candy-wrapper effect).\nMix: average of both; softens DQS bulging in bends.')
                                 
                                 )
        self.skin_box.currentIndexChanged.connect(lambda i: (setattr(self.view, "skinning", i), self.view.update()))
        f.addRow("Skinning", self.skin_box)
        self.colors_box = QComboBox()
        self.colors_box.currentIndexChanged.connect(lambda _: self.update_colors())
        f.addRow(tr('Colors'), self.colors_box)
        col.addLayout(f)
        anim_btn = QPushButton(tr('Load animation… (BVH, YAML clip, glTF)'))
        anim_btn.clicked.connect(self.load_animation_dialog)
        col.addWidget(anim_btn)
        for label, attr, on in ((tr('Skeleton'), "show_skeleton", True), (tr('Joint names (N)'), "show_names", False),
                                (tr('Wireframe'), "wireframe", False), (tr('Floor'), "show_grid", True)):
            cb = QCheckBox(label)
            cb.setChecked(on)
            cb.toggled.connect(lambda v, a=attr: (setattr(self.view, a, v), self.view.update()))
            setattr(self, "cb_" + attr, cb)
            col.addWidget(cb)
        col.addWidget(self._build_view_controls())
        self.legend = QLabel("<span style='color:#2c3e78'>■</span> 0 &nbsp;"
                             "<span style='color:#7cc47a'>■</span> " + tr("0.5") + " &nbsp;"
                             + "<span style='color:#e8562a'>■</span> 1 &nbsp; " + tr("weight"))
        self.legend.setVisible(False)
        col.addWidget(self.legend)
        row = QHBoxLayout()
        self.save_btn = QPushButton(tr('Save rig'))
        self.save_btn.setToolTip(tr('Saves <name>.yaml and <name>_weights.npz next to the OBJ; when it is reopened, it loads without rigging.')
                                 )
        self.save_btn.clicked.connect(self.save_rig)
        shot_btn = QPushButton(tr('Screenshot…'))
        shot_btn.clicked.connect(self.screenshot_dialog)
        row.addWidget(self.save_btn)
        row.addWidget(shot_btn)
        col.addLayout(row)
        col.addWidget(self._build_editor_panel())
        self.info = QLabel(tr('Open an .obj (rigged with the chosen template, or its saved rig is loaded) or a .glb / .gltf with its rig. You can also drop the file on the window.')
                           )
        self.info.setWordWrap(True)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        col.addWidget(self.info)
        col.addStretch(1)
        hl = QLabel(tr('Left: rotate · right: pan · wheel: zoom\nClick a bone: see its weights · F: frame\nSpace: play or pause · N: names')
                    )
        hl.setWordWrap(True)
        hl.setStyleSheet("color: gray")
        col.addWidget(hl)
        lr = QHBoxLayout()
        lr.addWidget(QLabel(tr("Language")))
        self.lang_box = QComboBox()
        for code in available_languages():
            self.lang_box.addItem(LANGUAGE_NAMES.get(code, code), code)
        self.lang_box.setCurrentIndex(max(self.lang_box.findData(get_language()), 0))
        self.lang_box.currentIndexChanged.connect(self._language_changed)
        lr.addWidget(self.lang_box, 1)
        col.addLayout(lr)

        bar = QWidget()
        hb = QHBoxLayout(bar)
        self.play_btn = QPushButton(tr('Pause'))
        self.play_btn.setFixedWidth(80)
        self.play_btn.clicked.connect(lambda: self.set_playing(not self.playing))
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.sliderMoved.connect(self.scrub)
        self.time_lbl = QLabel(tr('rest'))
        self.time_lbl.setMinimumWidth(110)
        self.speed = QComboBox()
        self.speed.addItems([tr("0.25×"), tr("0.5×"), "1×", "2×"])
        self.speed.setCurrentIndex(2)
        self.keybar = KeyBar()
        self.keybar.clicked.connect(self.go_to_time)
        tl = QWidget()
        tv = QVBoxLayout(tl)
        tv.setContentsMargins(0, 0, 0, 0)
        tv.setSpacing(0)
        tv.addWidget(self.keybar)
        tv.addWidget(self.slider)
        for wdg, k in ((self.play_btn, 0), (tl, 1), (self.time_lbl, 0), (self.speed, 0)):
            hb.addWidget(wdg, k)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.addWidget(self.view, 1)
        rv.addWidget(bar)
        central = QWidget()
        h = QHBoxLayout(central)
        h.setContentsMargins(0, 0, 0, 0)
        # The panel scrolls when the window is not tall enough for it.
        scroll = QScrollArea()
        scroll.setWidget(panel)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setFixedWidth(310 + scroll.verticalScrollBar().sizeHint().width() + 2)
        h.addWidget(scroll)
        h.addWidget(right, 1)
        self.setCentralWidget(central)
        self.resize(1240, 780)

        self.editor = None
        self._override = None
        self._root_override = None
        self._rot = None
        self._ik = None
        self.view.editor_host = self
        for key, fn in (("F", self.view.frame_model), ("Space", lambda: self.set_playing(not self.playing)),
                        ("N", lambda: self.cb_show_names.toggle()), (QKeySequence.Open, self.open_dialog),
                        ("K", self.key_selected), ("Shift+K", self.key_pose), ("Delete", self.delete_key), ("[", lambda: self.jump_key(-1)),
                        ("]", lambda: self.jump_key(1)), (QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo),
                        ("I", lambda: self.editor is not None and self.ed_ik.toggle()),
                        (QKeySequence.Save, self.save_clip_dialog)):
            act = QAction(self)
            act.setShortcut(QKeySequence(key))
            act.setShortcutContext(Qt.ApplicationShortcut)
            act.triggered.connect(fn)
            self.addAction(act)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)

    # -- open ------------------------------------------------------------------
    def open_dialog(self):
        path, _ = self._file_dialog("open", tr('Open model'), "", tr('Models (*.obj *.glb *.gltf);;All (*)'))
        if path:
            self.open_path(path)

    def open_path(self, path, template=None):
        path = str(path)
        if template:
            k = self.tpl.findData(resolve_template_choice(template))
            if k >= 0:
                self.tpl.setCurrentIndex(k)
        low = path.lower()
        if low.endswith((".glb", ".gltf")):
            try:
                self.set_scene(Scene.from_gltf(path))
            except Exception as exc:
                self.show_error(tr('Could not read {name}: {error}', name=Path(path).name, error=exc))
            return
        saved = load_saved_rig(path)
        if saved is not None:
            self.set_scene(saved)
            return
        if self._thread is not None:
            self.statusBar().showMessage(tr("Still rigging the previous model; open this one when it finishes"), 6000)
            return
        choice = self.tpl.currentData()
        self.set_playing(False)
        self.view.busy_text = tr("Rigging {name}…", name=Path(path).name)
        self.view.update()
        self.info.setText(tr('Rigging {name} with “{template}”…', name=Path(path).name, template=self.tpl.currentText()))
        self.statusBar().showMessage(tr('Rigging… a few seconds'))
        self._thread = QThread(self)
        self._worker = RigWorker(path, choice)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.done.connect(self._rig_done)
        self._worker.failed.connect(self._rig_failed)
        self._thread.start()

    def _finish_thread(self):
        self._thread.quit()
        self._thread.wait()
        self._thread = None
        self.view.busy_text = ""
        self.view.update()

    def _rig_done(self, scene):
        self._finish_thread()
        self.set_scene(scene)

    def _rig_failed(self, msg):
        self._finish_thread()
        self.show_error(tr('The rig failed: {message}', message=msg))

    def show_error(self, msg):
        self.info.setText(msg)
        self.statusBar().showMessage(msg, 15000)
        if not os.environ.get("AUTORIG_VIEWER_NO_DIALOGS"):
            QMessageBox.warning(self, "autorig", msg)

    def set_scene(self, scene):
        if getattr(self, "editor", None) is not None:
            self.editor = None
            self._override = None
            self.ed_widgets.setVisible(False)
            self.motion_box.setEnabled(True)
        self.scene = scene
        self._motion_cache = {}
        self.view.set_scene(scene)
        self._fill_motions(1 if scene.motions else 0)
        self.colors_box.blockSignals(True)
        self.colors_box.clear()
        self.colors_box.addItems([tr('Surface'), tr('Dominant bone')] + [tr('Weight of {bone}', bone=n) for n in scene.inf_names])
        self.colors_box.setCurrentIndex(1)
        self.colors_box.blockSignals(False)
        self.save_btn.setEnabled(scene.rig is not None)
        self.info.setText(tr('{label}\n{vertices} vertices, {triangles} triangles, {joints} joints\n{info}', label=scene.label, vertices=len(scene.vertices), triangles=len(scene.faces), joints=len(scene.names), info=scene.info)
                          )
        self.statusBar().showMessage(tr('Loaded {label}', label=scene.label), 5000)
        self.update_colors()

    def _fill_motions(self, select):
        self.motion_box.blockSignals(True)
        self.motion_box.clear()
        self.motion_box.addItem(tr('Rest'))
        for name, _ in self.scene.motions:
            self.motion_box.addItem(name)
        self.motion_box.setCurrentIndex(select)
        self.motion_box.blockSignals(False)
        self.choose_motion(select)

    # -- animations ------------------------------------------------------------
    def _file_dialog(self, kind, title, start, filters):
        """Open or save file dialog. Qt's own dialog is used, not the
        desktop's native one: on some Linux desktops the native dialog (GTK or
        the desktop portal) runs its own event loop and can freeze while the
        OpenGL view keeps repainting. Playback is also paused while the dialog
        is open. Returns (path, filter), like QFileDialog's static functions."""
        was_playing = self.playing
        self.set_playing(False)
        self.timer.stop()
        try:
            fn = QFileDialog.getOpenFileName if kind == "open" else QFileDialog.getSaveFileName
            return fn(self, title, start, filters, "", QFileDialog.DontUseNativeDialog)
        finally:
            self.timer.start(16)
            if was_playing:
                self.set_playing(True)

    def load_animation_dialog(self):
        if self.scene is None:
            return
        path, _ = self._file_dialog("open", tr('Load animation'), os.path.join(ROOT, "animations"),
                                              tr('Animations (*.bvh *.yaml *.yml *.glb *.gltf);;All (*)'))
        if path:
            self.load_animation(path)

    def load_animation(self, path):
        """Adds animations from a file, transferred to the scene's skeleton."""
        s, mode = self.scene, self.mode_box.currentText()
        low = path.lower()
        new = []
        try:
            if low.endswith(".bvh"):
                src = load_bvh(path)
                new.append((f"{Path(path).stem} ({mode})",
                            lambda: retarget(src, s.joints, s.parents, s.names, mode=mode)))
            elif low.endswith((".yaml", ".yml")):
                from .keyframes import load_clip
                clip = load_clip(path, bind_frames(s.joints, s.parents), s.names)
                missing = set(clip.tracks) - set(s.names)
                if missing:
                    raise ValueError(tr('the clip uses joints this rig does not have: {joints}', joints=sorted(missing)))
                from .keyframes import clip_motion_for_rig
                new.append((f"clip {Path(path).stem}", lambda: clip_motion_for_rig(clip, s.joints, s.parents, s.names)))
            else:
                from .gltf import GLTF
                g = GLTF(path)
                for a in g.animation_names():
                    new.append((f"{a} ({mode})",
                                lambda a=a: retarget(g.motion(a, fps=30), s.joints, s.parents, s.names, mode=mode)))
        except Exception as exc:
            self.show_error(tr('Could not load the animation: {error}', error=exc))
            return
        first = len(s.motions) + 1
        s.motions += new
        self._fill_motions(first)
        self.statusBar().showMessage(tr('{count} animations added', count=len(new)), 5000)

    def choose_motion(self, index):
        if self.scene is None:
            return
        self.motion = None
        if index > 0:
            name, m = self.scene.motions[index - 1]
            if callable(m):
                if index not in self._motion_cache:
                    try:
                        self._motion_cache[index] = m()
                    except Exception as exc:
                        import traceback
                        traceback.print_exc()
                        self.show_error(tr('Could not prepare “{name}”: {error}', name=name, error=f"{type(exc).__name__}: {exc}"))
                        return
                m = self._motion_cache[index]
            self.motion = m
        self.t = 0.0
        self.update_pose()

    def set_playing(self, playing):
        self.playing = playing
        self.play_btn.setText(tr('Pause') if playing else tr('Play'))

    def duration(self):
        if self.editor is not None:
            return self.editor.duration
        return self.motion.frames * self.motion.frame_time if self.motion else 0.0

    def scrub(self, value):
        if self.motion or self.editor is not None:
            self.t = self.snap_time(value / 1000 * self.duration())
            self.update_pose()

    def snap_time(self, t):
        """In the editor with "Snap to frames" on, the nearest frame (and the
        clip's end at most); otherwise t unchanged."""
        if self.editor is None or not getattr(self, "ed_snap", None) or not self.ed_snap.isChecked():
            return float(t)
        fps = float(self.ed_fps.currentData())
        return float(min(round(t * fps) / fps, self.editor.duration))

    def edit_time(self):
        """Time at which an edit is keyed: the current one, snapped to frames
        if requested (the view is moved there, so what is keyed is what is seen)."""
        t = self.snap_time(self.t)
        if t != self.t:
            self.t = t
            self.update_pose()
        return t

    def tick(self):
        now = time.monotonic()
        dt, self._last = now - self._last, now
        if (self.motion or self.editor is not None) and self.playing and not self.slider.isSliderDown():
            self.t = (self.t + dt * [0.25, 0.5, 1, 2][self.speed.currentIndex()]) % max(self.duration(), 1e-6)
            self.update_pose()

    def update_pose(self):
        if self.scene is None:
            return
        if self.editor is not None:
            self.view.set_pose(self.editor.rig_matrices(self.t, self._override, getattr(self, "_root_override", None)))
            if hasattr(self, "keybar"):
                self.keybar.t = self.t
                self.keybar.update()
        else:
            self.view.set_pose(self.scene.joint_matrices(self.motion, self.t))
        if self.motion or self.editor is not None:
            if not self.slider.isSliderDown():
                self.slider.setValue(int(self.t / max(self.duration(), 1e-6) * 1000))
            self.time_lbl.setText(f"{self.t:5.2f} / {self.duration():.2f} s")
            if self.editor is not None and hasattr(self, "ed_time"):
                self.ed_time.blockSignals(True)
                self.ed_time.setMaximum(self.editor.duration)
                self.ed_time.setSingleStep(1.0 / float(self.ed_fps.currentData()))
                self.ed_time.setValue(self.t)
                self.ed_time.blockSignals(False)
                fps = float(self.ed_fps.currentData())
                self.ed_frame.setText(tr("frame {frame}", frame=f"{self.t * fps:.0f}" if abs(self.t * fps - round(self.t * fps)) < 1e-6
                                         else f"{self.t * fps:.2f}"))
        else:
            self.time_lbl.setText(tr('rest'))

    # -- colours and selection -------------------------------------------------
    def update_colors(self):
        s = self.scene
        if s is None:
            return
        i = self.colors_box.currentIndex()
        if i <= 0:
            c = np.tile((0.72, 0.76, 0.79), (len(s.vertices), 1))
        elif i == 1:
            c = PALETTE[s.idx[:, 0] % len(PALETTE)]
        else:
            c = ramp(s.dense[:, i - 2])
        self.legend.setVisible(i >= 2)
        self.view.selected = i - 2 if i >= 2 else -1
        self.view.set_colors(c)

    def _picked(self, k):
        if self.editor is not None:
            self.view.selected = k
            self.view.update()
            self._refresh_keys()
            return
        if k >= 0:
            self.colors_box.setCurrentIndex(k + 2)
            self.statusBar().showMessage(tr('Bone {name}', name=self.scene.inf_names[k]), 4000)
        else:
            self.colors_box.setCurrentIndex(1)

    def _language_changed(self, index):
        code = self.lang_box.itemData(index)
        try:
            from PySide6.QtCore import QSettings
            QSettings("autorig", "viewer").setValue("language", code)
        except Exception:
            pass
        # The message is shown in the newly chosen language.
        previous = get_language()
        set_language(code)
        msg = tr("The language will change the next time the viewer is opened.")
        set_language(previous)
        self.statusBar().showMessage(msg, 8000)

    # -- keyframe editor --------------------------------------------------------
    def _build_view_controls(self):
        """Camera: axis views, turning step, snapped orbit, orthographic."""
        box = QGroupBox(tr("View"))
        v = QVBoxLayout(box)
        row = QHBoxLayout()
        for label, view, tip in ((tr("Front"), "+Z", tr("Front view (1); again: back (Ctrl+1)")),
                                 (tr("Side"), "+X", tr("Side view (3); again: the other side (Ctrl+3)")),
                                 (tr("Top"), "+Y", tr("Top view (7); again: bottom (Ctrl+7)"))):
            b = QPushButton(label)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, name=view: (self.view.set_view(name), self.view.setFocus()))
            row.addWidget(b)
        v.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Step")))
        self.step_box = QComboBox()
        for deg in (15, 30, 45, 90):
            self.step_box.addItem(f"{deg}°", deg)
        self.step_box.setToolTip(tr("Angle turned by the 4 / 6 and 8 / 2 keys, and by the snapped orbit"))
        self.step_box.currentIndexChanged.connect(lambda i: setattr(self.view, "view_step", float(self.step_box.itemData(i))))
        row.addWidget(self.step_box)
        self.cb_snap = QCheckBox(tr("Snap orbit"))
        self.cb_snap.setToolTip(tr("Rotating the camera with the mouse jumps by whole steps"))
        self.cb_snap.toggled.connect(lambda on: setattr(self.view, "snap_orbit", on))
        row.addWidget(self.cb_snap)
        v.addLayout(row)
        self.cb_ortho = QCheckBox(tr("Orthographic (5)"))
        self.cb_ortho.setToolTip(tr("Without perspective: in an axis view, the working plane is exact"))
        self.cb_ortho.toggled.connect(self.view.set_ortho)
        self.view.ortho_changed.connect(lambda on: (self.cb_ortho.blockSignals(True), self.cb_ortho.setChecked(on),
                                                    self.cb_ortho.blockSignals(False)))
        v.addWidget(self.cb_ortho)
        return box

    def _build_editor_panel(self):
        box = QGroupBox(tr('Keyframe editor'))
        v = QVBoxLayout(box)
        row = QHBoxLayout()
        self.ed_new = QPushButton(tr('New clip'))
        self.ed_new.clicked.connect(self.new_clip)
        self.ed_open = QPushButton(tr('Edit clip…'))
        self.ed_open.clicked.connect(self.edit_clip_dialog)
        row.addWidget(self.ed_new)
        row.addWidget(self.ed_open)
        v.addLayout(row)
        self.ed_widgets = QWidget()
        w = QVBoxLayout(self.ed_widgets)
        w.setContentsMargins(0, 0, 0, 0)
        self.ed_label = QLabel(tr('Click a bone to choose the joint'))
        self.ed_label.setWordWrap(True)
        self.ed_label.setMinimumHeight(self.ed_label.fontMetrics().lineSpacing() * 3 + 4)   # up to three lines
        w.addWidget(self.ed_label)
        r1 = QHBoxLayout()
        for text, fn, tip in (("◀", lambda: self.jump_key(-1), tr('Previous key ([)')), (tr('Key'), self.key_selected, tr('Set key (K)')),
                              (tr('Delete'), self.delete_key, tr('Delete key (Del)')), ("▶", lambda: self.jump_key(1), tr('Next key (])'))):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            r1.addWidget(b)
        w.addLayout(r1)
        kp = QPushButton(tr("Key whole pose (Shift+K)"))
        kp.setToolTip(tr("Keys every joint at this time with the pose it has now, so that keys added at other times do not change it"))
        kp.clicked.connect(self.key_pose)
        w.addWidget(kp)
        f = QFormLayout()
        trow = QHBoxLayout()
        self.ed_time = QDoubleSpinBox()
        self.ed_time.setDecimals(3)
        self.ed_time.setSuffix(" s")
        self.ed_time.setKeyboardTracking(False)          # jump when the number is complete
        self.ed_time.valueChanged.connect(lambda v: self.editor is not None and self.go_to_time(v))
        trow.addWidget(self.ed_time, 1)
        self.ed_frame = QLabel()
        trow.addWidget(self.ed_frame)
        f.addRow(tr("Time"), trow)
        srow = QHBoxLayout()
        self.ed_snap = QCheckBox(tr("Snap to frames"))
        self.ed_snap.setChecked(True)
        self.ed_snap.setToolTip(tr("The time bar, the key marks and new keys land on whole frames"))
        self.ed_snap.toggled.connect(lambda _: self.editor is not None and self.go_to_time(self.t))
        srow.addWidget(self.ed_snap)
        self.ed_fps = QComboBox()
        for fps in (24, 25, 30, 60):
            self.ed_fps.addItem(tr("{fps} fps", fps=fps), fps)
        self.ed_fps.setCurrentIndex(2)
        self.ed_fps.currentIndexChanged.connect(lambda _: self.editor is not None and self.go_to_time(self.t))
        srow.addWidget(self.ed_fps)
        f.addRow("", srow)
        self.ed_dur = QDoubleSpinBox()
        self.ed_dur.setRange(0.1, 600)
        self.ed_dur.setDecimals(2)
        self.ed_dur.setSuffix(" s")
        self.ed_dur.valueChanged.connect(lambda d: self.editor and abs(d - self.editor.duration) > 1e-6 and
                                         (self.editor.set_duration(d), self._editor_changed()))
        f.addRow(tr('Duration'), self.ed_dur)
        self.ed_interp = QComboBox()
        self.ed_interp.addItems(["cubic", "linear"])
        self.ed_interp.currentTextChanged.connect(lambda it: self.editor and it != self.editor.interpolation and
                                                  (self.editor.set_interpolation(it), self._editor_changed()))
        f.addRow(tr('Interpolation'), self.ed_interp)
        w.addLayout(f)
        r2 = QHBoxLayout()
        self.ed_loop = QCheckBox(tr('Loop'))
        self.ed_loop.toggled.connect(lambda on: self.editor and on != self.editor.loop and
                                     (self.editor.set_loop(on), self._editor_changed()))
        self.ed_auto = QCheckBox(tr('Auto-key'))
        self.ed_auto.setChecked(True)
        self.ed_auto.setToolTip(tr('When the mouse is released after rotating, a key is set at the current time'))
        r2.addWidget(self.ed_loop)
        r2.addWidget(self.ed_auto)
        w.addLayout(r2)
        self.ed_ik = QCheckBox(tr('Inverse kinematics (I): drag any bone'))
        self.ed_ik.setToolTip(tr('Dragging a bone, its joint follows the mouse and the chain above adjusts itself\n'
                                 '(the wrist moves shoulder and elbow; the elbow, the shoulder; the root moves the whole body).'))
        self.ed_ik.toggled.connect(lambda _: self._refresh_keys())
        w.addWidget(self.ed_ik)
        ikrow = QHBoxLayout()
        ikrow.addWidget(QLabel(tr("IK chain")))
        self.ed_ik_len = QComboBox()
        self.ed_ik_len.addItem(tr("automatic (up to the chest or hips)"), None)
        for n in (1, 2, 3, 4):
            self.ed_ik_len.addItem(tr("1 bone") if n == 1 else tr("{count} bones", count=n), n)
        self.ed_ik_len.setToolTip(tr("How many joints above the dragged one adjust themselves. Automatic: up to\n"
                                     "the first branching joint (chest, hips); a joint that hangs from one of them\n"
                                     "(shoulder, neck) is rotated instead."))
        self.ed_ik_len.currentIndexChanged.connect(lambda _: self._refresh_keys())
        ikrow.addWidget(self.ed_ik_len, 1)
        w.addLayout(ikrow)
        self.ed_keep = QCheckBox(tr('Keep the orientation of the hand / foot'))
        self.ed_keep.setChecked(True)
        self.ed_keep.setToolTip(tr('With inverse kinematics, the end keeps its world orientation\n(a flat foot stays flat); its rotation is also keyed.')
                                )
        w.addWidget(self.ed_keep)
        r3 = QHBoxLayout()
        sv = QPushButton(tr('Save clip…'))
        sv.clicked.connect(self.save_clip_dialog)
        cl = QPushButton(tr('Close editor'))
        cl.clicked.connect(self.close_editor)
        r3.addWidget(sv)
        r3.addWidget(cl)
        w.addLayout(r3)
        hl = QLabel(tr('Rotate: drag from the bone (or Ctrl + drag); Shift: twist about the bone. With inverse kinematics, drag the hand or foot. Ctrl+Z undo, Ctrl+S save.')
                    )
        hl.setWordWrap(True)
        hl.setMinimumHeight(hl.fontMetrics().lineSpacing() * 5 + 4)       # wrapped help text
        hl.setStyleSheet("color: gray")
        w.addWidget(hl)
        v.addWidget(self.ed_widgets)
        self.ed_widgets.setVisible(False)
        return box

    def editing(self):
        return self.editor is not None

    def selected_joint(self):
        k = self.view.selected
        if self.scene is None or k < 0:
            return None
        n = self.scene.names[self.scene.inf_joint[k]]
        return n if self.editor is not None and n in self.editor.names else None

    def _start_editor(self, ed):
        self.editor = ed
        self.motion = None
        self.t = 0.0
        self.set_playing(False)
        self.ed_widgets.setVisible(True)
        for wdg, val in ((self.ed_dur, ed.duration), (self.ed_loop, ed.loop), (self.ed_interp, ed.interpolation)):
            wdg.blockSignals(True)
            wdg.setValue(val) if wdg is self.ed_dur else (wdg.setChecked(val) if wdg is self.ed_loop else wdg.setCurrentText(val))
            wdg.blockSignals(False)
        self.motion_box.setEnabled(False)
        space = tr('template {name}', name=ed.skeleton) if ed.skeleton else tr('the rig itself')
        self.statusBar().showMessage(tr('Editing “{name}” (rotations relative to the rest pose of {space})', name=ed.name, space=space), 8000)
        self._editor_changed()

    def new_clip(self):
        s = self.scene
        if s is None or s.kind != "autorig":
            self.show_error(tr('The editor needs a model rigged with autorig'))
            return
        skel = s.template if s.template and _template_exists(s.template) else ""
        from .clip_editor import ClipEditor
        self._start_editor(ClipEditor(s.joints, s.parents, s.names, skeleton=skel, name="new_clip"))

    def edit_clip_dialog(self):
        if self.scene is None or self.scene.kind != "autorig":
            self.show_error(tr('The editor needs a model rigged with autorig'))
            return
        path, _ = self._file_dialog("open", tr('Edit clip'), os.path.join(ROOT, "animations"), tr('Clips (*.yaml *.yml)'))
        if path:
            self.edit_clip(path)

    def edit_clip(self, path):
        from .clip_editor import ClipEditor, load_clip_data
        s = self.scene
        try:
            data = load_clip_data(path)
            ed = ClipEditor(s.joints, s.parents, s.names, data=data, name=Path(path).stem)
            if not ed.skeleton and not set(ed.keys) <= set(s.names):
                raise ValueError(tr('the clip uses joints this rig does not have'))
        except Exception as exc:
            self.show_error(tr('Could not open the clip: {error}', error=exc))
            return
        ed.path = path
        self._start_editor(ed)

    def close_editor(self):
        if self.editor is not None and self.editor.dirty and not os.environ.get("AUTORIG_VIEWER_NO_DIALOGS"):
            r = QMessageBox.question(self, "autorig", tr('The clip has unsaved changes. Close the editor?'))
            if r != QMessageBox.Yes:
                return
        self.editor = None
        self._override = None
        self.ed_widgets.setVisible(False)
        self.motion_box.setEnabled(True)
        self.choose_motion(self.motion_box.currentIndex())

    def save_clip_dialog(self):
        if self.editor is None:
            return
        start = getattr(self.editor, "path", os.path.join(ROOT, "animations", self.editor.name + ".yaml"))
        path, _ = self._file_dialog("save", tr('Save clip'), start, tr('Clips (*.yaml)'))
        if path:
            self.save_clip(path)

    def save_clip(self, path):
        self.editor.name = Path(path).stem
        self.editor.save(path)
        self.editor.path = path
        self.statusBar().showMessage(tr('Saved {name}', name=Path(path).name), 6000)
        self._editor_changed()

    def _editor_changed(self):
        self.update_pose()
        self._refresh_keys()

    def _refresh_keys(self):
        ed = self.editor
        if ed is None:
            self.keybar.set_keys(1.0, [], [], 0.0)
            return
        n = self.selected_joint()
        self.keybar.set_keys(ed.duration, ed.key_times(n) if n else [], ed.key_times(), self.t)
        if n:
            ks = ed.key_times(n)
            here = any(abs(k - self.t) < 1 / 60 for k in ks)
            txt = (tr('Joint: <b>{name}</b> · 1 key', name=n) if len(ks) == 1 else
                   tr('Joint: <b>{name}</b> · {count} keys', name=n, count=len(ks))) + (tr(' · <b>key here</b>') if here else "")
            if self.ed_ik.isChecked():
                if ed.parents[ed.names.index(n)] < 0:
                    txt += tr('<br>IK: dragging <b>{end}</b> moves the whole body', end=n)
                else:
                    ch = ed.ik_chain(n, self.ed_ik_len.currentData())
                    if ch:
                        txt += tr('<br>IK: moves <b>{end}</b> adjusting {joints}', end=n, joints=", ".join(ch))
                        if self.ed_keep.isChecked():
                            txt += tr(' (and {end}, so that its orientation does not change)', end=n)
                    else:
                        txt += tr('<br>IK: no chain above <b>{end}</b>; dragging rotates it', end=n)
            self.ed_label.setText(txt)
        else:
            self.ed_label.setText(tr('Click a bone to choose the joint'))
        self.setWindowTitle(tr('autorig: editing {name}{dirty}', name=ed.name, dirty=' *' if ed.dirty else ''))

    def go_to_time(self, t):
        self.t = self.snap_time(t)
        self.set_playing(False)
        self.update_pose()

    def _go_to_key(self, t):
        """Jumps exactly to a key, even if it is not on a whole frame."""
        self.t = float(t)
        self.set_playing(False)
        self.update_pose()

    def key_selected(self):
        n = self.selected_joint()
        if self.editor is None or n is None:
            return
        t = self.edit_time()
        R, _ = self.editor.local_rotations(t)
        self.editor.set_key(n, t, R[self.editor.names.index(n)])
        self._editor_changed()

    def key_pose(self):
        """Keys every joint at the current time with the pose it has now (one
        undo step): later keys at other times will not change this pose."""
        if self.editor is None:
            return
        t = self.edit_time()
        R, _ = self.editor.local_rotations(t)
        self.editor.set_keys({n: R[j] for j, n in enumerate(self.editor.names)}, t)
        self.statusBar().showMessage(tr("Pose keyed at {time:.3f} s ({count} joints)", time=t, count=len(self.editor.names)), 5000)
        self._editor_changed()

    def delete_key(self):
        n = self.selected_joint()
        if self.editor is not None and n and self.editor.delete_key(n, self.t):
            self._editor_changed()

    def jump_key(self, step):
        if self.editor is None:
            return
        n = self.selected_joint()
        ks = self.editor.key_times(n) if n else self.editor.key_times()
        if not ks:
            return
        if step > 0:
            nxt = [k for k in ks if k > self.t + 1e-4]
            self._go_to_key(nxt[0] if nxt else ks[0])
        else:
            prv = [k for k in ks if k < self.t - 1e-4]
            self._go_to_key(prv[-1] if prv else ks[-1])

    def undo(self):
        if self.editor is not None and self.editor.undo():
            self._editor_changed()

    def redo(self):
        if self.editor is not None and self.editor.redo():
            self._editor_changed()

    # rotation or inverse kinematics with the mouse (called by RigView)
    def begin_rotation(self):
        n = self.selected_joint()
        if n is None:
            return False
        self.edit_time()                          # edits happen on a frame when snapping
        self._ik = None
        ed = self.editor
        length = self.ed_ik_len.currentData()
        is_root = ed.parents[ed.names.index(n)] < 0
        if self.ed_ik.isChecked() and (is_root or ed.ik_chain(n, length)):
            R, root = ed.local_rotations(self.t)
            pe = ed.positions(R, root)[ed.names.index(n)]
            pr = self.view.posed_joints()[self.scene.names.index(n)]
            self._ik = dict(name=n, pe=pe, pr=pr, root=is_root, base_root=np.asarray(root, float), length=length,
                            k=ed.height / max(float(np.ptp(self.scene.joints[:, 1])), 1e-9))
            self.set_playing(False)
            return True
        R, _ = self.editor.local_rotations(self.t)
        s = self.scene
        jr = s.names.index(n)
        kids = [k for k, p in enumerate(s.parents) if p == jr]
        P = self.view.posed_joints()
        axis = (P[kids[0]] - P[jr]) if kids else np.array([0.0, 1.0, 0.0])
        self._rot = dict(name=n, base=R[self.editor.names.index(n)].copy(), axis=axis / (np.linalg.norm(axis) + 1e-12))
        self.set_playing(False)
        return True

    def drag_rotation(self, dx, dy, twist):
        if self._ik is not None:
            ik = self._ik
            want = ik["pr"] + self.view.pixel_delta(dx, dy, ik["pr"])          # target on the rig
            target = ik["pe"] + (want - ik["pr"]) * ik["k"]                     # first estimate
            j = self.scene.names.index(ik["name"])
            J = self.scene.joints
            if ik["root"]:
                # The root: the whole body moves (a new root displacement).
                root = ik["base_root"] + (target - ik["pe"])
                for _ in range(4):
                    M = self.editor.rig_matrices(self.t, root_override=root)
                    err = want - (M[j, :3, :3] @ J[j] + M[j, :3, 3])
                    if np.linalg.norm(err) < 1e-4 * float(np.ptp(J[:, 1])):
                        break
                    root = root + err * ik["k"]
                ik["new_root"] = root
                self._root_override = root
                self.update_pose()
                return
            for _ in range(4):
                # The template's proportions are not the rig's: where the end really
                # lands on the rig is measured and the target is corrected.
                rots = self.editor.solve_ik(self.t, ik["name"], target, keep_orientation=self.ed_keep.isChecked(),
                                            length=ik["length"])
                M = self.editor.rig_matrices(self.t, rots)
                got = M[j, :3, :3] @ J[j] + M[j, :3, 3]
                err = want - got
                if np.linalg.norm(err) < 1e-4 * float(np.ptp(J[:, 1])):
                    break
                target = target + err * ik["k"]
            ik["new"] = rots
            self._override = rots
            self.update_pose()
            return
        if self._rot is None:
            return
        from .rotations import axis_angle
        right, up = self.view.camera_axes()
        if twist:
            dW = axis_angle(self._rot["axis"], dx * 0.01)
        else:
            dW = axis_angle(up, dx * 0.01) @ axis_angle(right, dy * 0.01)
        new = self.editor.rotated(self.t, self._rot["name"], dW, base=self._rot["base"])
        self._rot["new"] = new
        self._override = {self._rot["name"]: new}
        self.update_pose()

    def end_rotation(self, moved):
        ik, self._ik = self._ik, None
        if ik is not None:
            self._override = None
            self._root_override = None
            if moved and ik.get("new_root") is not None and self.ed_auto.isChecked():
                self.editor.set_root_key(self.t, ik["new_root"])
            elif moved and ik.get("new") and self.ed_auto.isChecked():
                self.editor.set_keys(ik["new"], self.t)
            self._editor_changed()
            return
        r, self._rot, self._override = self._rot, None, None
        if r is not None and moved and "new" in r and self.ed_auto.isChecked():
            self.editor.set_key(r["name"], self.t, r["new"])
        self._editor_changed()

    # -- saving ------------------------------------------------------------------
    def save_rig(self):
        s = self.scene
        if s is None or s.rig is None:
            return
        yaml_path, npz = s.rig.save(s.prefix)
        self.statusBar().showMessage(tr('Saved {yaml} and {npz}', yaml=Path(yaml_path).name, npz=Path(npz).name), 8000)

    def screenshot_dialog(self):
        path, _ = self._file_dialog("save", tr('Save screenshot'), tr('screenshot.png'), "PNG (*.png)")
        if path:
            self.view.grabFramebuffer().save(path)

    def shutdown(self):
        """Orderly shutdown: without this, when Python ends, the Qt and OpenGL
        objects can be destroyed in any order and Qt aborts on exit."""
        self.timer.stop()
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait()
            self._thread = None
        self.view.release_gl()

    # -- drag and drop -----------------------------------------------------------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = e.mimeData().urls()
        if urls:
            p = urls[0].toLocalFile()
            if self.scene is not None and p.lower().endswith((".bvh", ".yaml", ".yml")):
                self.load_animation(p)
            else:
                self.open_path(p)


def surface_format():
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.CoreProfile)
    fmt.setDepthBufferSize(24)
    fmt.setSamples(4)
    return fmt


def _saved_language():
    """Language saved in the viewer's settings (None if never chosen)."""
    try:
        from PySide6.QtCore import QSettings
        value = QSettings("autorig", "viewer").value("language")
        return str(value) if value else None
    except Exception:
        return None


LANGUAGE_NAMES = {"en": "English", "es": "Español"}


def _install_signal_handlers():
    """Ctrl+C ends the viewer even while Qt's event loop has control (Python
    alone would only see it when the loop returns, i.e. never while frozen),
    and `kill -USR1 <pid>` prints where every thread is, to diagnose a hang."""
    import faulthandler
    import signal
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    if hasattr(signal, "SIGUSR1"):
        faulthandler.register(signal.SIGUSR1, all_threads=True)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    _install_signal_handlers()
    # The language is chosen before building any text (including --help).
    lang = None
    for i, x in enumerate(argv):
        if x == "--lang" and i + 1 < len(argv):
            lang = argv[i + 1]
        elif x.startswith("--lang="):
            lang = x.split("=", 1)[1]
    set_language(lang or os.environ.get("AUTORIG_LANG") or _saved_language())
    ap = argparse.ArgumentParser(prog="python -m autorig.viewer", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model", nargs="?", help=tr(".obj (rigged, or its saved rig is loaded) or .glb / .gltf"))
    ap.add_argument("-p", "--template", dest="template",
                    help=tr("group or template for an .obj (e.g. human, dog, horse, humanoid_t)"))
    ap.add_argument("--lang", help=tr("interface language: {languages}", languages=", ".join(available_languages())))
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    QSurfaceFormat.setDefaultFormat(surface_format())
    app = QApplication.instance() or QApplication(sys.argv[:1])
    win = ViewerWindow()
    app.aboutToQuit.connect(win.shutdown)
    win.show()
    if a.model:
        win.open_path(a.model, resolve_template_choice(a.template))
    ret = app.exec()
    win.deleteLater()            # the window is destroyed before the application
    del win
    import gc
    gc.collect()
    return ret


if __name__ == "__main__":
    sys.exit(main())
