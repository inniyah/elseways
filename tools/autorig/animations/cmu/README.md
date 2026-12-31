# Jogs from real motion capture (CMU)

| Clip | Capture | Speed (for 1.8 m) | Cadence |
|---|---|---|---|
| `Jog_Light_Loop` | CMU 16_36 | 3.3 m/s | 153 steps a minute |
| `Jog_Steady_Loop` | CMU 35_18 | 3.8 m/s | 155 steps a minute |

Each in place and with root motion (`_root_motion`). They are clips of the
`humanoid` template (`skeleton: humanoid`), as those of
`../quaternius/clips_humanoid/`, and fit any human rig; they need autorig's
mended retargeting (v41.1). Between Quaternius's walk (about 1.1 m/s) and its
jog (about 6 m/s): none of twelve CMU jogs tried goes below 3.3 m/s, as below
about 2.5 m/s people walk fast rather than jog.

Made again, or others from captures (`captures/`, BVH):

    python3 clip_from_capture.py captures/16_36.bvh clips_humanoid/Jog_Light_Loop

which drops the first frame's T pose, makes the root (absolute in these
conversions) relative, finds the cycle that closes best and shares out what
is left so that the loop doesn't jump, and writes it in place and with root
motion.

## License

Data from the CMU Graphics Lab Motion Capture Database (mocap.cs.cmu.edu), as
BVH by Bruce Hahne (github.com/meshula/cmu-mocap). By CMU, free to use in
research and commercial projects. They ask, of what is published, for this
acknowledgement: "The data used in this project was obtained from
mocap.cs.cmu.edu. The database was created with funding from NSF EIA-0196217."
