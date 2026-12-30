# Editable keyframe clips (Quaternius, CC0)

The Quaternius animations converted into autorig keyframe clips for the
`humanoid` template (43 in place and 10 `_root_motion` that move forward).
They can be edited by hand or in the viewer's keyframe editor: each key is a
time, an axis and an angle in degrees, relative to the rest pose of
`humanoid` (arms at 45°).

    lknee:
      - {t: 0.0, axis: [0.9973, -0.0732, 0.0024], angle: 3.13}
      - {t: 0.2667, axis: [1.0, 0.0046, -0.0036], angle: 70.46}

- Cubic interpolation (spherical Bézier with tangents that take the real
  time between keys into account); the root, Catmull-Rom; in loops that move
  forward, the displacement accumulates every cycle.
- Reduction: the fewest keys such that no rotation deviates more than 0.5°
  and the root no more than 0.003 heights. 18 % of the original values remain.
- Fidelity, in joint positions on the template: maximum error 0.53 % of the
  height (median); worst clip 1.31 % (Death01).
- `skeleton: humanoid`: when applied to a rig with another rest pose (e.g.
  humanoid_t, in T) it is corrected automatically
  (`keyframes.clip_motion_for_rig`). Without that correction the error would
  be 15-25 % of the height.

To convert any other animation: `python tools/to_clip.py animation.bvh humanoid output.yaml`.
