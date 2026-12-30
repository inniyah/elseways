# Quaternius animations (CC0 1.0)

The 43 animations of Quaternius' Universal Animation Library (Standard
version, quaternius.itch.io/universal-animation-library), converted to BVH at
30 frames per second on their own skeleton (Unreal style, 65 joints; the 13
end joints become BVH End Sites). Licence CC0 1.0: free use, also
commercial, no attribution required (`LICENSE_Quaternius.txt`).

- `in_place/`: without root displacement (UAL1_Standard.glb).
- `root_motion/`: with root displacement (UAL1_Standard_RM.glb). Ten
  animations move forward: Walk_Loop, Walk_Formal_Loop, Jog_Fwd_Loop,
  Sprint_Loop, Crouch_Fwd_Loop, Swim_Fwd_Loop, Push_Loop, Roll, Sword_Attack
  and Death01.
- `index.json`: name, frames, duration and forward distance (`advance_m`) of
  each one.
- `clips_humanoid/`: the same animations as editable keyframe clips.

Conversion checked by a round trip (maximum joint position error 0.01 mm).
Usage:

```python
from autorig.bvh import load_bvh
from autorig.retarget import retarget
mot = retarget(load_bvh("animations/quaternius/in_place/Walk_Loop.bvh"),
               rig.joints, rig.parents, rig.names, mode="pose")
```

The viewer offers them automatically for any human rig.
