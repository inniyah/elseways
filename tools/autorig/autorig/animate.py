# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Transfer a BVH animation to a saved rig and export it.

    python -m autorig.animate character_weights.npz animation.bvh output/prefix [--delta]

Writes prefix.bvh (to review in Blender or another program) and
prefix_anim.npz for the game, with:
  rotations (F, s, 3, 3)     rotations in autorig's convention (for
                             deform.forward_kinematics);
  node_rotations (F, s, 4)   local node quaternions (w, x, y, z), on the
                             rig's joint axes (glTF style);
  node_translations (s, 3)   local translation of each node (constant);
  root_translation (F, 3), frame_time.
"""
import sys

import numpy as np

from .bvh import Motion, load_bvh, save_bvh
from .frames import node_transforms
from .retarget import retarget
from .rotations import matrix_to_quat


def animate_rig(rig, motion, mode="pose"):
    """rig: dict loaded with pipeline.load_rig_npz. Returns (Motion, dict of arrays)."""
    names = [str(n) for n in rig["names"]]
    mot = retarget(motion, rig["joints"], rig["parents"], names, mode=mode)
    F = rig["frames"]
    rots, trans = [], None
    for f in range(mot.frames):
        r, trans = node_transforms(rig["joints"], rig["parents"], F, mot.rotations[f])
        rots.append(matrix_to_quat(r))
    out = dict(names=np.array(names), parents=rig["parents"], rotations=mot.rotations,
               node_rotations=np.array(rots), node_translations=trans,
               root_translation=mot.root_translation, frame_time=mot.frame_time)
    return mot, out


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    mode = "delta" if "--delta" in argv else "pose"
    argv = [a for a in argv if a != "--delta"]
    from .pipeline import load_rig_npz
    rig = load_rig_npz(argv[0])
    src = load_bvh(argv[1])
    mot, arrays = animate_rig(rig, src, mode)
    m = mot.mapping
    names = [str(n) for n in rig["names"]]
    print("joint matching:", ", ".join(f"{names[t]}→{src.names[s]}" for t, s in m.joints.items()))
    save_bvh(argv[2] + ".bvh", mot)
    np.savez_compressed(argv[2] + "_anim.npz", **arrays)
    print(f"saved: {argv[2]}.bvh, {argv[2]}_anim.npz ({mot.frames} frames)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
